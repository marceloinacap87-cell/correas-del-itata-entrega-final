"""Configuración de la app de cuentas, roles y bitácora (HU-54, RNF-10).

Al arrancar conecta las señales que fijan la duración de la sesión.
"""

from django.apps import AppConfig


class CuentasConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "apps.cuentas"
    verbose_name = "Cuentas y bitácora"

    def ready(self) -> None:
        from . import signals  # noqa: F401
