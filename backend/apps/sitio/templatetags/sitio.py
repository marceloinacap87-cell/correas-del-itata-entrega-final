"""Etiquetas del sitio: formato simple, menú de trabajadores y direcciones absolutas."""

from typing import Any
from urllib.parse import quote

from django import template
from django.http import HttpRequest
from django.utils.safestring import SafeString

from apps.cuentas.models import Rol, Usuario
from apps.cuentas.roles import ORDEN_VISTAS_DUENO, roles_de
from apps.sitio.formato import formato_simple as convertir
from apps.sitio.menu import GrupoMenu, es_trabajador
from apps.sitio.menu import menu_trabajador as armar_menu

register = template.Library()


def _roles_vigentes(usuario: Usuario) -> list[str]:
    """Roles vigentes leídos una vez por página (encabezado y barra del dueño)."""
    roles = getattr(usuario, "_roles_vigentes_pagina", None)
    if roles is None:
        roles = roles_de(usuario)
        usuario._roles_vigentes_pagina = roles  # type: ignore[attr-defined]
    return roles


@register.simple_tag
def opciones_rol(usuario: Usuario) -> list[tuple[str, str]]:
    return [(rol, Rol(rol).label) for rol in _roles_vigentes(usuario)]


@register.simple_tag
def vistas_dueno(usuario: Any) -> list[dict[str, Any]]:
    """{% vistas_dueno request.user as vistas %}: barra lateral del dueño; vacía para otros."""
    if not getattr(usuario, "is_authenticated", False) or not es_trabajador(usuario):
        return []
    asignados = set(_roles_vigentes(usuario))
    if Rol.DUENO not in asignados:
        return []
    return [
        {"rol": rol, "nombre": Rol(rol).label, "actual": rol == usuario.rol}
        for rol in ORDEN_VISTAS_DUENO
    ]


@register.filter
def formato_simple(texto: str | None) -> SafeString:
    """{{ texto|formato_simple }}: párrafos, títulos, listas y negrita, siempre escapados."""
    return convertir(texto)


@register.simple_tag(takes_context=True)
def menu_trabajador(context: dict[str, Any]) -> list[GrupoMenu]:
    """{% menu_trabajador as grupos %}: áreas y enlaces que el usuario puede abrir (HU-78)."""
    request = context.get("request")
    return armar_menu(request) if request is not None else []


@register.filter
def trabajador(usuario: Any) -> bool:
    """{% if request.user|trabajador %}: personal de la empresa con sesión."""
    return es_trabajador(usuario)


@register.simple_tag(takes_context=True)
def url_absoluta(context: dict[str, Any], ruta: str = "") -> str:
    """Dirección absoluta para Open Graph, canonical y el sitemap."""
    request: HttpRequest | None = context.get("request")
    if request is None or not ruta:
        return ""
    return request.build_absolute_uri(ruta)


@register.simple_tag
def enlace_cotizar(enlace_whatsapp: str, nombre: str) -> str:
    """wa.me con el mensaje prellenado para cotizar un producto ("" si no hay WhatsApp)."""
    if not enlace_whatsapp:
        return ""
    return f"{enlace_whatsapp}?text={quote(f'Hola, quiero cotizar: {nombre}')}"
