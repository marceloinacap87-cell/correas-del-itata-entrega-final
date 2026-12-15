"""Configuración de la app de ventas: clientes y pedidos (HU-01, HU-07)."""

from django.apps import AppConfig


class VentasConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "apps.ventas"
    verbose_name = "Ventas"
