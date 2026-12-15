"""Histórico de ventas sintéticas exclusivo de la base aislada de presentación."""

from django.core.exceptions import ValidationError
from django.core.management import BaseCommand, CommandError

from apps.sitio.historico_demo import (
    exigir_base_demo,
    importar_historico,
    plan_historico,
)


class Command(BaseCommand):
    help = "Agrega 24 meses de pedidos, entregas, documentos y pagos simulados a la demo."

    def add_arguments(self, parser):
        parser.add_argument("--simular", action="store_true", help="Resume sin escribir datos.")

    def handle(self, *args, **options):
        try:
            exigir_base_demo()
            plan = plan_historico()
            ventas = [e for e in plan if not e.cancelado]
            self.stdout.write(
                f"SIMULACIÓN: {ventas[0].periodo:%Y-%m} a {ventas[-1].periodo:%Y-%m}; "
                f"{len(ventas)} ventas; {sum(e.cantidad for e in ventas)} correas; "
                f"{len(plan) - len(ventas)} pedidos cancelados."
            )
            if options["simular"]:
                self.stdout.write("Sin cambios en la base de datos.")
                return
            creados = importar_historico(plan)
        except ValidationError as error:
            raise CommandError("; ".join(error.messages)) from error
        self.stdout.write(self.style.SUCCESS(f"Histórico preparado: {creados} pedidos nuevos."))
