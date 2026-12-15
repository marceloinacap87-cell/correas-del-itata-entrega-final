"""Chequeo del contenedor `beat` (infra/compose.prod.yml).

Beat no responde a `celery inspect ping` (no es un worker). Con el DatabaseScheduler, cada
vez que envía una tarea actualiza `last_run_at` de su PeriodicTask, y lo guarda en la base
al sincronizar (cada 3 minutos). Si el latido, programado cada minuto, no se envía hace más
de MAXIMO_MINUTOS, beat está detenido o colgado. No depende del worker ni de Redis.
"""

from datetime import timedelta

from django.core.management.base import BaseCommand, CommandError
from django.utils import timezone
from django_celery_beat.models import PeriodicTask

TAREA = "latido-celery"
MAXIMO_MINUTOS = 10


class Command(BaseCommand):
    help = "Sale con error si beat no ha enviado el latido de Celery en los últimos minutos."

    def handle(self, *args: object, **opciones: object) -> None:
        ultimo = (
            PeriodicTask.objects.filter(name=TAREA).values_list("last_run_at", flat=True).first()
        )
        if ultimo is None or timezone.now() - ultimo > timedelta(minutes=MAXIMO_MINUTOS):
            raise CommandError("Beat no ha enviado el latido de Celery recientemente.")
        self.stdout.write("beat ok")
