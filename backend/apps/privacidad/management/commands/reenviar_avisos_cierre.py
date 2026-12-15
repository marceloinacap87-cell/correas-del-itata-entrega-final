from django.core.management.base import BaseCommand

from apps.privacidad.avisos import enviar_aviso
from apps.privacidad.models import AvisoCierre


class Command(BaseCommand):
    help = "Lista avisos pendientes; --aplicar reintenta el correo real del perfil activo."

    def add_arguments(self, parser):
        parser.add_argument("--aplicar", action="store_true")

    def handle(self, *args, **options):
        pendientes = list(
            AvisoCierre.objects.filter(enviado_en__isnull=True).values_list("pk", flat=True)
        )
        enviados = sum(enviar_aviso(pk) for pk in pendientes) if options["aplicar"] else 0
        self.stdout.write(
            f"Pendientes encontrados: {len(pendientes)}. Envíos confirmados: {enviados}."
        )
