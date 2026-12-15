"""App de Celery del proyecto (`celery -A config` busca el atributo `app`)."""

import os

from celery import Celery
from celery.schedules import crontab

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings.dev")

app = Celery("correas_itata")
app.config_from_object("django.conf:settings", namespace="CELERY")
app.autodiscover_tasks()
app.conf.beat_schedule = {
    "enviar-documentos-pendientes": {
        "task": "apps.facturacion.tasks.despachar_documentos_pendientes",
        "schedule": crontab(minute="*"),
    },
    "conciliar-pagos-tienda": {
        "task": "apps.tienda.tasks.conciliar_pagos_vencidos",
        "schedule": crontab(minute="*/5"),
    },
    "vencer-propuestas-pendientes": {
        "task": "apps.ventas.tasks.vencer_propuestas",
        "schedule": crontab(minute="*/5"),
    },
    "alertas-abastecimiento-diarias": {
        "task": "apps.compras.tasks.actualizar_alertas",
        "schedule": crontab(hour=7, minute=0),
    },
    # Latido para /salud/: lo programa beat y lo ejecuta un worker (apps.cuentas.tasks).
    "latido-celery": {
        "task": "apps.cuentas.tasks.latido",
        "schedule": 60.0,
    },
    "limpiar-sesiones-diaria": {
        "task": "apps.cuentas.tasks.limpiar_sesiones",
        "schedule": crontab(hour=3, minute=30),
    },
    "cargar-bi-nocturna": {
        "task": "bi.cargar_nocturna",
        "schedule": crontab(hour=2, minute=0),
    },
}
