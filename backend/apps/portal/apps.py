"""Configuración del portal de clientes: carro, solicitud y seguimiento (HU-02 a HU-04)."""

from django.apps import AppConfig


class PortalConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "apps.portal"
    verbose_name = "Portal de clientes"
