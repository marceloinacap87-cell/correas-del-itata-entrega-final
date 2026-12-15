from celery import shared_task
from django.db import IntegrityError, transaction
from django.utils import timezone

from apps.cuentas.services import registrar

from . import openfactura
from .documentos import reclamar
from .models import DocumentoTributario, EstadoDocumento


@shared_task
def enviar_documento(documento_id: int) -> None:
    reclamado = reclamar(documento_id)
    if reclamado is None:
        return
    resultado = openfactura.enviar(reclamado)
    with transaction.atomic():
        documento = DocumentoTributario.objects.select_for_update().get(pk=documento_id)
        if (documento.estado, documento.clave_envio, documento.intentos) != (
            EstadoDocumento.PENDIENTE,
            reclamado.clave_envio,
            reclamado.intentos,
        ):
            return
        documento.estado = resultado.estado
        documento.folio = resultado.folio
        documento.token_proveedor = resultado.token or documento.token_proveedor
        documento.error = resultado.mensaje
        try:
            with transaction.atomic():
                documento.save(update_fields=["estado", "folio", "token_proveedor", "error"])
        except IntegrityError:
            documento.estado = EstadoDocumento.CONCILIAR
            documento.folio = None
            documento.error = "El folio informado ya está registrado."
            documento.save(update_fields=["estado", "folio", "token_proveedor", "error"])
        if documento.estado != EstadoDocumento.PENDIENTE:
            registrar(None, "resultado_documento", documento, documento.get_estado_display())


@shared_task
def despachar_documentos_pendientes() -> None:
    ids = list(
        DocumentoTributario.objects.filter(
            estado=EstadoDocumento.PENDIENTE, siguiente_envio__lte=timezone.now()
        )
        .order_by("siguiente_envio")
        .values_list("pk", flat=True)[:50]
    )
    for documento_id in ids:
        enviar_documento.delay(documento_id)
