"""Uniforma exclusivamente las cuentas de la base separada de demostración."""

from pathlib import Path

from allauth.account.models import EmailAddress
from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.management import BaseCommand, CommandError
from django.db import transaction

from apps.cuentas.models import Rol, Usuario
from apps.cuentas.services import registrar
from apps.sitio.clave_demo import CLAVE_PERFILES
from apps.sitio.historico_demo import exigir_base_demo


class Command(BaseCommand):
    help = (
        "Fija la clave compartida (variable CLAVE_PERFILES_DEMO) en las cuentas de la base demo "
        "y marca sus correos verificados."
    )

    def handle(self, *args, **options):
        try:
            exigir_base_demo()
        except ValidationError as error:
            raise CommandError("; ".join(error.messages)) from error
        with transaction.atomic():
            usuarios = list(Usuario.objects.select_for_update().order_by("pk"))
            actor = (
                Usuario.objects.filter(
                    is_active=True,
                    asignaciones_rol__rol=Rol.DUENO,
                    asignaciones_rol__revocado_en__isnull=True,
                )
                .order_by("pk")
                .first()
            )
            for usuario in usuarios:
                if not usuario.check_password(CLAVE_PERFILES):
                    usuario.set_password(CLAVE_PERFILES)
                    usuario.save(update_fields=["password"])
                    registrar(
                        actor,
                        "configurar_acceso_demo",
                        usuario,
                        "Clave de presentación actualizada por instrucción del usuario.",
                    )
                EmailAddress.objects.update_or_create(
                    user=usuario,
                    email=usuario.correo,
                    defaults={"verified": True, "primary": True},
                )
        archivo = Path(settings.BASE_DIR) / "datos_demo" / "clave_perfiles.txt"
        archivo.write_text(CLAVE_PERFILES, encoding="utf-8")
        self.stdout.write(
            self.style.SUCCESS(
                f"Acceso de presentación configurado: {len(usuarios)} cuentas de prueba."
            )
        )
