"""Servicios de ventas: registrar pedidos (RN-01, RN-06 y RN-08).

Cubre el registro interno de cualquier canal (HU-01, CU-03) y la solicitud del cliente empresa
en el portal (HU-02, CU-01, D-17). Ambos comparten `_crear_pedido`.
"""

import uuid
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date, timedelta
from decimal import ROUND_CEILING, Decimal

from django.core.exceptions import PermissionDenied, ValidationError
from django.db import IntegrityError, transaction
from django.db.models import DateField, Q, Sum
from django.db.models.functions import Cast, Coalesce, TruncDate, TruncWeek
from django.utils import timezone

from apps.catalogo.models import Variante
from apps.catalogo.services import pesos, precios_vigentes, total_consumidor
from apps.cuentas.models import Usuario
from apps.cuentas.services import recortar_motivo, registrar
from apps.facturacion.models import EstadoPago, MedioPago, Pago
from apps.planificacion.models import ParametrosPlanificacion

from .models import (
    Canal,
    Cliente,
    Correlativo,
    EstadoPedido,
    LineaPedido,
    OrigenAtencion,
    Pedido,
    TipoCliente,
)

PEDIDO_MINIMO_EMPRESA = 50  # RN-08
PLAZO_MAXIMO_PREFERIDO = timedelta(days=365)  # [S] tope de la fecha preferida del portal
CORRELATIVO_PEDIDO = "pedido"
# Máximo de líneas por pedido; también limita los productos distintos del carro del portal.
MAX_LINEAS = 30
PLAZO_CONSUMIDOR = timedelta(days=7)


@dataclass(frozen=True)
class LineaSolicitada:
    """Línea que llega al servicio desde el formulario interno o desde el carro del portal."""

    variante: Variante
    cantidad: int
    precio_neto: Decimal | None = None  # None: usar el precio vigente (HU-06)


@dataclass(frozen=True)
class ResultadoRegistro:
    """Pedido registrado y si se creó ahora o ya existía por un reintento."""

    pedido: Pedido
    creado: bool  # False si la clave de operación ya existía (reintento idempotente)


def siguiente_numero(nombre: str = CORRELATIVO_PEDIDO) -> int:
    """Debe llamarse dentro de una transacción: bloquea la fila hasta el commit.

    La migración 0003 crea la fila; get_or_create cubre una base vaciada (resiste carreras).
    """
    Correlativo.objects.get_or_create(nombre=nombre)
    contador = Correlativo.objects.select_for_update().get(nombre=nombre)
    contador.ultimo += 1
    contador.save(update_fields=["ultimo"])
    return contador.ultimo


def _validar(cliente: Cliente, canal: str, lineas: Sequence[LineaSolicitada]) -> None:
    """Revisa canal, líneas y pedido mínimo, y reúne todos los errores en uno solo.

    El mínimo de RN-08 solo se exige a las empresas; los consumidores pueden pedir menos.
    """
    errores: list[str] = []
    if canal not in Canal.values:
        errores.append("El canal no es válido.")
    if not lineas:
        errores.append("Agrega al menos una línea con producto y cantidad.")
    for linea in lineas:
        if linea.cantidad < 1:
            errores.append(f"La cantidad de {linea.variante} debe ser mayor que cero.")
        if not (linea.variante.activa and linea.variante.producto.activo):
            errores.append(f"{linea.variante} no está disponible para pedidos.")
        if linea.precio_neto is not None and linea.precio_neto <= 0:
            errores.append(f"El precio de {linea.variante} debe ser mayor que cero.")
    total = sum(linea.cantidad for linea in lineas)
    if cliente.tipo == TipoCliente.EMPRESA and lineas and total < PEDIDO_MINIMO_EMPRESA:
        errores.append(
            f"El pedido mínimo para empresas es de {PEDIDO_MINIMO_EMPRESA} correas; "
            f"este suma {total}."
        )
    if errores:
        raise ValidationError(errores)


