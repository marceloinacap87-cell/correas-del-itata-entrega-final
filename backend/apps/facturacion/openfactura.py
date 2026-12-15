"""Cliente de emisión para el ambiente de desarrollo de OpenFactura."""

import json
import re
from dataclasses import dataclass
from typing import Any

import httpx
from django.conf import settings

from .models import DocumentoTributario, EstadoDocumento

URL_DESARROLLO = "https://dev-api.haulmer.com/v2/dte/document"
PRECIO_JSON = re.compile(r'([,{]"PrcItem":)"([0-9]+(?:\.[0-9]+)?)"')


@dataclass(frozen=True)
class Resultado:
    estado: str
    folio: int | None = None
    token: str = ""
    mensaje: str = ""


def enviar(documento: DocumentoTributario) -> Resultado:
    if documento.ambiente != settings.OPENFACTURA_MODO:
        return Resultado(EstadoDocumento.CONCILIAR, mensaje="Cambió el ambiente de emisión.")
    if documento.ambiente == "falso":
        if not settings.OPENFACTURA_SIMULACION_HABILITADA:
            return Resultado(
                EstadoDocumento.RECHAZADO, mensaje="La simulación de documentos está deshabilitada."
            )
        return Resultado(EstadoDocumento.EMITIDO, documento.pk, f"simulado-{documento.clave_envio}")
    if documento.ambiente != "desarrollo" or not settings.OPENFACTURA_API_KEY:
        return Resultado(
            EstadoDocumento.RECHAZADO, mensaje="Falta configurar OpenFactura de desarrollo."
        )
    try:
        # El precio queda como decimal de texto en la base y viaja como número JSON exacto.
        cuerpo = PRECIO_JSON.sub(r"\1\2", json.dumps(documento.detalle, separators=(",", ":")))
        respuesta = httpx.post(
            URL_DESARROLLO,
            content=cuerpo.encode(),
            headers={
                "apikey": settings.OPENFACTURA_API_KEY,
                "Idempotency-Key": str(documento.clave_envio),
                "Content-Type": "application/json",
            },
            timeout=8,
        )
        datos: Any = respuesta.json()
    except (httpx.RequestError, ValueError):
        return Resultado(EstadoDocumento.PENDIENTE, mensaje="Respuesta de emisión no disponible.")
    if not isinstance(datos, dict):
        return Resultado(EstadoDocumento.PENDIENTE, mensaje="Respuesta de emisión no reconocida.")
    token = datos.get("TOKEN") or datos.get("token")
    token = token[:250] if isinstance(token, str) else ""
    folio = datos.get("FOLIO")
    if respuesta.is_success and type(folio) is int and folio > 0 and token:
        return Resultado(EstadoDocumento.EMITIDO, folio, token)
    error = datos.get("error")
    if isinstance(error, dict):
        codigo = str(error.get("code", ""))[:12]
        if codigo == "OF-06":
            token = token or str(error.get("token") or error.get("TOKEN") or "")[:250]
            return Resultado(
                EstadoDocumento.CONCILIAR, token=token, mensaje="OpenFactura ya recibió esta clave."
            )
        if (
            codigo
            in {
                "OF-01",
                "OF-02",
                "OF-03",
                "OF-04",
                "OF-05",
                "OF-07",
                "OF-08",
                "OF-09",
                "OF-10",
                "OF-20",
                "OF-23",
            }
            and respuesta.is_client_error
        ):
            mensaje = str(error.get("message", "Documento rechazado"))
            return Resultado(EstadoDocumento.RECHAZADO, mensaje=f"{codigo}: {mensaje}"[:300])
    return Resultado(EstadoDocumento.PENDIENTE, token=token, mensaje="Emisión sin confirmación.")


def recuperar_folio(documento: DocumentoTributario) -> int | None:
    """Busca por token de seguimiento en el registro de emisión del proveedor."""
    if (
        documento.ambiente != "desarrollo"
        or settings.OPENFACTURA_MODO != "desarrollo"
        or not settings.OPENFACTURA_API_KEY
        or not documento.token_proveedor
    ):
        return None
    for pagina in range(1, 4):
        try:
            respuesta = httpx.post(
                f"{URL_DESARROLLO}/issued",
                headers={"apikey": settings.OPENFACTURA_API_KEY},
                json={
                    "Page": str(pagina),
                    "TipoDTE": {"eq": str(documento.tipo)},
                    "FchEmis": {"eq": documento.fecha_emision.isoformat()},
                },
                timeout=4,
            )
            respuesta.raise_for_status()
            datos = respuesta.json()
        except (httpx.HTTPError, ValueError):
            return None
        if not isinstance(datos, dict) or not isinstance(datos.get("data"), list):
            return None
        for fila in datos["data"]:
            if (
                isinstance(fila, dict)
                and fila.get("token") == documento.token_proveedor
                and str(fila.get("TipoDTE")) == str(documento.tipo)
                and str(fila.get("MntTotal")) == str(documento.total)
                and type(fila.get("Folio")) is int
                and fila["Folio"] > 0
            ):
                return fila["Folio"]
        ultima = datos.get("last_page")
        if type(ultima) is not int or ultima <= pagina:
            break
    return None
