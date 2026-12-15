"""Tareas programadas del BI integrado (HU-101, T15.4)."""

from datetime import timedelta
from uuid import NAMESPACE_URL, uuid5

from celery import shared_task
from django.utils import timezone

from .carga import cargar

VENTANA_NOCTURNA_DIAS = 90


@shared_task(name="bi.cargar_nocturna")
def cargar_nocturna() -> int:
    """Recarga la ventana deslizante de los últimos 90 días de forma idempotente."""
    hoy = timezone.localdate()
    desde = hoy - timedelta(days=VENTANA_NOCTURNA_DIAS)
    clave = uuid5(NAMESPACE_URL, f"bi-nocturna:{hoy.isoformat()}")
    carga = cargar(desde=desde, hasta=hoy, clave=clave)
    return carga.pk
