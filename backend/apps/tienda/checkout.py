"""Crea y liquida encargos públicos, con topes, reserva al pagar e idempotencia en el servidor.

Un encargo pendiente de pago ocupa cupo semanal de consumidores, pero no reserva materiales:
se reservan al autorizar el pago (`_autorizar`), en la misma transacción. Si ya no alcanzan, el
pago se registra igual y el encargo queda marcado para revisar materiales.
"""

from contextlib import suppress
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from decimal import ROUND_CEILING, Decimal, InvalidOperation
from secrets import token_hex
from typing import Any
from uuid import UUID

from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import transaction
from django.db.models import Sum
from django.utils import timezone
from django.utils.dateparse import parse_datetime

from apps.catalogo.catalogo_web import variantes_en_linea
from apps.catalogo.models import Material, Variante
from apps.catalogo.services import precios_vigentes, total_consumidor
from apps.compras.alertas import alertar_faltante_reserva
from apps.cuentas.models import Bitacora, Usuario
from apps.cuentas.services import registrar
from apps.facturacion.models import EstadoPago, MedioPago, Pago
from apps.inventario.models import EstadoReserva
from apps.inventario.productos_terminados import (
    confirmar_reserva_pt,
    disponible_pt_por_variantes,
    liberar_reserva_pt,
    reservar_pt,
)
from apps.inventario.reservas import liberar_materiales, reservar_materiales
from apps.planificacion.models import ParametrosPlanificacion
from apps.ventas.models import Canal, EstadoPedido, LineaPedido, OrigenAtencion, Pedido
from apps.ventas.services import (
    MAX_LINEAS,
    PLAZO_CONSUMIDOR,
    cupo_semana_consumidor,
    primera_semana_consumidor,
    siguiente_numero,
)

from . import flow, webpay
from .cuenta import cliente_de_compra
from .models import MINIMO_MAYORISTA, EncargoTienda, ParametrosTienda

VIGENCIA_PAGO = timedelta(minutes=20)
PLAZO_DESPACHO_STOCK = timedelta(days=2)
SESION_CHECKOUT = "checkout_tienda"
# Conciliación: 5, 10, 20, 40 y 80 min de espera; el 6.º fallo (unas 2,5 h) pasa a revisión.
ESPERA_CONCILIACION = timedelta(minutes=5)
MAX_INTENTOS_CONCILIACION = 6
# Bitácora de un pago que Webpay autorizó cuando el encargo ya estaba cerrado o en revisión.
ACCION_AUTORIZADO_TRAS_CIERRE = "pago_autorizado_tras_cierre"
# Bitácora de un pago autorizado cuyo material ya no alcanzó a reservarse.
ACCION_SIN_MATERIAL = "autorizar_pago_sin_material"
MENSAJE_PENDIENTES = "Hay muchos pedidos esperando pago; intenta en unos minutos."


def tope_por_encargo() -> int:
    """Máximo de correas de un encargo de la tienda (ParametrosTienda, siempre bajo 50)."""
    return min(ParametrosTienda.vigentes().max_correas_encargo, MINIMO_MAYORISTA - 1)


def mensaje_tope(tope: int) -> str:
    return (
        f"La tienda en línea admite hasta {tope} correas por encargo. Para una cantidad mayor, "
        "contáctanos directamente o, si compras para tu empresa, solicita tu pedido en el "
        f"portal de empresas (desde {MINIMO_MAYORISTA} correas)."
    )


def validar_tope(total_correas: int, tope: int | None = None) -> None:
    """Rechaza un encargo de tienda sobre el tope por encargo; siempre se valida en el servidor."""
    tope = tope_por_encargo() if tope is None else tope
    if total_correas > tope:
        raise ValidationError(mensaje_tope(tope))


