"""Datos de marca disponibles en todas las plantillas (D-46)."""

from typing import Any

from django.conf import settings
from django.http import HttpRequest


def marca(request: HttpRequest) -> dict[str, Any]:
    """Nombre visible del sitio, razón social y dominio, definidos en un solo lugar.

    El nombre visible es la marca de la página; la razón social es la empresa que emite boletas
    y facturas ante el SII, y no cambia con la marca.
    """
    return {
        "nombre_sitio": settings.NOMBRE_SITIO,
        "razon_social": settings.RAZON_SOCIAL,
        "dominio_sitio": settings.DOMINIO_SITIO,
    }
