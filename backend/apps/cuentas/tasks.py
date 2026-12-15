"""Tareas periódicas de cuentas: latido de Celery para /salud/ y limpieza de sesiones."""

import time

from celery import shared_task
from django.core.cache import cache
from django.core.management import call_command

# El worker escribe aquí la hora de su último latido; /salud/ la lee (apps.cuentas.views).
CLAVE_LATIDO = "salud:latido_celery"
# Beat lo programa cada minuto; /salud/ acepta hasta 3 minutos de atraso.
LATIDO_MAXIMO_SEGUNDOS = 180


@shared_task(ignore_result=True)
def latido() -> None:
    """Prueba que beat programa tareas y que un worker las ejecuta con el broker de Redis."""
    cache.set(CLAVE_LATIDO, time.time(), timeout=LATIDO_MAXIMO_SEGUNDOS * 10)


@shared_task(ignore_result=True)
def limpiar_sesiones() -> None:
    """Borra de la tabla de sesiones las que ya expiraron (Django no lo hace solo)."""
    call_command("clearsessions")


@shared_task(bind=True, ignore_result=True, max_retries=5)
def verificar_solicitud(self, solicitud_id: int) -> None:
    from apps.integraciones.tributario import ConsultaNoDisponible

    from .mayoristas import verificar_admision

    try:
        verificar_admision(solicitud_id)
    except ConsultaNoDisponible as error:
        raise self.retry(exc=error, countdown=60 * 2**self.request.retries) from error