@dataclass(frozen=True)
class Cotizacion:
    lineas: list[tuple[Variante, int, Decimal]]
    total: Decimal
    semana: date | None
    fecha: date
    origen_atencion: str = OrigenAtencion.FABRICACION

    @property
    def es_stock_pt(self) -> bool:
        return self.origen_atencion == OrigenAtencion.STOCK_PT

    @property
    def abono(self) -> Decimal:
        if self.es_stock_pt:
            return self.total
        return (self.total / 2).to_integral_value(rounding=ROUND_CEILING)

    def resumen(self) -> dict[str, object]:
        return {
            "lineas": sorted([v.pk, cantidad, str(precio)] for v, cantidad, precio in self.lineas),
            "fecha": self.fecha.isoformat(),
            "origen": self.origen_atencion,
        }


def cotizar(cantidades: dict[str, int], hoy: date) -> Cotizacion:
    if not 1 <= len(cantidades) <= MAX_LINEAS:
        raise ValidationError("Agrega correas al carro antes de continuar.")
    # Solo productos que el taller puede programar (HU-62): la regla se revisa al cotizar.
    variantes = variantes_en_linea(hoy).filter(pk__in=cantidades)
    precios = precios_vigentes((variante.producto_id for variante in variantes), None, hoy)
    lineas = [
        (variante, cantidades[str(variante.pk)], precios[variante.producto_id])
        for variante in variantes
        if variante.producto_id in precios
    ]
    if len(lineas) != len(cantidades):
        raise ValidationError("Cambió la disponibilidad de las correas. Revisa tu carro.")
    correas = sum(cantidad for _, cantidad, _ in lineas)
    validar_tope(correas)
    total = total_consumidor((cantidad, precio) for _, cantidad, precio in lineas)
    if not 1 <= total <= 9_999_999_999:
        raise ValidationError("El total está fuera del rango de pago en línea.")

    disponibles_pt = disponible_pt_por_variantes(v.pk for v, _, _ in lineas)
    con_stock = [v for v, cantidad, _ in lineas if disponibles_pt.get(v.pk, 0) >= cantidad]
    sin_stock = [v for v, cantidad, _ in lineas if disponibles_pt.get(v.pk, 0) < cantidad]
    if not sin_stock:
        return Cotizacion(
            lineas,
            total,
            None,
            hoy + PLAZO_DESPACHO_STOCK,
            OrigenAtencion.STOCK_PT,
        )
    if not ParametrosTienda.vigentes().permitir_encargo_sin_stock:
        agotados = ", ".join(str(v) for v in sin_stock)
        raise ValidationError(f"Sin stock disponible suficiente para: {agotados}.")
    if con_stock:
        raise ValidationError(
            "No puedes mezclar productos con entrega inmediata y productos por encargo en un "
            "mismo pedido. Sepáralos en dos compras."
        )

    semana = primera_semana_consumidor(hoy, correas)
    if semana is None:
        raise ValidationError("No hay cupo para esa cantidad. Revisa tu carro.")
    return Cotizacion(
        lineas,
        total,
        semana,
        max(hoy, semana) + PLAZO_CONSUMIDOR,
        OrigenAtencion.FABRICACION,
    )


def correas_esperando_pago(semana: date, ahora: datetime) -> int:
    """Correas de la semana en encargos de tienda con pago pendiente, no vencidos ni en revisión."""
    total: int | None = (
        LineaPedido.objects.filter(
            pedido__canal=Canal.TIENDA,
            pedido__estado=EstadoPedido.PENDIENTE_PAGO,
            pedido__semana_consumidor=semana,
            pedido__in=Pago.objects.filter(
                estado=EstadoPago.PENDIENTE,
                encargo_tienda__vence_en__gt=ahora,
                encargo_tienda__requiere_revision=False,
            ).values("pedido_id"),
        )
        .order_by()
        .aggregate(total=Sum("cantidad"))["total"]
    )
    return total or 0


