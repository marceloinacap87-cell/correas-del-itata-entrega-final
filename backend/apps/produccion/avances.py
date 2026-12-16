"""Registro de avances por estación con límites de cantidad e idempotencia."""

from dataclasses import dataclass
from uuid import UUID, uuid5

from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction
from django.db.models import Sum
from django.utils import timezone

from apps.cuentas.models import Rol, Usuario
from apps.cuentas.services import registrar
from apps.planificacion.models import Estacion
from apps.ventas.models import EstadoPedido, Pedido

from .consumo import liquidar_corte
from .models import EstadoProduccion, Lote, RegistroAvance, ResolucionDefecto, TipoAvance

ESTADOS_CON_AVANCE = (
    EstadoPedido.CONFIRMADO,
    EstadoPedido.EN_PRODUCCION,
    EstadoPedido.PARCIALMENTE_DESPACHADO,
)


def puede_operar_estacion(usuario: Usuario, estacion: Estacion) -> bool:
    return usuario.rol == Rol.OPERARIO or estacion.responsable_id == usuario.pk


@dataclass(frozen=True)
class SaldoEstacion:
    estacion: Estacion
    por_iniciar: int
    en_curso: int
    terminadas: int
    descartadas: int
    completada: bool
    pendientes_de_inicio: int


def saldos_lote(lote: Lote, estaciones: list[Estacion]) -> list[SaldoEstacion]:
    totales = {
        (fila["estacion_id"], fila["tipo"]): fila["total"]
        for fila in lote.avances.values("estacion_id", "tipo").annotate(total=Sum("cantidad"))
    }
    descartes = descartes_lote(lote)
    return calcular_saldos(lote.cantidad, estaciones, totales, descartes)


def calcular_saldos(
    cantidad: int,
    estaciones: list[Estacion],
    totales: dict[tuple[int, str], int],
    descartes: dict[int, int],
) -> list[SaldoEstacion]:
    """Saldos por estación activa de un lote.

    Una correa descartada se repone: el lote siempre debe completar `cantidad` correas
    buenas. Las descartadas en cualquier estación vuelven a quedar por cortar en la primera,
    que recibe `cantidad` más todos los descartes, y pasan de nuevo por todas las estaciones.
    Cada estación termina cuando sus correas terminadas cubren `cantidad` más lo que se
    descartó en las estaciones siguientes.
    """
    posteriores = sum(descartes.get(estacion.pk, 0) for estacion in estaciones)
    disponible = cantidad + posteriores
    saldos = []
    for estacion in estaciones:
        iniciadas = totales.get((estacion.pk, TipoAvance.INICIO), 0)
        terminadas = totales.get((estacion.pk, TipoAvance.TERMINO), 0)
        descartadas = descartes.get(estacion.pk, 0)
        posteriores -= descartadas
        objetivo = cantidad + posteriores
        en_curso = iniciadas - terminadas - descartadas
        saldos.append(
            SaldoEstacion(
                estacion,
                max(0, disponible - iniciadas) if not en_curso else 0,
                en_curso,
                terminadas,
                descartadas,
                terminadas >= objetivo,
                max(0, disponible - iniciadas),
            )
        )
        disponible = terminadas
    return saldos


def descartes_lote(lote: Lote) -> dict[int, int]:
    return {
        fila["estacion_id"]: fila["total"]
        for fila in lote.defectos.filter(resolucion=ResolucionDefecto.DESCARTAR)
        .values("estacion_id")
        .annotate(total=Sum("cantidad"))
    }


def actualizar_estado_lote(lote: Lote, pedido: Pedido, estaciones: list[Estacion]) -> None:
    completo = saldos_lote(lote, estaciones)[-1].completada
    lote.estado = EstadoProduccion.TERMINADO if completo else EstadoProduccion.EN_CURSO
    lote.save(update_fields=["estado"])
    orden = lote.orden
    orden.estado = (
        EstadoProduccion.TERMINADO
        if completo and not orden.lotes.exclude(estado=EstadoProduccion.TERMINADO).exists()
        else EstadoProduccion.EN_CURSO
    )
    orden.save(update_fields=["estado"])
    if pedido.estado == EstadoPedido.CONFIRMADO:
        pedido.estado = EstadoPedido.EN_PRODUCCION
        pedido.save(update_fields=["estado"])