def _crear_pedido(
    *,
    usuario: Usuario,
    cliente: Cliente,
    canal: str,
    lineas: Sequence[LineaSolicitada],
    clave_operacion: uuid.UUID,
    fecha_solicitada: date | None,
    motivo_precio: str,
    accion: str,
    mensaje_sin_precio: str | None = None,
    monto_abono: int | None = None,
) -> ResultadoRegistro:
    """Núcleo común: correlativo, idempotencia, reglas, precio vigente y bitácora."""
    # La idempotencia se revisa ANTES de validar (RN-06): un reintento del mismo envío debe
    # devolver el pedido ya creado aunque, entretanto, haya cambiado un precio o una regla.
    existente = Pedido.objects.filter(clave_operacion=clave_operacion).first()
    if existente is not None:
        if existente.cliente_id != cliente.pk:
            # No revela el pedido de otro cliente: la clave es de un formulario ajeno.
            raise ValidationError("Este formulario ya se usó. Vuelve a abrirlo.")
        return ResultadoRegistro(existente, creado=False)

    _validar(cliente, canal, lineas)
    ahora = timezone.now()
    hoy = timezone.localdate(ahora)
    precios: list[Decimal] = []
    cambios: list[str] = []  # precios manuales distintos del vigente
    vigentes = precios_vigentes((linea.variante.producto_id for linea in lineas), cliente, hoy)
    for linea in lineas:
        vigente = vigentes.get(linea.variante.producto_id)
        if vigente is None and linea.precio_neto is None:
            producto = linea.variante.producto
            raise ValidationError(
                mensaje_sin_precio
                or f"No hay un precio vigente de {producto.codigo} para {cliente} al "
                f"{hoy:%d-%m-%Y}."
            )
        if linea.precio_neto is None or linea.precio_neto == vigente:
            precios.append(vigente)  # type: ignore[arg-type]
            continue
        precios.append(linea.precio_neto)
        antes = pesos(vigente) if vigente is not None else "sin precio vigente"
        cambios.append(f"{linea.variante}: {antes} a {pesos(linea.precio_neto)}")
    motivo_precio = motivo_precio.strip()
    if cambios and not motivo_precio:
        raise ValidationError(
            "Indica el motivo del precio manual: difiere del precio vigente del cliente o canal."
        )

    consumidor = cliente.tipo == TipoCliente.CONSUMIDOR
    if monto_abono is not None:
        if not consumidor:
            raise ValidationError("El abono de este formulario es solo para consumidores.")
        total = total_consumidor(
            (linea.cantidad, precio) for linea, precio in zip(lineas, precios, strict=True)
        )
        minimo = (total / 2).to_integral_value(rounding=ROUND_CEILING)
        if not max(Decimal("1"), minimo) <= monto_abono <= min(total, Decimal("9999999999")):
            raise ValidationError(
                f"El abono debe cubrir al menos el 50 % ({pesos(minimo)}) "
                f"y no superar el total ({pesos(total)})."
            )

    try:
        with transaction.atomic():
            # El correlativo serializa los registros, incluido el control del cupo semanal.
            numero = siguiente_numero()
            existente = Pedido.objects.filter(clave_operacion=clave_operacion).first()
            if existente is not None:
                transaction.set_rollback(True)
                if existente.cliente_id != cliente.pk:
                    raise ValidationError("Este formulario ya se usó. Vuelve a abrirlo.")
                return ResultadoRegistro(existente, creado=False)
            semana = None
            if consumidor:
                semana = _asignar_semana_consumidor(hoy, sum(linea.cantidad for linea in lineas))
            pedido = Pedido.objects.create(
                numero=numero,
                cliente=cliente,
                canal=canal,
                fecha_solicitada=fecha_solicitada,
                clave_operacion=clave_operacion,
                creado_por=usuario,
                semana_consumidor=semana,
                fecha_comprometida=hoy + PLAZO_CONSUMIDOR if monto_abono is not None else None,
            )
            LineaPedido.objects.bulk_create(
                LineaPedido(
                    pedido=pedido,
                    variante=linea.variante,
                    cantidad=linea.cantidad,
                    precio_neto=precio,
                )
                for linea, precio in zip(lineas, precios, strict=True)
            )
            registrar(usuario, accion, pedido, motivo=f"Canal {canal}")
            if monto_abono is not None:
                pago = Pago.objects.create(
                    pedido=pedido,
                    medio=MedioPago.TRANSFERENCIA,
                    monto=monto_abono,
                    estado=EstadoPago.AUTORIZADO,
                    pagado_en=ahora,
                )
                registrar(
                    usuario,
                    "registrar_abono",
                    pago,
                    motivo=f"Transferencia de {pesos(Decimal(monto_abono))}",
                )
            if cambios:
                detalle = f"{motivo_precio} ({'; '.join(cambios)})"
                registrar(usuario, "precio_manual", pedido, motivo=recortar_motivo(detalle))
    except IntegrityError:
        # Dos envíos simultáneos con la misma clave: gana el primero.
        existente = Pedido.objects.filter(clave_operacion=clave_operacion).first()
        if existente is None or existente.cliente_id != cliente.pk:
            raise
        return ResultadoRegistro(existente, creado=False)
    return ResultadoRegistro(pedido, creado=True)


def _asignar_semana_consumidor(hoy: date, cantidad: int) -> date:
    """Lote de lunes a domingo. Se llama con el correlativo bloqueado."""
    semana = hoy - timedelta(days=hoy.weekday())
    disponibles = max(
        0,
        cupo_semana_consumidor(semana, ParametrosPlanificacion.vigentes())
        - ocupacion_consumidores(semana, semana).get(semana, 0),
    )
    if cantidad > disponibles:
        raise ValidationError(
            f"El lote del {semana:%d-%m-%Y} tiene cupo para {disponibles} correas."
        )
    return semana


