"""Adaptador de Flow.cl (sandbox y producción). Los montos salen como pesos enteros."""

import hashlib
import hmac
from typing import Any

import requests
from django.conf import settings
from requests.exceptions import RequestException

BASES_API = {
    "sandbox": "https://sandbox.flow.cl/api",
    "produccion": "https://www.flow.cl/api",
}

DESTINOS = {
    "sandbox": "https://sandbox.flow.cl/app/web/pay.php",
    "produccion": "https://www.flow.cl/app/web/pay.php",
}

# Estados documentados en /payment/getStatus de Flow.
ESTADO_PENDIENTE = 1
ESTADO_PAGADO = 2
ESTADO_RECHAZADO = 3
ESTADO_ANULADO = 4
# Medio de pago "Pago mediante bancos / Usando Khipu" en Flow.
METODO_KHIPU = 22


class FlowError(Exception):
    """La pasarela Flow no está configurada o no entregó una respuesta utilizable."""


def ambiente_activo() -> str:
    if settings.FLOW_MODO == "falso" and settings.FLOW_SIMULACION_HABILITADA:
        return "falso"
    ambiente = settings.FLOW_AMBIENTE
    if (
        settings.FLOW_MODO == "real"
        and ambiente in BASES_API
        and settings.FLOW_API_KEY
        and settings.FLOW_SECRET_KEY
    ):
        return str(ambiente)
    raise FlowError("El pago con Flow no está disponible por ahora.")


def firmar(parametros: dict[str, str | int], secreto: str) -> str:
    """Firma HMAC-SHA256 de los parámetros ordenados alfabéticamente según API de Flow."""
    mensaje = "".join(f"{clave}{parametros[clave]}" for clave in sorted(parametros) if clave != "s")
    return hmac.new(secreto.encode("utf-8"), mensaje.encode("utf-8"), hashlib.sha256).hexdigest()


def _llamar(
    ambiente: str, metodo: str, ruta: str, parametros: dict[str, str | int]
) -> dict[str, Any]:
    if ambiente not in BASES_API or ambiente != ambiente_activo():
        raise FlowError("El ambiente de la transacción Flow no está disponible.")
    carga: dict[str, str | int] = {"apiKey": settings.FLOW_API_KEY, **parametros}
    carga["s"] = firmar(carga, settings.FLOW_SECRET_KEY)
    url = f"{BASES_API[ambiente]}{ruta}"
    try:
        if metodo == "POST":
            respuesta = requests.post(url, data=carga, timeout=6)
        else:
            respuesta = requests.get(url, params=carga, timeout=6)
        respuesta.raise_for_status()
        datos = respuesta.json()
    except (RequestException, ValueError):
        raise FlowError("No pudimos obtener respuesta de Flow.") from None
    if not isinstance(datos, dict):
        raise FlowError("Flow entregó una respuesta inesperada.")
    return datos


def crear(
    ambiente: str,
    orden: str,
    monto: int,
    correo: str,
    confirmacion: str,
    retorno: str,
    *,
    metodo_pago: int | None = None,
) -> str:
    parametros: dict[str, str | int] = {
        "commerceOrder": orden,
        "subject": f"Encargo {orden}",
        "currency": "CLP",
        "amount": monto,
        "email": correo,
        "urlConfirmation": confirmacion,
        "urlReturn": retorno,
    }
    if metodo_pago is not None:
        parametros["paymentMethod"] = metodo_pago
    datos = _llamar(ambiente, "POST", "/payment/create", parametros)
    token = datos.get("token")
    if datos.get("url") != DESTINOS[ambiente] or not isinstance(token, str):
        raise FlowError("Flow entregó un destino de pago inesperado.")
    if not token or len(token) > 120:
        raise FlowError("Flow entregó un token inesperado.")
    return token


def consultar(ambiente: str, token: str) -> dict[str, Any]:
    return _llamar(ambiente, "GET", "/payment/getStatus", {"token": token})
