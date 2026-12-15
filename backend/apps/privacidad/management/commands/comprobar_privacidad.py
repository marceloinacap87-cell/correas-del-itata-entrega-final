"""Estado operativo sin datos de titulares ni afirmaciones de cumplimiento."""

from django.conf import settings
from django.core.management import BaseCommand
from django.utils import timezone

from apps.privacidad.models import AvisoCierre, Proveedor, Solicitud, Tratamiento
from apps.privacidad.services import vigente


class Command(BaseCommand):
    help = "Lista pendientes de configuración HU-80; no certifica cumplimiento jurídico."

    def handle(self, *args, **options):
        politica = vigente()
        self.stdout.write(f"Política versionada: {'presente' if politica else 'PENDIENTE'}")
        plazo = (
            "configurado; validar alcance"
            if settings.PRIVACIDAD_PLAZO_DIAS > 0
            else "PENDIENTE; definir por solicitud"
        )
        self.stdout.write(f"Plazo general de derechos: {plazo}")
        sin_vencimiento = Solicitud.objects.filter(vence_en__isnull=True).count()
        self.stdout.write(f"Solicitudes sin vencimiento: {sin_vencimiento}")
        vencidas = (
            Solicitud.objects.filter(vence_en__lt=timezone.localdate())
            .exclude(estado__in=[Solicitud.Estado.RESUELTA, Solicitud.Estado.DENEGADA])
            .count()
        )
        self.stdout.write(f"Solicitudes vencidas: {vencidas}")
        pendientes = AvisoCierre.objects.filter(enviado_en__isnull=True).count()
        self.stdout.write(f"Avisos de cierre pendientes: {pendientes}")
        self.stdout.write(
            "Tratamientos aprobados: "
            f"{Tratamiento.objects.filter(aprobada_en__isnull=False).count()}"
        )
        self.stdout.write(
            f"Proveedores revisados: {Proveedor.objects.filter(revisado_en__isnull=False).count()}"
        )
        self.stdout.write(
            "Comprobar contratos, transferencias, plazos, respaldos y política OAuth "
            "antes de publicar."
        )