def cupo_semana_consumidor(semana: date, parametros: ParametrosPlanificacion) -> int:
    return (
        parametros.cupo_consumidores_peak
        if semana.month in parametros.lista_meses_peak()
        else parametros.cupo_consumidores_semana
    )


def ocupacion_consumidores(desde: date, hasta: date) -> dict[date, int]:
    """Correas por semana asignada, con respaldo por fecha para pedidos antiguos."""
    return dict(
        LineaPedido.objects.filter(
            Q(pedido__semana_consumidor__range=(desde, hasta))
            | Q(
                pedido__semana_consumidor__isnull=True,
                pedido__cliente__tipo=TipoCliente.CONSUMIDOR,
                pedido__creado_en__date__gte=desde,
                pedido__creado_en__date__lt=hasta + timedelta(days=7),
            )
        )
        .exclude(pedido__estado__in=[EstadoPedido.CANCELADO, EstadoPedido.RECHAZADO])
        .exclude(pedido__origen_atencion=OrigenAtencion.STOCK_PT)
        .order_by()
        .annotate(
            semana=Coalesce(
                "pedido__semana_consumidor",
                Cast(TruncWeek(TruncDate("pedido__creado_en")), DateField()),
            )
        )
        .values("semana")
        .annotate(total=Sum("cantidad"))
        .values_list("semana", "total")
    )


def primera_semana_consumidor(hoy: date, cantidad: int) -> date | None:
    if cantidad <= 0:
        return None
    parametros = ParametrosPlanificacion.vigentes()
    if cantidad > max(parametros.cupo_consumidores_semana, parametros.cupo_consumidores_peak):
        return None
    lunes = hoy - timedelta(days=hoy.weekday())
    ocupacion = ocupacion_consumidores(lunes, lunes + timedelta(weeks=52))
    for desplazamiento in range(53):
        semana = lunes + timedelta(weeks=desplazamiento)
        if cantidad <= cupo_semana_consumidor(semana, parametros) - ocupacion.get(semana, 0):
            return semana
    return None


def registrar_pedido(
    *,
    usuario: Usuario,
    cliente: Cliente,
    canal: str,
    lineas: Sequence[LineaSolicitada],
    clave_operacion: uuid.UUID,
    fecha_solicitada: date | None = None,
    motivo_precio: str = "",
    monto_abono: int | None = None,
) -> ResultadoRegistro:
    """Registro interno (HU-01): administración o dueño, cualquier canal y cliente.

    Es idempotente por `clave_operacion`: un reintento devuelve el pedido ya creado.
    """
    if not usuario.has_perm("ventas.registrar_pedido"):
        raise PermissionDenied("No tienes permiso para registrar pedidos.")
    return _crear_pedido(
        usuario=usuario,
        cliente=cliente,
        canal=canal,
        lineas=lineas,
        clave_operacion=clave_operacion,
        fecha_solicitada=fecha_solicitada,
        motivo_precio=motivo_precio,
        accion="registrar_pedido",
        monto_abono=monto_abono,
    )


def solicitar_pedido_portal(
    *,
    usuario: Usuario,
    lineas: Sequence[LineaSolicitada],
    clave_operacion: uuid.UUID,
    fecha_solicitada: date | None = None,
) -> ResultadoRegistro:
    """Solicitud del cliente empresa en el portal (HU-02, CU-01).

    El cliente y el canal los fija el servidor; el precio es siempre el vigente (el cliente no
    puede proponer precios). Queda pendiente de revisión, sin fecha confirmada.
    """
    if not usuario.has_perm("ventas.solicitar_pedido"):
        raise PermissionDenied("Tu cuenta no puede solicitar pedidos en el portal.")
    if any(linea.precio_neto is not None for linea in lineas):
        raise PermissionDenied("El portal no acepta precios: se aplica el precio vigente.")
    hoy = timezone.localdate()
    if fecha_solicitada is not None and fecha_solicitada < hoy:
        raise ValidationError("La fecha preferida no puede ser anterior a hoy.")
    if fecha_solicitada is not None and fecha_solicitada > hoy + PLAZO_MAXIMO_PREFERIDO:
        raise ValidationError("La fecha preferida puede ser como máximo dentro de un año.")
    cliente = usuario.cliente
    if cliente is None:  # el permiso ya lo exige; se verifica de nuevo por seguridad
        raise PermissionDenied("Tu cuenta no está asociada a un cliente.")
    return _crear_pedido(
        usuario=usuario,
        cliente=cliente,
        canal=Canal.PORTAL,
        lineas=lineas,
        clave_operacion=clave_operacion,
        fecha_solicitada=fecha_solicitada,
        motivo_precio="",
        accion="solicitar_pedido",
        mensaje_sin_precio=(
            "Uno de los productos no está disponible en el portal por ahora. "
            "Escríbenos para cotizarlo."
        ),
    )
