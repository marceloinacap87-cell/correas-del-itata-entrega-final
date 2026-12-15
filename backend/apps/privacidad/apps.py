from django.apps import AppConfig


class PrivacidadConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "apps.privacidad"
    verbose_name = "Privacidad y derechos"

    def ready(self):
        from . import signals  # noqa: F401
