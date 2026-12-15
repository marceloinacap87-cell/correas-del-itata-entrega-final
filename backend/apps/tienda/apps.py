"""Configuración de la app de la tienda en línea (se construye en un incremento posterior)."""

from django.apps import AppConfig


class TiendaConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "apps.tienda"
    verbose_name = "Tienda"
