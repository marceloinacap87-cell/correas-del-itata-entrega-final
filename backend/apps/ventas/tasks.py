"""Vencimiento de propuestas que siguen pendientes de respuesta."""

from celery import shared_task
from django.utils import timezone

from .aprobaciones import vencer_propuesta
from .models import EstadoPedido, Pedido


@shared_task
def vencer_propuestas() -> int:
    ahora = timezone.now()
    ids = list(
        Pedido.objects.filter(
            estado=EstadoPedido.APROBADO,
            vence_propuesta__lte=ahora,
            aprobado_por__isnull=False,
        )
        .order_by("pk")
        .values_list("pk", flat=True)
    )
    return sum(vencer_propuesta(pedido_id=pedido_id, ahora=ahora) for pedido_id in ids)