def validar_tope_pendientes(semana: date, correas: int, ahora: datetime) -> None:
    """Tope global: lo que espera pago no supera el porcentaje del cupo de la semana asignada.

    Se llama con el correlativo bloqueado, que serializa a los checkouts que compiten. Si no
    hay otros encargos esperando pago en esa semana, el encargo pasa: ya lo acotan el tope por
    encargo y el cupo semanal, y así el porcentaje nunca impide comprar a un cliente solo.
    """
    esperando = correas_esperando_pago(semana, ahora)
    if not esperando:
        return
    cupo = cupo_semana_consumidor(semana, ParametrosPlanificacion.vigentes())
    porcentaje = ParametrosTienda.vigentes().porcentaje_pendientes
    # En enteros: (esperando + correas) / cupo > porcentaje / 100, sin redondeos.
    if (esperando + correas) * 100 > porcentaje * cupo:
        raise ValidationError(MENSAJE_PENDIENTES)


def encargo_por_clave(clave: UUID) -> EncargoTienda | None:
    return (
        EncargoTienda.objects.select_related("pago__pedido")
        .filter(pago__pedido__clave_operacion=clave)
        .first()
    )


MENSAJE_PENDIENTES_CUENTA = (
    "Ya tienes encargos esperando pago. Termina o deja vencer uno de ellos antes de crear otro."
)


def ambiente_para_medio(medio: str) -> str:
    """Devuelve el ambiente activo del medio de pago seleccionado en la tienda."""
    if medio == MedioPago.WEBPAY:
        return webpay.ambiente_activo()
    if medio == MedioPago.FLOW:
        return flow.ambiente_activo()
    if medio == MedioPago.TRANSFERENCIA:
        with suppress(flow.FlowError):
            ambiente_flow = flow.ambiente_activo()
            if ambiente_flow != "falso":
                return ambiente_flow
        if settings.TRANSFERENCIA_SIMULACION_HABILITADA:
            return "falso"
        raise ValidationError("La transferencia en línea no está disponible por ahora.")
    raise ValidationError("Medio de pago no admitido en la tienda.")


def _ambiente_es_falso(medio: str) -> bool:
    try:
        return ambiente_para_medio(medio) == "falso"
    except (webpay.WebpayError, flow.FlowError, ValidationError):
        return False


@transaction.atomic
def preparar_encargo(
    clave: UUID,
    cantidades: dict[str, int],
    resumen: object,
    datos: dict[str, str],
    usuario: Usuario,
) -> tuple[EncargoTienda, bool]:
    """Crea el encargo de la clave o devuelve el existente; el booleano indica si se creó.

    El encargo es de la cuenta de cliente (HU-73): se asocia a su Cliente consumidor, que se
    crea con el primer encargo y guarda los datos de entrega. La vista usa el booleano para
    descontar el límite por IP solo con encargos nuevos.
    """
    if not usuario.has_perm("tienda.comprar"):
        raise ValidationError("Ingresa con tu cuenta de cliente para pagar.")
    existente = encargo_por_clave(clave)
    if existente is not None:
        return existente, False
    medio = datos.get("medio_pago") or MedioPago.WEBPAY
    ambiente = ambiente_para_medio(medio)
    numero = siguiente_numero()  # Serializa la asignación del cupo con Ventas.
    existente = encargo_por_clave(clave)
    if existente is not None:
        transaction.set_rollback(True)
        return existente, False
    ahora = timezone.now()
    # Dentro del bloqueo del correlativo: dos checkouts simultáneos de la misma cuenta no pasan
    # ambos el límite de encargos esperando pago (D-44, contado por cuenta desde D-47).
    pendientes = EncargoTienda.objects.filter(
        usuario_id=usuario.pk, pago__estado=EstadoPago.PENDIENTE, vence_en__gt=ahora
    ).count()
    if pendientes >= settings.TIENDA_MAX_PENDIENTES_CUENTA:
        raise ValidationError(MENSAJE_PENDIENTES_CUENTA)
    cotizacion = cotizar(cantidades, timezone.localdate(ahora))
    if cotizacion.resumen() != resumen:
        raise ValidationError("Cambió el precio o el plazo. Revisa el nuevo resumen.")
    if not cotizacion.es_stock_pt and cotizacion.semana is not None:
        validar_tope_pendientes(
            cotizacion.semana, sum(cantidad for _, cantidad, _ in cotizacion.lineas), ahora
        )
    cliente = cliente_de_compra(usuario, datos)
    pedido = Pedido.objects.create(
        numero=numero,
        cliente=cliente,
        canal=Canal.TIENDA,
        origen_atencion=cotizacion.origen_atencion,
        estado=EstadoPedido.PENDIENTE_PAGO,
        clave_operacion=clave,
        semana_consumidor=cotizacion.semana,
    )
    LineaPedido.objects.bulk_create(
        LineaPedido(pedido=pedido, variante=variante, cantidad=cantidad, precio_neto=precio)
        for variante, cantidad, precio in cotizacion.lineas
    )
    if cotizacion.es_stock_pt:
        # Compra desde stock terminado: reserva PT con vencimiento de 20 min y pago 100 %.
        reservar_pt(pedido, vence_en=ahora + VIGENCIA_PAGO)
        monto_pago = cotizacion.total
    else:
        # Encargo a fabricación: no reserva materiales hasta autorizar el pago.
        monto_pago = cotizacion.total if datos["opcion_pago"] == "total" else cotizacion.abono
    pago = Pago.objects.create(
        pedido=pedido,
        medio=medio,
        monto=monto_pago,
    )
    encargo = EncargoTienda.objects.create(
        pago=pago,
        usuario=usuario,
        correo=usuario.correo,
        telefono=datos["telefono"].strip(),
        ambiente=ambiente,
        vence_en=ahora + VIGENCIA_PAGO,
    )
    registrar(usuario, "crear_encargo_tienda", pedido, "Checkout de la tienda")
    return encargo, True


