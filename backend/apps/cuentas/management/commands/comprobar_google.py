"""Diagnóstico local de Gmail y acceso Google, sin mostrar secretos ni enviar correo."""

from django.conf import settings
from django.core.management import BaseCommand


class Command(BaseCommand):
    help = "Muestra el estado de Gmail y Google OAuth sin conectarse ni exponer credenciales."

    def handle(self, *args, **options):
        self.stdout.write(f"Correo de contacto: {settings.CORREO_CONTACTO}")
        gmail = settings.CORREO_PROVEEDOR == "gmail"
        self.stdout.write(
            f"Perfil Gmail: {'seleccionado' if gmail else 'pendiente de seleccionar'}"
        )
        if gmail:
            self.stdout.write(f"SMTP: {settings.EMAIL_HOST}:{settings.EMAIL_PORT}")
            self.stdout.write(f"Cuenta remitente: {settings.EMAIL_HOST_USER}")
            self.stdout.write(
                "Contraseña de aplicación: "
                + ("configurada" if settings.EMAIL_HOST_PASSWORD else "pendiente")
            )
        oauth = bool(settings.GOOGLE_CLIENT_ID and settings.GOOGLE_CLIENT_SECRET)
        self.stdout.write(
            f"Google OAuth: {'configurado' if oauth else 'pendiente de credenciales'}"
        )
        self.stdout.write(
            f"Callback publicado: https://{settings.DOMINIO_SITIO}/cuentas/google/login/callback/"
        )
        self.stdout.write("Este diagnóstico no comprueba la entrega ni contacta a Google.")
