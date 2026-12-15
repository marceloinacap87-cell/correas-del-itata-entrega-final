import json
from typing import Any

from django.core.management.base import BaseCommand


class Command(BaseCommand):
    help = "Configura el reintento por Celery Beat cada minuto (solo avisos internos)."

    def handle(self, *args: Any, **options: Any) -> None:
        from django_celery_beat.models import IntervalSchedule, PeriodicTask

        intervalo, _ = IntervalSchedule.objects.get_or_create(
            every=1, period=IntervalSchedule.MINUTES
        )
        PeriodicTask.objects.update_or_create(
            name="HU-81 distribución de notificaciones",
            defaults={
                "task": "apps.notificaciones.tasks.distribuir_notificaciones",
                "interval": intervalo,
                "crontab": None,
                "solar": None,
                "clocked": None,
                "args": json.dumps([]),
                "enabled": True,
            },
        )
        self.stdout.write(
            "Reintento interno programado cada minuto. Requiere worker y beat activos."
        )