def _bloquear_encargo(encargo_id: int) -> EncargoTienda:
    return (
        EncargoTienda.objects.select_for_update(of=("self", "pago", "pago__pedido"))
        .select_related("pago__pedido")
        .get(pk=encargo_id)
    )


def _extender_vigencia(encargo: EncargoTienda, token: str) -> None:
    encargo.pago.token = token
    encargo.pago.save(update_fields=["token"])
    encargo.vence_en = timezone.now() + VIGENCIA_PAGO
    encargo.save(update_fields=["vence_en"])


def iniciar_pago(encargo_id: int, retorno: str, *, confirmacion: str = "") -> EncargoTienda:
    """Obtiene el token de la pasarela en dos fases, sin llamar al proveedor con filas bloqueadas.

    La primera transacción decide si hace falta crear la transacción; la llamada ocurre
    fuera de toda transacción y la segunda vuelve a bloquear y solo guarda el token si el
    encargo sigue igual. Si dos peticiones crean token a la vez, gana la primera que se
    guarda y la otra se descarta sin error (la transacción sobrante caduca en la pasarela).
    """
    with transaction.atomic():
        encargo = _bloquear_encargo(encargo_id)
        pago = encargo.pago
        if pago.estado != EstadoPago.PENDIENTE or pago.token or encargo.requiere_revision:
            return encargo
        if encargo.vence_en <= timezone.now():
            _rechazar(encargo, "Venció el checkout sin iniciar el pago")
            return encargo
        medio = pago.medio
        if encargo.ambiente != ambiente_para_medio(medio):
            if medio in (MedioPago.FLOW, MedioPago.TRANSFERENCIA):
                raise flow.FlowError("El ambiente de la transacción Flow no está disponible.")
            raise webpay.WebpayError("El ambiente de la transacción no está disponible.")
        if encargo.ambiente == "falso":
            _extender_vigencia(encargo, token_hex(32))
            return encargo
        ambiente, monto, correo = encargo.ambiente, pago.monto, encargo.correo
        orden, sesion = encargo.orden_webpay, encargo.sesion_webpay

    if medio == MedioPago.FLOW:
        token = flow.crear(ambiente, orden, int(monto), correo, confirmacion, retorno)
    elif medio == MedioPago.TRANSFERENCIA:
        token = flow.crear(
            ambiente,
            orden,
            int(monto),
            correo,
            confirmacion,
            retorno,
            metodo_pago=flow.METODO_KHIPU,
        )
    else:
        token = webpay.crear(ambiente, orden, sesion, int(monto), retorno)

    with transaction.atomic():
        encargo = _bloquear_encargo(encargo_id)
        pago = encargo.pago
        if (
            pago.estado == EstadoPago.PENDIENTE
            and not pago.token
            and not encargo.requiere_revision
            and encargo.ambiente == ambiente
            and pago.monto == monto
        ):
            if encargo.vence_en > timezone.now():
                _extender_vigencia(encargo, token)
            else:
                # Venció mientras se esperaba a la pasarela: el token no llega al cliente, así que
                # nadie puede pagar con él y la transacción caduca sola en el proveedor.
                _rechazar(encargo, "Venció el checkout mientras se iniciaba el pago")
        return encargo


