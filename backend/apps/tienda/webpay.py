"""Adaptador de Transbank. Los montos que salen de la aplicación son pesos enteros."""

from typing import Any

from django.conf import settings
from requests.exceptions import RequestException
from transbank.error.transbank_error import TransbankError  # type: ignore[import-untyped]
from transbank.webpay.webpay_plus.transaction import Transaction  # type: ignore[import-untyped]

DESTINOS = {
    "integracion": "https://webpay3gint.transbank.cl/webpayserver/initTransaction",
    "produccion": "https://webpay3g.transbank.cl/webpayserver/initTransaction",
}


class WebpayError(Exception):
    """La pasarela no está configurada o no entregó una respuesta utilizable."""


def ambiente_activo() -> str:
    if settings.WEBPAY_MODO == "falso" and settings.WEBPAY_SIMULACION_HABILITADA:
        return "falso"
    ambiente = settings.WEBPAY_AMBIENTE
    if (
        settings.WEBPAY_MODO == "real"
        and ambiente in DESTINOS
        and settings.WEBPAY_CODIGO_COMERCIO
        and settings.WEBPAY_API_KEY
    ):
        return str(ambiente)
    raise WebpayError("El pago en línea no está disponible por ahora.")


def _llamar(ambiente: str, operacion: str, *argumentos: str | int) -> dict[str, Any]:
    if ambiente not in DESTINOS or ambiente != ambiente_activo():
        raise WebpayError("El ambiente de la transacción no está disponible.")
    construir = (
        Transaction.build_for_production
        if ambiente == "produccion"
        else Transaction.build_for_integration
    )
    cliente = construir(settings.WEBPAY_CODIGO_COMERCIO, settings.WEBPAY_API_KEY)
    cliente.options.timeout = 6
    try:
        respuesta = getattr(cliente, operacion)(*argumentos)
    except (TransbankError, RequestException, ValueError):
        raise WebpayError("No pudimos obtener respuesta de Webpay.") from None
    if not isinstance(respuesta, dict):
        raise WebpayError("Webpay entregó una respuesta inesperada.")
    return respuesta


def crear(ambiente: str, orden: str, sesion: str, monto: int, retorno: str) -> str:
    datos = _llamar(ambiente, "create", orden, sesion, monto, retorno)
    token = datos.get("token")
    if datos.get("url") != DESTINOS[ambiente] or not isinstance(token, str):
        raise WebpayError("Webpay entregó un destino de pago inesperado.")
    if not token or len(token) > 120:
        raise WebpayError("Webpay entregó un token inesperado.")
    return token


def consultar(ambiente: str, token: str, *, confirmar: bool) -> dict[str, Any]:
    if confirmar:
        try:
            return _llamar(ambiente, "commit", token)
        except WebpayError:
            # Una respuesta perdida puede corresponder a un pago ya autorizado.
            pass
    return _llamar(ambiente, "status", token)
