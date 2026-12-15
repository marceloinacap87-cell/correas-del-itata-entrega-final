from typing import Any

from django.core.management.base import BaseCommand

from apps.notificaciones.services import (
    escalar_pendientes,
    procesar_pendientes,
    reconciliar_resueltas,
)


class Command(BaseCommand):
    help = "Reintenta la bandeja transaccional de notificaciones internas; no envía correos."

    def add_arguments(self, parser: Any) -> None:
        parser.add_argument(
            "--incluir-alertas",
            action="store_true",
            help="Incorpora alertas vigentes como estado actual; no reconstruye historial.",
        )

    def handle(self, *args: Any, **options: Any) -> None:
        if options["incluir_alertas"]:
            from django.db import transaction

            from apps.compras.models import AlertaAbastecimiento
            from apps.notificaciones.eventos import alerta_material

            with transaction.atomic():
                for alerta in AlertaAbastecimiento.objects.filter(cerrada_en=None).select_related(
                    "material"
                ):
                    alerta_material(alerta)
        total = procesar_pendientes()
        reconciliar_resueltas()
        escaladas = escalar_pendientes()
        total += procesar_pendientes()
        self.stdout.write(f"Eventos distribuidos: {total}. Escalamientos revisados: {escaladas}.")