def resolver_pago(
    encargo_id: int,
    *,
    confirmar: bool = False,
    cancelar: bool = False,
    simular: str = "",
) -> EncargoTienda:
    """Liquida el pago consultando la pasarela fuera de toda transacción (dos fases).

    La segunda fase vuelve a bloquear y aplica la respuesta solo si el pago sigue pendiente,
    sin revisión y con el mismo token y ambiente: un cambio hecho entre fases no se pisa.
    """
    with transaction.atomic():
        encargo = _bloquear_encargo(encargo_id)
        pago = encargo.pago
        if pago.estado != EstadoPago.PENDIENTE or encargo.requiere_revision:
            return encargo
        vencido = encargo.vence_en <= timezone.now()
        if not pago.token or encargo.ambiente == "falso":
            if (
                simular
                and encargo.ambiente == "falso"
                and _ambiente_es_falso(pago.medio)
                and pago.token
            ):
                if simular == "autorizar" and not vencido:
                    _autorizar(encargo)
                else:
                    _rechazar(encargo, "Simulación rechazada o vencida")
            elif vencido:
                _rechazar(encargo, "Venció el checkout sin pago confirmado")
            return encargo
        ambiente, token, medio = encargo.ambiente, pago.token, pago.medio

    if medio in (MedioPago.FLOW, MedioPago.TRANSFERENCIA):
        respuesta = flow.consultar(ambiente, token)
    else:
        respuesta = webpay.consultar(ambiente, token, confirmar=confirmar and not vencido)

    with transaction.atomic():
        encargo = _bloquear_encargo(encargo_id)
        pago = encargo.pago
        if (
            pago.estado != EstadoPago.PENDIENTE
            or encargo.requiere_revision
            or pago.token != token
            or encargo.ambiente != ambiente
        ):
            # Otro proceso cerró el encargo entre fases. Si la pasarela igual capturó el dinero
            # (un commit que compitió con la conciliación, por ejemplo), queda a revisión.
            if pago.estado != EstadoPago.AUTORIZADO and _es_autorizacion_valida(encargo, respuesta):
                _marcar_autorizado_tras_cierre(encargo, respuesta)
            return encargo
        vencido = vencido or encargo.vence_en <= timezone.now()
        _aplicar_respuesta(encargo, respuesta, vencido=vencido, cancelar=cancelar)
        return encargo


def _coincide(encargo: EncargoTienda, respuesta: dict[str, Any]) -> bool:
    """La respuesta corresponde a la orden, la sesión y el monto de este encargo."""
    monto = respuesta.get("amount")
    return (
        respuesta.get("buy_order") == encargo.orden_webpay
        and respuesta.get("session_id") == encargo.sesion_webpay
        and isinstance(monto, (int, float))
        and not isinstance(monto, bool)
        and monto == encargo.pago.monto
    )


