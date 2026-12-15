import logging
from datetime import timedelta

from celery import shared_task
from django.conf import settings
from django.core.exceptions import ValidationError
from django.db.models import Q
from django.utils import timezone

from apps.facturacion.models import EstadoPago

from .checkout import registrar_fallo_conciliacion, resolver_pago
from .flow import FlowError
from .models import EncargoTienda
from .webpay import WebpayError

logger = logging.getLogger(__name__)


@shared_task
def conciliar_pagos_vencidos() -> int:
    """Concilia los encargos vencidos hace más del margen cuyo próximo intento ya llegó.

    El margen (TIENDA_MARGEN_CONCILIACION_SEGUNDOS) deja terminar un retorno legítimo que
    llamó a `commit` justo antes de `vence_en`: sin él, la tarea podía consultar `status`,
    ver INITIALIZED y cancelar el pedido mientras el commit todavía capturaba el dinero.
    Un fallo de Webpay o de dominio en un encargo no detiene la tarea: el encargo se
    posterga con espera creciente y, tras el último intento, pasa a revisión.
    """
    ahora = timezone.now()
    margen = timedelta(seconds=settings.TIENDA_MARGEN_CONCILIACION_SEGUNDOS)
    ids = list(
        EncargoTienda.objects.filter(
            Q(proximo_intento__isnull=True) | Q(proximo_intento__lte=ahora),
            vence_en__lte=ahora - margen,
            pago__estado=EstadoPago.PENDIENTE,
            requiere_revision=False,
        )
        .order_by("vence_en")
        .values_list("pk", flat=True)[:30]
    )
    resueltos = 0
    for encargo_id in ids:
        try:
            encargo = resolver_pago(encargo_id)
        except (WebpayError, FlowError, ValidationError) as error:
            logger.warning("No se pudo conciliar el encargo %s: %s", encargo_id, error)
            _postergar(encargo_id, str(error) or type(error).__name__)
        except Exception as error:
            # Un error inesperado en un encargo no debe trabar la cola de los demás.
            logger.exception("Error inesperado al conciliar el encargo %s", encargo_id)
            _postergar(encargo_id, type(error).__name__)
        else:
            resueltos += encargo.pago.estado != EstadoPago.PENDIENTE
    return resueltos


def _postergar(encargo_id: int, motivo: str) -> None:
    try:
        registrar_fallo_conciliacion(encargo_id, motivo)
    except Exception:
        logger.exception("No se pudo postergar la conciliación del encargo %s", encargo_id)
