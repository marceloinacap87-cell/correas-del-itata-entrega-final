"""Entrada firmada para un adaptador de courier. La entrega conserva su confirmación interna.

Firma: `X-Courier-Firma` = HMAC-SHA256 en hexadecimal de `<timestamp>.<cuerpo>`, con
`X-Courier-Timestamp` en segundos desde la época (UTC). Se rechazan las firmas fuera de una
ventana de 5 minutos, para que un evento capturado no se pueda reenviar después. Durante una
rotación se acepta también `COURIER_API_SECRETO_ANTERIOR`.
"""

import hashlib
import hmac
import json
import time
from uuid import UUID

from django.conf import settings
from django.db import transaction
from django.http import HttpRequest, JsonResponse
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_POST

from apps.cuentas.services import registrar

from .models import Despacho, EventoCourier, MedioDespacho
from .postventa import ESTADOS_COURIER

VENTANA_FIRMA_SEGUNDOS = 300


def _firma_valida(cuerpo: bytes, marca: str, recibida: str) -> bool:
    """Compara en tiempo constante con el secreto vigente y, si existe, con el anterior."""
    if not marca.isascii() or not marca.isdigit() or len(marca) > 12:
        return False
    if abs(time.time() - int(marca)) > VENTANA_FIRMA_SEGUNDOS:
        return False
    if not recibida.isascii():
        return False
    mensaje = marca.encode() + b"." + cuerpo
    secretos = [settings.COURIER_API_SECRETO, settings.COURIER_API_SECRETO_ANTERIOR]
    valida = False
    for secreto in secretos:
        if secreto:
            firma = hmac.new(secreto.encode(), mensaje, hashlib.sha256).hexdigest()
            # Sin cortocircuito: se calculan ambas aunque la primera calce.
            valida = hmac.compare_digest(firma, recibida) or valida
    return valida


@csrf_exempt
@require_POST
def evento_courier(request: HttpRequest) -> JsonResponse:
    secreto = settings.COURIER_API_SECRETO
    empresa = settings.COURIER_NOMBRE
    if not secreto or not empresa:
        return JsonResponse({"error": "Integración deshabilitada"}, status=503)
    cuerpo = request.body
    if len(cuerpo) > 4096:
        return JsonResponse({"error": "Solicitud demasiado extensa"}, status=413)
    marca = request.headers.get("X-Courier-Timestamp", "")
    recibida = request.headers.get("X-Courier-Firma", "")
    if not _firma_valida(cuerpo, marca, recibida):
        return JsonResponse({"error": "Firma inválida o vencida"}, status=403)
    try:
        datos = json.loads(cuerpo)
        clave = UUID(datos["evento"])
        despacho_id = datos["despacho"]
        seguimiento = datos["seguimiento"]
        estado = datos["estado"]
        if (
            type(despacho_id) is not int
            or not 1 <= despacho_id <= 2**63 - 1
            or not isinstance(seguimiento, str)
            or not 1 <= len(seguimiento) <= 60
            or not isinstance(estado, str)
            or estado not in dict(ESTADOS_COURIER)
        ):
            raise ValueError
    except (KeyError, TypeError, ValueError, AttributeError):
        return JsonResponse({"error": "Datos de evento inválidos"}, status=400)
    with transaction.atomic():
        despacho = (
            Despacho.objects.select_for_update()
            .filter(
                pk=despacho_id,
                seguimiento=seguimiento,
                medio=MedioDespacho.COURIER,
            )
            .first()
        )
        if despacho is None:
            return JsonResponse({"error": "Seguimiento desconocido"}, status=404)
        fila, creada = EventoCourier.objects.get_or_create(
            clave=clave,
            defaults={
                "despacho": despacho,
                "empresa": empresa,
                "seguimiento": seguimiento,
                "estado": estado,
            },
        )
        if (fila.despacho_id, fila.empresa, fila.seguimiento, fila.estado, fila.usuario_id) != (
            despacho.pk,
            empresa,
            seguimiento,
            estado,
            None,
        ):
            return JsonResponse({"error": "Clave en conflicto"}, status=409)
        if creada:
            registrar(None, "recibir_evento_courier", fila, estado)
    return JsonResponse({"estado": "registrado" if creada else "duplicado"})