def _coincide_flow(encargo: EncargoTienda, respuesta: dict[str, Any]) -> bool:
    """La respuesta de Flow corresponde a la orden y al monto de este encargo."""
    monto = respuesta.get("amount")
    if isinstance(monto, bool) or monto is None:
        return False
    try:
        monto_decimal = Decimal(str(monto))
    except InvalidOperation:
        return False
    return (
        respuesta.get("commerceOrder") == encargo.orden_webpay
        and monto_decimal == encargo.pago.monto
    )


def _es_autorizacion_valida(encargo: EncargoTienda, respuesta: dict[str, Any]) -> bool:
    """La pasarela autorizó la orden y el monto de este encargo."""
    if encargo.pago.medio in (MedioPago.FLOW, MedioPago.TRANSFERENCIA):
        return _coincide_flow(encargo, respuesta) and respuesta.get("status") == flow.ESTADO_PAGADO
    codigo = respuesta.get("response_code")
    return (
        _coincide(encargo, respuesta)
        and respuesta.get("status") == "AUTHORIZED"
        and type(codigo) is int
        and codigo == 0
    )


def _marcar_autorizado_tras_cierre(encargo: EncargoTienda, respuesta: dict[str, Any]) -> None:
    """Deja a revisión un pago que Webpay autorizó con el encargo ya cerrado.

    No reactiva el pedido ni reserva materiales: los materiales y el cupo pueden estar ya en
    otros pedidos, así que reembolsar o reactivar lo decide una persona. Es idempotente: un
    segundo retorno con la misma respuesta no repite el registro.
    """
    pago = encargo.pago
    if not encargo.requiere_revision:
        encargo.requiere_revision = True
        encargo.proximo_intento = None
        encargo.save(update_fields=["requiere_revision", "proximo_intento"])
    ya_registrado = Bitacora.objects.filter(
        accion=ACCION_AUTORIZADO_TRAS_CIERRE,
        entidad=pago._meta.label_lower,
        entidad_id=pago.pk,
    ).exists()
    if ya_registrado:
        return
    autorizacion = str(respuesta.get("authorization_code") or "sin código")[:40]
    fecha = str(respuesta.get("transaction_date") or "sin fecha")[:40]
    registrar(
        None,
        ACCION_AUTORIZADO_TRAS_CIERRE,
        pago,
        f"Webpay autorizó ${int(pago.monto)} (orden {encargo.orden_webpay}, autorización "
        f"{autorizacion}, {fecha}) con el pago {pago.get_estado_display().lower()} y el pedido "
        f"{pago.pedido.get_estado_display().lower()}. No se reactivó nada: revisar y "
        "reembolsar o reactivar a mano.",
    )


def _enviar_a_revision(encargo: EncargoTienda, accion: str, motivo: str) -> None:
    """Saca el encargo de la cola: libera el cupo y deja el pago pendiente.

    El pedido queda cancelado, con lo que deja de ocupar cupo semanal
    (ventas.services.ocupacion_consumidores); un encargo anterior a reservar al pagar libera
    además sus materiales. El pago sigue pendiente porque Webpay no
    entregó nada que se pueda aplicar.
    """
    pago = encargo.pago
    pedido = pago.pedido
    encargo.requiere_revision = True
    encargo.proximo_intento = None
    encargo.save(update_fields=["intentos_conciliacion", "proximo_intento", "requiere_revision"])
    _liberar_reservas_antiguas(pedido)
    pedido.estado = EstadoPedido.CANCELADO
    pedido.save(update_fields=["estado"])
    registrar(None, accion, pago, motivo)


