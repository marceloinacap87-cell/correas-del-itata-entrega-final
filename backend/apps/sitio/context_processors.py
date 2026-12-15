"""Procesador de contexto `sitio`: datos públicos de la empresa en todas las plantillas.

Se registra en TEMPLATES con "apps.sitio.context_processors.sitio". Entrega `sitio`, un objeto
perezoso: la configuración se consulta una sola vez por solicitud y solo si la plantilla la usa.
"""

from typing import Any

from django.conf import settings
from django.http import HttpRequest
from django.urls import reverse
from django.utils.functional import SimpleLazyObject

from apps.cuentas.models import Rol
from apps.portal import carro

from .menu import es_trabajador
from .publico import DatosSitio, datos_sitio

CLAVE_CARRO_TIENDA = "carro_tienda"


def _por_solicitud(request: HttpRequest) -> DatosSitio:
    datos: DatosSitio | None = getattr(request, "_datos_sitio", None)
    if datos is None:
        datos = datos_sitio()
        request._datos_sitio = datos  # type: ignore[attr-defined]
    return datos


def _datos_carrito(request: HttpRequest) -> tuple[int, str]:
    """Cantidad de unidades y enlace al carrito para el encabezado de clientes."""
    usuario = getattr(request, "user", None)
    if usuario is not None and es_trabajador(usuario):
        return 0, ""
    sesion = getattr(request, "session", None)
    if (
        usuario is not None
        and usuario.is_authenticated
        and getattr(usuario, "rol", None) == Rol.CLIENTE_EMPRESA
        and usuario.has_perm("ventas.solicitar_pedido")
    ):
        cantidad = sum(carro.leer(sesion).values()) if sesion is not None else 0
        return cantidad, reverse("portal:solicitar")
    cantidad = sum(carro.leer(sesion, CLAVE_CARRO_TIENDA).values()) if sesion is not None else 0
    destino = reverse("tienda:inicio")
    return cantidad, f"{destino}#carro-tienda" if cantidad else destino


def sitio(request: HttpRequest) -> dict[str, Any]:
    """`sitio.whatsapp`, `sitio.enlace_whatsapp`, `sitio.horario`, etc. (ver `DatosSitio`)."""
    from apps.cuentas.segundo_factor_correo import habilitado

    carrito_cantidad, carrito_url = _datos_carrito(request)
    return {
        "sitio": SimpleLazyObject(lambda: _por_solicitud(request)),
        "demo_local": getattr(settings, "ES_DEMO_LOCAL", False),
        "segundo_factor_correo": habilitado(),
        "carrito_cantidad": carrito_cantidad,
        "carrito_url": carrito_url,
    }
