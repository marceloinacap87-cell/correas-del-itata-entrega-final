"""Servicios de inventario de productos terminados (stock físico, reservado y disponible).

Mantiene separado el stock de productos terminados del inventario de materias primas
(`Material`), con bloqueo de filas (`select_for_update`), idempotencia por UUID y trazabilidad
en `Bitacora`.
"""

from collections.abc import Iterable
from datetime import datetime
from uuid import NAMESPACE_URL, UUID, uuid5

from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction
from django.db.models import F

from apps.catalogo.models import Variante
from apps.cuentas.models import Usuario
from apps.cuentas.services import MAX_MOTIVO, recortar_motivo, registrar
from apps.ventas.models import Pedido

from .models import (
    EstadoReserva,
    MovimientoProductoTerminado,
    ReservaProductoTerminado,
    StockProductoTerminado,
    TipoMovimientoPT,
)


def disponible_pt_por_variantes(variante_ids: Iterable[int]) -> dict[int, int]:
    """Devuelve `{variante_id: disponible}` (stock físico menos reservado) en una consulta."""
    ids = list(set(variante_ids))
    if not ids:
        return {}
    disponibles = dict.fromkeys(ids, 0)
    for variante_id, fisico, reservado in StockProductoTerminado.objects.filter(
        variante_id__in=ids
    ).values_list("variante_id", "stock_fisico", "stock_reservado"):
        disponibles[variante_id] = max(0, fisico - reservado)
    return disponibles


def disponible_pt(variante_id: int) -> int:
    """Unidades terminadas disponibles para venta inmediata de una variante."""
    return disponible_pt_por_variantes([variante_id]).get(variante_id, 0)


def _bloquear_stocks(variante_ids: Iterable[int]) -> dict[int, StockProductoTerminado]:
    """Bloquea las filas de `StockProductoTerminado` ordenadas por `variante_id` (sin deadlocks)."""
    ids = sorted(set(variante_ids))
    if not ids:
        return {}
    existentes = set(
        StockProductoTerminado.objects.filter(variante_id__in=ids).values_list(
            "variante_id", flat=True
        )
    )
    faltantes = [pk for pk in ids if pk not in existentes]
    if faltantes:
        StockProductoTerminado.objects.bulk_create(
            [StockProductoTerminado(variante_id=pk) for pk in faltantes],
            ignore_conflicts=True,
        )
    filas = (
        StockProductoTerminado.objects.select_for_update()
        .filter(variante_id__in=ids)
        .order_by("variante_id")
    )
    return {fila.variante_id: fila for fila in filas}


@transaction.atomic
def registrar_movimiento_pt(
    *,
    usuario: Usuario,
    variante: Variante,
    tipo: str,
    cantidad: int,
    referencia: str,
    motivo: str,
    clave: UUID,
) -> MovimientoProductoTerminado:
    """Registra una entrada, devolución o ajuste manual de producto terminado (idempotente)."""
    permiso = (
        "inventario.aprobar_ajuste"
        if tipo == TipoMovimientoPT.AJUSTE
        else "inventario.registrar_movimiento"
    )
    if not usuario.has_perm(permiso):
        raise PermissionDenied
    existente = MovimientoProductoTerminado.objects.filter(clave_operacion=clave).first()
    if existente is not None:
        return existente
    motivo = motivo.strip()
    referencia = referencia.strip()[:60]
    if tipo not in (
        TipoMovimientoPT.ENTRADA_INICIAL,
        TipoMovimientoPT.ENTRADA_PRODUCCION,
        TipoMovimientoPT.DEVOLUCION,
        TipoMovimientoPT.AJUSTE,
    ):
        raise ValidationError("Tipo de movimiento de producto terminado no admitido.")
    if tipo == TipoMovimientoPT.AJUSTE:
        if cantidad == 0:
            raise ValidationError("El ajuste debe ser distinto de cero.")
        if not motivo:
            raise ValidationError("Indica el motivo del ajuste de producto terminado.")
    elif cantidad <= 0:
        raise ValidationError("La cantidad de entrada debe ser positiva.")

    stock = _bloquear_stocks([variante.pk])[variante.pk]
    nuevo_fisico = stock.stock_fisico + cantidad
    if nuevo_fisico < 0:
        raise ValidationError("El movimiento dejaría el stock físico en negativo.")
    if nuevo_fisico < stock.stock_reservado:
        raise ValidationError(
            "El movimiento dejaría el stock físico por debajo del stock reservado."
        )
    stock.stock_fisico = nuevo_fisico
    stock.save(update_fields=["stock_fisico", "actualizado_en"])
    movimiento = MovimientoProductoTerminado.objects.create(
        variante=variante,
        usuario=usuario,
        tipo=tipo,
        cantidad=cantidad,
        referencia=referencia,
        motivo=motivo[:MAX_MOTIVO],
        clave_operacion=clave,
    )
    registrar(
        usuario,
        f"movimiento_pt_{tipo}",
        movimiento,
        recortar_motivo(f"{variante} · {cantidad:+d} · {motivo or referencia}"),
    )
    return movimiento