def _aplicar_respuesta_flow(
    encargo: EncargoTienda, respuesta: dict[str, Any], *, vencido: bool, cancelar: bool
) -> None:
    estado = respuesta.get("status")
    coincide = _coincide_flow(encargo, respuesta)
    if coincide and estado == flow.ESTADO_PENDIENTE:
        if vencido or cancelar:
            _rechazar(encargo, "La transacción Flow quedó sin autorización")
    elif _es_autorizacion_valida(encargo, respuesta):
        datos_pago = respuesta.get("paymentData")
        fecha = datos_pago.get("date") if isinstance(datos_pago, dict) else None
        pagado_en = None
        if isinstance(fecha, str):
            with suppress(ValueError):
                pagado_en = parse_datetime(fecha)
        _autorizar(encargo, pagado_en)
    elif coincide and estado in (flow.ESTADO_RECHAZADO, flow.ESTADO_ANULADO):
        _rechazar(encargo, "Flow informó un pago rechazado o anulado")
    else:
        detalle = (
            f"estado {str(estado)[:20]}, orden {str(respuesta.get('commerceOrder'))[:40]}, "
            f"monto {str(respuesta.get('amount'))[:20]}"
        )
        _enviar_a_revision(
            encargo,
            "revisar_pago_flow",
            f"Respuesta incompatible de Flow ({detalle}). Se libera el cupo; "
            "el pago queda pendiente de revisión.",
        )


def _aplicar_respuesta(
    encargo: EncargoTienda, respuesta: dict[str, Any], *, vencido: bool, cancelar: bool
) -> None:
    if encargo.pago.medio in (MedioPago.FLOW, MedioPago.TRANSFERENCIA):
        _aplicar_respuesta_flow(encargo, respuesta, vencido=vencido, cancelar=cancelar)
        return
    estado = respuesta.get("status")
    coincide = _coincide(encargo, respuesta)
    if coincide and estado == "INITIALIZED":
        if vencido or cancelar:
            _rechazar(encargo, "La transacción quedó sin autorización")
    elif _es_autorizacion_valida(encargo, respuesta):
        fecha = respuesta.get("transaction_date")
        pagado_en = None
        if isinstance(fecha, str):
            with suppress(ValueError):
                pagado_en = parse_datetime(fecha)
        _autorizar(encargo, pagado_en)
    elif coincide and estado in ("FAILED", "REVERSED", "NULLIFIED"):
        _rechazar(encargo, "Webpay informó un pago rechazado o revertido")
    else:
        detalle = (
            f"estado {str(estado)[:20]}, orden {str(respuesta.get('buy_order'))[:40]}, "
            f"monto {str(respuesta.get('amount'))[:20]}"
        )
        _enviar_a_revision(
            encargo,
            "revisar_pago_webpay",
            f"Respuesta incompatible con la transacción ({detalle}). Se libera el cupo; "
            "el pago queda pendiente de revisión.",
        )


@transaction.atomic
def registrar_fallo_conciliacion(encargo_id: int, motivo: str) -> EncargoTienda:
    """Posterga un encargo vencido que no se pudo conciliar, con espera creciente.

    Tras MAX_INTENTOS_CONCILIACION fallos seguidos el encargo sale de la cola con
    `requiere_revision` y libera su cupo semanal (el pedido queda cancelado)
    y el pago sigue pendiente, porque Webpay no confirmó ni rechazó nada.
    """
    encargo = _bloquear_encargo(encargo_id)
    pago = encargo.pago
    ahora = timezone.now()
    if pago.estado != EstadoPago.PENDIENTE or encargo.requiere_revision or encargo.vence_en > ahora:
        return encargo  # Otro proceso ya lo resolvió o el encargo no está en la cola.
    encargo.intentos_conciliacion += 1
    if encargo.intentos_conciliacion < MAX_INTENTOS_CONCILIACION:
        espera = ESPERA_CONCILIACION * 2 ** (encargo.intentos_conciliacion - 1)
        encargo.proximo_intento = ahora + espera
        encargo.save(update_fields=["intentos_conciliacion", "proximo_intento"])
        return encargo
    _enviar_a_revision(
        encargo,
        "revisar_conciliacion_webpay",
        f"Sin conciliar tras {encargo.intentos_conciliacion} intentos ({motivo[:200]}). "
        "Se libera el cupo; el pago queda pendiente de revisión.",
    )
    return encargo


