"""Configuración de la app de compras a proveedores (se construye en un incremento posterior)."""

from django.apps import AppConfig


class ComprasConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "apps.compras"
    verbose_name = "Compras"
