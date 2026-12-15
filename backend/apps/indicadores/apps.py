"""Configuración de la app de indicadores (se construye en un incremento posterior)."""

from django.apps import AppConfig


class IndicadoresConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "apps.indicadores"
    verbose_name = "Indicadores"
