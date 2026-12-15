"""Derivación de la etapa actual a partir del estado y los hitos del pedido."""

from dataclasses import dataclass
from datetime import datetime

from django.db.models import Max, Sum, TextChoices

from apps.cuentas.models import Bitacora, Rol
from apps.facturacion.models import DocumentoDespacho, EstadoDocumento
from apps.produccion.models import EstadoProduccion, OrdenTrabajo, RecepcionLote, TipoAvance
from apps.ventas.models import Despacho, EstadoDespacho, EstadoPedido, OrigenAtencion, Pedido


class Etapa(TextChoices):
    EVALUACION = "evaluacion", "Registro y evaluación"
    MATERIALES = "materiales", "Visto bueno de materiales"
    APROBACION = "aprobacion", "Aprobación y confirmación"
    PREPARACION = "preparacion", "Preparación en bodega"
    ORDEN = "orden", "Órdenes de trabajo"
    FABRICACION = "fabricacion", "Fabricación"
    RECEPCION = "recepcion", "Recepción de terminados"
    ENTREGA = "entrega", "Despacho y entrega"
    FACTURACION = "facturacion", "Documento tributario"


SECCION_DE_ETAPA = {
    Etapa.EVALUACION: Rol.JEFE_COMERCIAL,
    Etapa.MATERIALES: Rol.JEFE_BODEGA,
    Etapa.APROBACION: Rol.DUENO,
    Etapa.PREPARACION: Rol.JEFE_BODEGA,
    Etapa.ORDEN: Rol.JEFE_PRODUCCION,
    Etapa.FABRICACION: Rol.OPERARIO,
    Etapa.RECEPCION: Rol.JEFE_BODEGA,
    Etapa.ENTREGA: Rol.JEFE_COMERCIAL,
    Etapa.FACTURACION: Rol.FINANZAS,
}


@dataclass(frozen=True)
class EtapaActual:
    etapa: Etapa
    rol_responsable: Rol
    desde: datetime


def _desde_bitacora(pedido: Pedido, acciones: tuple[str, ...]) -> datetime:
    fecha = (
        Bitacora.objects.filter(
            entidad=pedido._meta.label_lower, entidad_id=pedido.pk, accion__in=acciones
        )
        .values_list("creado_en", flat=True)
        .first()
    )
    return fecha or pedido.creado_en


def _actual(etapa: Etapa, desde: datetime) -> EtapaActual:
    return EtapaActual(etapa, SECCION_DE_ETAPA[etapa], desde)


def etapa_de(pedido: Pedido) -> EtapaActual | None:
    """Devuelve la etapa pendiente. Los pedidos cerrados no tienen un traspaso activo."""
    estado = pedido.estado
    if estado in (EstadoPedido.CANCELADO, EstadoPedido.RECHAZADO, EstadoPedido.PENDIENTE_PAGO):
        return None
    if estado == EstadoPedido.PENDIENTE_REVISION:
        return _actual(Etapa.EVALUACION, pedido.creado_en)
    if estado == EstadoPedido.EVALUADO:
        from apps.inventario.revisiones import revision_vigente, sigue_vigente

        revision = revision_vigente(pedido)
        if sigue_vigente(revision) and revision is not None:
            return _actual(Etapa.APROBACION, revision.creada_en)
        return _actual(Etapa.MATERIALES, _desde_bitacora(pedido, ("evaluar_pedido",)))
    if estado == EstadoPedido.APROBADO:
        return _actual(
            Etapa.APROBACION,
            _desde_bitacora(pedido, ("aprobar_pedido", "aprobar_sin_visto_bueno")),
        )
    if estado == EstadoPedido.CONFIRMADO:
        if pedido.origen_atencion == OrigenAtencion.STOCK_PT:
            return _actual(
                Etapa.PREPARACION,
                _desde_bitacora(pedido, ("autorizar_pago_webpay", "autorizar_pago_flow")),
            )
        return _actual(Etapa.ORDEN, _desde_bitacora(pedido, ("confirmar_propuesta",)))
    if estado == EstadoPedido.EN_PRODUCCION:
        orden = OrdenTrabajo.objects.filter(pedido=pedido).first()
        if orden is not None and orden.estado == EstadoProduccion.TERMINADO:
            lotes_orden = list(orden.lotes.values_list("pk", "cantidad"))
            recepciones = {
                fila["lote_id"]: (
                    int(fila["conf"] or 0) + int(fila["dif"] or 0),
                    fila["ultima"],
                )
                for fila in RecepcionLote.objects.filter(lote__orden=orden)
                .values("lote_id")
                .annotate(
                    conf=Sum("conformes", default=0),
                    dif=Sum("diferencia", default=0),
                    ultima=Max("creada_en"),
                )
            }
            if lotes_orden and all(
                recepciones.get(lote_id, (0, None))[0] >= cantidad
                for lote_id, cantidad in lotes_orden
            ):
                fechas_rec = [fecha for _, fecha in recepciones.values() if fecha is not None]
                desde_rec = max(fechas_rec) if fechas_rec else orden.creada_en
                return _actual(Etapa.ENTREGA, desde_rec)
            ultimo = (
                orden.lotes.filter(avances__tipo=TipoAvance.TERMINO)
                .order_by("-avances__ocurrido_en")
                .values_list("avances__ocurrido_en", flat=True)
                .first()
            )
            return _actual(Etapa.RECEPCION, ultimo or orden.creada_en)
        return _actual(Etapa.FABRICACION, orden.creada_en if orden else pedido.creado_en)
    if estado in (EstadoPedido.PARCIALMENTE_DESPACHADO, EstadoPedido.DESPACHADO):
        desde = (
            Bitacora.objects.filter(
                entidad=Despacho._meta.label_lower,
                entidad_id__in=pedido.despachos.values("pk"),
                accion="registrar_despacho",
            )
            .order_by("creado_en", "pk")
            .values_list("creado_en", flat=True)
            .first()
        )
        return _actual(Etapa.ENTREGA, desde or pedido.creado_en)
    emitidos = DocumentoDespacho.objects.filter(
        es_base=True, documento__estado=EstadoDocumento.EMITIDO
    ).values("despacho_id")
    pendiente = (
        pedido.despachos.filter(estado=EstadoDespacho.ENTREGADO)
        .exclude(pk__in=emitidos)
        .order_by("resuelto_en", "pk")
        .first()
    )
    return (
        _actual(Etapa.FACTURACION, pendiente.resuelto_en or pedido.creado_en) if pendiente else None
    )
