"""Configuración de la app de facturación electrónica (se construye en un incremento posterior)."""

from django.apps import AppConfig


class FacturacionConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "apps.facturacion"
    verbose_name = "Facturación"
