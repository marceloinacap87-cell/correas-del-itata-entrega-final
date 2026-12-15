"""Configuración de la app de producción (se construye en un incremento posterior)."""

from django.apps import AppConfig


class ProduccionConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "apps.produccion"
    verbose_name = "Producción"
