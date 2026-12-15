"""Regla única de despacho facturable (HU-107, CA-107.1 a CA-107.5; reutilizada por HU-92)."""

from django.db.models import Exists, OuterRef, QuerySet

from apps.ventas.models import Despacho, EstadoDespacho

from .models import DocumentoDespacho


def despachos_facturables(
    queryset: QuerySet[Despacho] | None = None,
) -> QuerySet[Despacho]:
    """Despachos con recepción de bodega (o migración), entrega confirmada y sin documento base."""
    base = queryset if queryset is not None else Despacho.objects.all()
    base_emitida = DocumentoDespacho.objects.filter(despacho_id=OuterRef("pk"), es_base=True)
    return base.filter(
        estado=EstadoDespacho.ENTREGADO,
        validacion__isnull=False,
    ).filter(~Exists(base_emitida))


def es_facturable(despacho: Despacho) -> bool:
    """Indica si un despacho cumple la regla única de facturación (CA-107.1 y CA-107.5)."""
    if despacho.pk is None:
        return False
    return despachos_facturables(Despacho.objects.filter(pk=despacho.pk)).exists()