def reservar_pt(
    pedido: Pedido, *, vence_en: datetime | None = None
) -> list[ReservaProductoTerminado]:
    """Reserva stock de productos terminados para todas las líneas del pedido.

    El llamador mantiene una transacción atómica. Nunca admite faltante: si falta una sola
    unidad en cualquier línea, lanza `ValidationError` y no reserva nada.
    """
    lineas = list(pedido.lineas.select_related("variante").order_by("pk"))
    if not lineas:
        raise ValidationError("El pedido no tiene líneas para reservar.")
    requerido: dict[int, int] = {}
    for linea in lineas:
        pendiente = linea.cantidad - linea.cantidad_entregada
        if pendiente > 0:
            requerido[linea.variante_id] = requerido.get(linea.variante_id, 0) + pendiente
    stocks = _bloquear_stocks(requerido.keys())
    # Solo las variantes con saldo pendiente: una línea ya entregada completa no tiene stock
    # bloqueado ni algo que reservar.
    agotadas = [
        str(linea.variante)
        for linea in lineas
        if linea.variante_id in requerido
        and stocks[linea.variante_id].disponible < requerido[linea.variante_id]
    ]
    if agotadas:
        raise ValidationError(
            f"Sin stock disponible suficiente para: {', '.join(dict.fromkeys(agotadas))}."
        )
    for variante_id, cantidad in requerido.items():
        stocks[variante_id].stock_reservado += cantidad
    StockProductoTerminado.objects.bulk_update(stocks.values(), ["stock_reservado"])
    reservas = ReservaProductoTerminado.objects.bulk_create(
        [
            ReservaProductoTerminado(
                pedido=pedido,
                linea_pedido=linea,
                variante=linea.variante,
                cantidad=linea.cantidad - linea.cantidad_entregada,
                vence_en=vence_en,
            )
            for linea in lineas
            if linea.cantidad > linea.cantidad_entregada
        ]
    )
    return list(reservas)


def confirmar_reserva_pt(pedido: Pedido) -> None:
    """Consolida las reservas temporales del checkout cuando el pago es autorizado."""
    ReservaProductoTerminado.objects.filter(
        pedido=pedido, estado=EstadoReserva.VIGENTE, vence_en__isnull=False
    ).update(vence_en=None)


def liberar_reserva_pt(pedido: Pedido) -> int:
    """Libera todas las reservas PT vigentes del pedido (pago rechazado, vencido o cancelación)."""
    candidatas = list(
        ReservaProductoTerminado.objects.select_for_update()
        .filter(pedido=pedido, estado=EstadoReserva.VIGENTE)
        .order_by("variante_id", "pk")
    )
    if not candidatas:
        return 0
    stocks = _bloquear_stocks(r.variante_id for r in candidatas)
    total_liberado = 0
    for reserva in candidatas:
        saldo = reserva.pendiente
        if saldo > 0:
            stocks[reserva.variante_id].stock_reservado -= saldo
            reserva.liberada += saldo
            total_liberado += saldo
        reserva.estado = EstadoReserva.LIBERADA
        reserva.vence_en = None
    StockProductoTerminado.objects.bulk_update(stocks.values(), ["stock_reservado"])
    ReservaProductoTerminado.objects.bulk_update(candidatas, ["liberada", "estado", "vence_en"])
    return total_liberado


