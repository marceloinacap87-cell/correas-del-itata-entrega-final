"""Limpieza técnica segura; ningún plazo legal se presume ni se aplica a pedidos."""

from django.core.management import BaseCommand
from django.db import transaction
from django.utils import timezone

from apps.privacidad.models import Descarga


class Command(BaseCommand):
    help = "Simula retirar enlaces de exportación vencidos; --aplicar ejecuta."

    def add_arguments(self, parser):
        parser.add_argument("--aplicar", action="store_true")

    @transaction.atomic
    def handle(self, *args, **options):
        filas = Descarga.objects.filter(vence_en__lte=timezone.now())
        cantidad = filas.count()
        if options["aplicar"]:
            filas.delete()
        self.stdout.write(
            f"{'Eliminados' if options['aplicar'] else 'Simulación'}: {cantidad} enlaces vencidos. "
            "Ningún pedido, documento ni cuenta eliminado."
        )
