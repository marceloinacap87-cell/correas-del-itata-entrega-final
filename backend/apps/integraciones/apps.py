"""Configuración de la app de integraciones externas (se construye en un incremento posterior)."""

from django.apps import AppConfig


class IntegracionesConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "apps.integraciones"
    verbose_name = "Integraciones"