def descontar_pt_por_despacho(
    *,
    pedido: Pedido,
    cantidades_por_linea: dict[int, int],
    usuario: Usuario,
    referencia: str,
    clave_despacho: UUID,
) -> None:
    """Descuenta físico y reservado de PT al registrar un despacho desde bodega de PT.

    El llamador mantiene una transacción atómica. Es idempotente por `clave_despacho`.
    """
    if not cantidades_por_linea:
        return
    reservas = list(
        ReservaProductoTerminado.objects.select_for_update()
        .select_related("variante")
        .filter(
            pedido=pedido,
            linea_pedido_id__in=cantidades_por_linea.keys(),
            estado=EstadoReserva.VIGENTE,
        )
        .order_by("variante_id", "pk")
    )
    por_linea = {r.linea_pedido_id: r for r in reservas}
    if len(por_linea) != len(cantidades_por_linea):
        raise ValidationError("El pedido no tiene reserva vigente de producto terminado.")
    stocks = _bloquear_stocks(r.variante_id for r in reservas)
    for linea_id, cantidad in cantidades_por_linea.items():
        reserva = por_linea[linea_id]
        if cantidad <= 0 or cantidad > reserva.pendiente:
            raise ValidationError(
                f"La cantidad a despachar ({cantidad}) supera la reserva disponible "
                f"de {reserva.variante} ({reserva.pendiente})."
            )
        clave_mov = uuid5(NAMESPACE_URL, f"salida-pt:{clave_despacho}:linea:{linea_id}")
        if MovimientoProductoTerminado.objects.filter(clave_operacion=clave_mov).exists():
            continue
        stock = stocks[reserva.variante_id]
        if stock.stock_fisico < cantidad or stock.stock_reservado < cantidad:
            raise ValidationError(
                f"Stock insuficiente en bodega de terminados para {reserva.variante}."
            )
        stock.stock_fisico -= cantidad
        stock.stock_reservado -= cantidad
        reserva.despachada += cantidad
        if reserva.pendiente == 0:
            reserva.estado = EstadoReserva.CONSUMIDA
        MovimientoProductoTerminado.objects.create(
            variante=reserva.variante,
            usuario=usuario,
            tipo=TipoMovimientoPT.SALIDA_DESPACHO,
            cantidad=-cantidad,
            referencia=referencia[:60],
            motivo=f"Despacho pedido N° {pedido.numero}",
            clave_operacion=clave_mov,
        )
    StockProductoTerminado.objects.bulk_update(stocks.values(), ["stock_fisico", "stock_reservado"])
    ReservaProductoTerminado.objects.bulk_update(reservas, ["despachada", "estado"])


def revertir_pt_por_despacho_fallido(
    *,
    pedido: Pedido,
    cantidades_por_linea: dict[int, int],
    usuario: Usuario,
    referencia: str,
    clave_despacho: UUID,
    motivo: str,
) -> None:
    """Devuelve al stock físico y reservado de PT las unidades de un despacho fallido."""
    if not cantidades_por_linea:
        return
    reservas = list(
        ReservaProductoTerminado.objects.select_for_update()
        .select_related("variante")
        .filter(pedido=pedido, linea_pedido_id__in=cantidades_por_linea.keys())
        .order_by("variante_id", "pk")
    )
    por_linea = {r.linea_pedido_id: r for r in reservas}
    stocks = _bloquear_stocks(r.variante_id for r in reservas)
    for linea_id, cantidad in cantidades_por_linea.items():
        reserva = por_linea.get(linea_id)
        if reserva is None or cantidad <= 0:
            continue
        clave_mov = uuid5(NAMESPACE_URL, f"devolucion-pt:{clave_despacho}:linea:{linea_id}")
        if MovimientoProductoTerminado.objects.filter(clave_operacion=clave_mov).exists():
            continue
        stock = stocks[reserva.variante_id]
        stock.stock_fisico += cantidad
        stock.stock_reservado += cantidad
        reserva.despachada = max(0, reserva.despachada - cantidad)
        if reserva.pendiente > 0:
            reserva.estado = EstadoReserva.VIGENTE
        MovimientoProductoTerminado.objects.create(
            variante=reserva.variante,
            usuario=usuario,
            tipo=TipoMovimientoPT.DEVOLUCION,
            cantidad=cantidad,
            referencia=referencia[:60],
            motivo=recortar_motivo(f"Entrega fallida pedido N° {pedido.numero}: {motivo}"),
            clave_operacion=clave_mov,
        )
    StockProductoTerminado.objects.bulk_update(stocks.values(), ["stock_fisico", "stock_reservado"])
    ReservaProductoTerminado.objects.bulk_update(reservas, ["despachada", "estado"])


def saldos_pt_por_pedido(pedido: Pedido) -> dict[int, int]:
    """Devuelve `{linea_pedido_id: cantidad_pendiente_despacho}` de reservas PT vigentes."""
    return {
        r.linea_pedido_id: r.pendiente
        for r in ReservaProductoTerminado.objects.filter(
            pedido=pedido, estado=EstadoReserva.VIGENTE
        ).filter(cantidad__gt=F("despachada") + F("liberada"))
    }
