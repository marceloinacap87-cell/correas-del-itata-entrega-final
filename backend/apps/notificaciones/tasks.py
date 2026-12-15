from celery import shared_task

from .services import escalar_pendientes, procesar_pendientes, reconciliar_resueltas


@shared_task
def distribuir_notificaciones() -> int:
    total = procesar_pendientes()
    reconciliar_resueltas()
    escalar_pendientes()
    return total + procesar_pendientes()
