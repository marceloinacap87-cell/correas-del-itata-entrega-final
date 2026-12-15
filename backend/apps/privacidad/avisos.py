"""Avisos de cierre persistidos con la misma transacción que el cierre."""

import logging

from django.conf import settings
from django.core.mail import send_mail
from django.db import transaction
from django.utils import timezone

from .models import AvisoCierre

logger = logging.getLogger(__name__)


@transaction.atomic
def enviar_aviso(pk):
    aviso = AvisoCierre.objects.select_for_update().select_related("cierre").get(pk=pk)
    if aviso.enviado_en:
        return False
    aviso.intentos += 1
    try:
        enviados = send_mail(
            f"{settings.NOMBRE_SITIO}: confirmación del cierre de tu cuenta",
            "Tu cuenta fue cerrada y sus accesos revocados.\n\n"
            "El cierre no elimina pedidos, pagos, documentos tributarios ni evidencias "
            "que deban conservarse por obligaciones aplicables. "
            "Puedes ejercer tus derechos por el canal de contacto de la política de privacidad.\n\n"
            f"Referencia de cierre: {aviso.cierre_id}",
            None,
            [aviso.destinatario],
        )
        if enviados != 1:
            raise OSError("Envío no confirmado")
    except Exception:
        # No registrar excepción SMTP, dirección ni contenido: pueden contener datos personales.
        logger.warning("Aviso de cierre %s pendiente de reintento", aviso.pk)
    else:
        aviso.enviado_en = timezone.now()
        aviso.destinatario = ""
    aviso.save(update_fields=["intentos", "enviado_en", "destinatario"])
    return bool(aviso.enviado_en)
