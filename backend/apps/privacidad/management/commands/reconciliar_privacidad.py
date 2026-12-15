"""Exportación firmada y conciliación fuera de línea antes de reabrir tráfico."""

import json
import os
import re
from pathlib import Path

from allauth.account.models import EmailAddress
from allauth.socialaccount.models import SocialAccount, SocialToken
from django.core import signing
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from apps.cuentas.models import Usuario
from apps.cuentas.services import registrar
from apps.privacidad.models import BloqueoRestauracion, Cierre, Descarga
from apps.privacidad.services import huella_correo, huella_google

SALT = "hu80-restauracion-v1"


class Command(BaseCommand):
    help = "Exporta cierres firmados o concilia una restauración (simulación por defecto)."

    def add_arguments(self, parser):
        parser.add_argument("archivo", type=Path)
        parser.add_argument("--exportar", action="store_true")
        parser.add_argument("--aplicar", action="store_true")

    def handle(self, *args, **options):
        clave = os.environ.get("PRIVACIDAD_RESTAURACION_CLAVE", "")
        entorno = os.environ.get("PRIVACIDAD_RESTAURACION_ENTORNO", "")
        if len(clave) < 32 or not entorno:
            raise CommandError(
                "Configura clave independiente (mínimo 32 caracteres) y entorno de restauración."
            )
        archivo = options["archivo"]
        if options["exportar"]:
            if options["aplicar"]:
                raise CommandError("Exportar y aplicar son operaciones diferentes.")
            filas = {}
            for modelo in (Cierre, BloqueoRestauracion):
                for correo, google in modelo.objects.values_list("huella_correo", "huellas_google"):
                    filas.setdefault(correo, set()).update(google)
            datos = {
                "version": 1,
                "entorno": entorno,
                "control": huella_correo("control-restauracion"),
                "cierres": [{"correo": c, "google": sorted(g)} for c, g in sorted(filas.items())],
            }
            # Exclusivo: nunca sobrescribe una evidencia previa.
            with archivo.open("x", encoding="utf-8") as salida:
                salida.write(signing.dumps(datos, key=clave, salt=SALT))
            self.stdout.write(
                f"Exportación firmada: {len(filas)} cierres. "
                "Custodiar fuera del respaldo restaurable."
            )
            return
        try:
            datos = signing.loads(
                archivo.read_text(encoding="utf-8"), key=clave, salt=SALT, fallback_keys=[]
            )
            if (
                datos["version"] != 1
                or datos["entorno"] != entorno
                or datos["control"] != huella_correo("control-restauracion")
            ):
                raise ValueError
            filas = datos["cierres"]
            if not isinstance(filas, list):
                raise ValueError
            for fila in filas:
                if not isinstance(fila["google"], list) or not all(
                    isinstance(h, str) and re.fullmatch(r"[0-9a-f]{64}", h)
                    for h in [fila["correo"], *fila["google"]]
                ):
                    raise ValueError
        except (
            OSError,
            signing.BadSignature,
            ValueError,
            KeyError,
            TypeError,
            json.JSONDecodeError,
        ) as error:
            raise CommandError(
                "Archivo inválido, firma alterada o entorno/clave HMAC incompatibles."
            ) from error
        correos = {f["correo"] for f in filas}
        identidades = {h for f in filas for h in f["google"]}
        with transaction.atomic():
            usuarios_google = {
                cuenta.user_id
                for cuenta in SocialAccount.objects.filter(provider="google")
                if huella_google(cuenta.uid) in identidades
            }
            candidatos = [
                u
                for u in Usuario.objects.select_for_update().all()
                if huella_correo(u.correo) in correos or u.pk in usuarios_google
            ]
            # No permite que un archivo de cliente altere roles internos.
            if any(not u.es_cliente for u in candidatos):
                raise CommandError(
                    "Coincidencia con cuenta interna: detener y revisar manualmente."
                )
            if options["aplicar"]:
                for fila in filas:
                    bloqueo, _ = BloqueoRestauracion.objects.get_or_create(
                        huella_correo=fila["correo"], defaults={"huellas_google": fila["google"]}
                    )
                    bloqueo.huellas_google = sorted(
                        set(bloqueo.huellas_google) | set(fila["google"])
                    )
                    bloqueo.save(update_fields=["huellas_google"])
                for usuario in candidatos:
                    Cierre.objects.get_or_create(
                        usuario=usuario,
                        defaults={
                            "huella_correo": huella_correo(usuario.correo),
                            "huellas_google": [
                                huella_google(c.uid)
                                for c in SocialAccount.objects.filter(
                                    user=usuario, provider="google"
                                )
                            ],
                            "motivo_conservacion": (
                                "Cierre reaplicado tras restauración; obligaciones conservadas."
                            ),
                        },
                    )
                    SocialToken.objects.filter(account__user=usuario).delete()
                    SocialAccount.objects.filter(user=usuario).delete()
                    EmailAddress.objects.filter(user=usuario).delete()
                    Descarga.objects.filter(usuario=usuario).delete()
                    usuario.nombre = "Cuenta cerrada"
                    usuario.correo = f"cerrada-{usuario.pk}@cuentas.invalid"
                    usuario.is_active = False
                    usuario.version_sesion += 1
                    usuario.set_unusable_password()
                    usuario.save(
                        update_fields=[
                            "nombre",
                            "correo",
                            "is_active",
                            "version_sesion",
                            "password",
                        ]
                    )
                    registrar(
                        usuario,
                        "reconciliar_cierre",
                        usuario,
                        "Restauración con registro externo firmado",
                    )
        modo = "Aplicado" if options["aplicar"] else "Simulación sin cambios"
        self.stdout.write(f"{modo}: {len(filas)} bloqueos, {len(candidatos)} cuentas coincidentes.")