@transaction.atomic
def registrar_avance(
    *, usuario: Usuario, codigo: UUID, estacion_id: int, tipo: str, cantidad: int, clave: UUID
) -> RegistroAvance:
    if not usuario.has_perm("produccion.registrar_avance"):
        raise PermissionDenied
    referencia = Lote.objects.select_related("orden").get(codigo_qr=codigo)
    # Serializa también los avances de otros lotes al actualizar el estado de la orden.
    pedido = Pedido.objects.select_for_update().get(pk=referencia.orden.pedido_id)
    lote = Lote.objects.select_for_update().get(pk=referencia.pk)
    estaciones = list(Estacion.objects.filter(activa=True))
    estacion = next((e for e in estaciones if e.pk == estacion_id), None)
    if estacion is None or not puede_operar_estacion(usuario, estacion):
        raise PermissionDenied
    existente = RegistroAvance.objects.filter(clave_cliente=clave).first()
    if existente is not None:
        return _comprobar_reintento(existente, lote, estacion, usuario, tipo, cantidad)
    if pedido.estado not in ESTADOS_CON_AVANCE or lote.estado == EstadoProduccion.TERMINADO:
        raise ValidationError("El lote ya no admite avances.")
    saldo = next(fila for fila in saldos_lote(lote, estaciones) if fila.estacion == estacion)
    if tipo == TipoAvance.INICIO:
        limite = saldo.pendientes_de_inicio
    elif tipo == TipoAvance.TERMINO:
        limite = saldo.en_curso
    else:
        raise ValidationError("El tipo de avance no es válido.")
    if not 1 <= cantidad <= limite:
        raise ValidationError(
            f"En esta estación se pueden registrar hasta {limite} correas para esta acción."
        )
    avance, creado = RegistroAvance.objects.get_or_create(
        clave_cliente=clave,
        defaults={
            "lote": lote,
            "estacion": estacion,
            "usuario": usuario,
            "tipo": tipo,
            "cantidad": cantidad,
            "ocurrido_en": timezone.now(),
        },
    )
    if not creado:
        return _comprobar_reintento(avance, lote, estacion, usuario, tipo, cantidad)
    if tipo == TipoAvance.TERMINO:
        liquidar_corte(lote, avance, estaciones[0].pk)
    actualizar_estado_lote(lote, pedido, estaciones)
    registrar(
        usuario, "registrar_avance", avance, f"{avance.get_tipo_display()} · {cantidad} correas"
    )
    return avance


@transaction.atomic
def registrar_trabajo_realizado(
    *, usuario: Usuario, codigo: UUID, estacion_id: int, cantidad: int, clave: UUID
) -> None:
    """Guarda juntos los avances de un trabajo que aún no tiene inicio registrado."""
    for tipo in (TipoAvance.INICIO, TipoAvance.TERMINO):
        registrar_avance(
            usuario=usuario,
            codigo=codigo,
            estacion_id=estacion_id,
            cantidad=cantidad,
            tipo=tipo,
            clave=uuid5(clave, "inicio" if tipo == TipoAvance.INICIO else "termino"),
        )


@transaction.atomic
def completar_orden(*, usuario: Usuario, codigo: UUID, clave: UUID) -> None:
    """Registra el trabajo pendiente de todos los lotes en el orden de las estaciones."""
    if usuario.rol != Rol.OPERARIO or not usuario.has_perm("produccion.registrar_avance"):
        raise PermissionDenied
    referencia = Lote.objects.select_related("orden").get(codigo_qr=codigo)
    pedido = Pedido.objects.select_for_update().get(pk=referencia.orden.pedido_id)
    lotes = referencia.orden.lotes.exclude(estado=EstadoProduccion.TERMINADO).order_by("pk")
    if pedido.estado not in ESTADOS_CON_AVANCE:
        raise ValidationError("La orden ya no admite avances.")
    estaciones = list(Estacion.objects.filter(activa=True))
    if not estaciones:
        raise ValidationError("La orden requiere al menos una estación activa.")

    for lote in lotes:
        for posicion, estacion in enumerate(estaciones):
            saldo = saldos_lote(lote, estaciones)[posicion]
            clave_estacion = uuid5(clave, f"{lote.pk}/{estacion.pk}")
            if saldo.pendientes_de_inicio:
                registrar_avance(
                    usuario=usuario,
                    codigo=lote.codigo_qr,
                    estacion_id=estacion.pk,
                    tipo=TipoAvance.INICIO,
                    cantidad=saldo.pendientes_de_inicio,
                    clave=uuid5(clave_estacion, "inicio"),
                )
            cantidad = saldo.en_curso + saldo.pendientes_de_inicio
            if cantidad:
                registrar_avance(
                    usuario=usuario,
                    codigo=lote.codigo_qr,
                    estacion_id=estacion.pk,
                    tipo=TipoAvance.TERMINO,
                    cantidad=cantidad,
                    clave=uuid5(clave_estacion, "termino"),
                )


def _comprobar_reintento(
    avance: RegistroAvance,
    lote: Lote,
    estacion: Estacion,
    usuario: Usuario,
    tipo: str,
    cantidad: int,
) -> RegistroAvance:
    if (avance.lote_id, avance.estacion_id, avance.usuario_id, avance.tipo, avance.cantidad) != (
        lote.pk,
        estacion.pk,
        usuario.pk,
        tipo,
        cantidad,
    ):
        raise ValidationError("La clave de avance ya pertenece a otra operación.")
    return avance
