"""Sitio público: configuración de la empresa, catálogo web y páginas legales (I6, D-47)."""

from django.apps import AppConfig


class SitioConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "apps.sitio"
    verbose_name = "Sitio público"