def _liberar_reservas_antiguas(pedido: Pedido) -> None:
    """Libera reservas vigentes (de PT o de materiales) solo si existen."""
    if pedido.origen_atencion == OrigenAtencion.STOCK_PT:
        liberar_reserva_pt(pedido)
        return
    if pedido.reservas.filter(estado=EstadoReserva.VIGENTE).exists():
        liberar_materiales(pedido)


def _reservar_al_pagar(encargo: EncargoTienda) -> None:
    """Reserva los materiales del pedido recién pagado; si no alcanzan, lo marca para revisar.

    El pago ya está autorizado y no hay reembolso automático: el pedido se confirma igual. Lo
    que falta queda como faltante de la reserva (`descontada`, visible en el pedido y
    conciliable con una compra), con la alerta de compra del material abierta. Un error de
    receta deja el pedido sin reserva, también marcado. Un pedido que ya tiene reservas
    vigentes (encargo creado antes de este cambio) no vuelve a reservar.
    """
    pedido = encargo.pago.pedido
    if pedido.reservas.filter(estado=EstadoReserva.VIGENTE).exists():
        return
    try:
        with transaction.atomic():  # Punto de guardado: un error no deja reservas a medias.
            faltantes = reservar_materiales(pedido, admitir_faltante=True)
    except ValidationError as error:
        detalle = f"No se reservó material: {' '.join(error.messages)}"
    else:
        if not faltantes:
            return
        materiales = Material.objects.select_for_update().filter(codigo__in=faltantes)
        for material in materiales.order_by("pk"):
            alertar_faltante_reserva(material)
        detalle = "Faltan " + ", ".join(
            f"{codigo}: {cantidad:f}" for codigo, cantidad in sorted(faltantes.items())
        )
    encargo.sin_material = True
    encargo.sin_material_detalle = detalle[:300]
    encargo.save(update_fields=["sin_material", "sin_material_detalle"])
    registrar(
        None,
        ACCION_SIN_MATERIAL,
        encargo.pago,
        # La bitácora admite 200 caracteres; el detalle completo queda en el encargo.
        f"Pedido {pedido.numero} pagado y confirmado sin todo su material; revisar materiales, "
        f"sin reembolso automático. {detalle}"[:200],
    )


def _autorizar(encargo: EncargoTienda, pagado_en: datetime | None = None) -> None:
    pago = encargo.pago
    pedido = pago.pedido
    ahora = pagado_en if pagado_en and timezone.is_aware(pagado_en) else timezone.now()
    hoy = timezone.localdate(ahora)
    pago.estado = EstadoPago.AUTORIZADO
    pago.pagado_en = ahora
    pago.save(update_fields=["estado", "pagado_en"])
    pedido.estado = EstadoPedido.CONFIRMADO
    if pedido.origen_atencion == OrigenAtencion.STOCK_PT:
        pedido.fecha_comprometida = hoy + PLAZO_DESPACHO_STOCK
    else:
        pedido.fecha_comprometida = max(hoy, pedido.semana_consumidor or hoy) + PLAZO_CONSUMIDOR
    pedido.save(update_fields=["estado", "fecha_comprometida"])
    registrar(
        None,
        f"autorizar_pago_{pago.medio}",
        pago,
        "Simulación" if encargo.ambiente == "falso" else "",
    )
    if pedido.origen_atencion == OrigenAtencion.STOCK_PT:
        confirmar_reserva_pt(pedido)
    else:
        _reservar_al_pagar(encargo)


def _rechazar(encargo: EncargoTienda, motivo: str) -> None:
    pago = encargo.pago
    pedido = pago.pedido
    _liberar_reservas_antiguas(pedido)
    pago.estado = EstadoPago.RECHAZADO
    pago.save(update_fields=["estado"])
    pedido.estado = EstadoPedido.CANCELADO
    pedido.save(update_fields=["estado"])
    registrar(None, f"rechazar_pago_{pago.medio}", pago, motivo)
