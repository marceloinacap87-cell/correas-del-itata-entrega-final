"""Datos públicos del sitio, ya listos para las plantillas (HU-60, HU-66, HU-67).

Los enlaces se generan aquí y solo a partir de valores validados: `tel:` y `https://wa.me/` con
dígitos, `mailto:` con un correo válido, Instagram con un usuario válido y Google Maps como un
enlace de búsqueda (nada embebido, para no cargar terceros ni cookies en la página).
"""

import re
from dataclasses import dataclass, field
from functools import cached_property
from urllib.parse import quote, urlencode

from django.core.exceptions import ValidationError
from django.core.validators import validate_email
from django.utils.safestring import SafeString

from .formato import formato_simple
from .models import E164, USUARIO_INSTAGRAM, ConfiguracionSitio, leer_redes
from .preguntas import RespuestaPublica, preguntas_publicas


@dataclass(frozen=True)
class Red:
    """Una red social con su nombre visible y su dirección https."""

    nombre: str
    url: str


def _valido(validador: object, valor: str) -> bool:
    try:
        validador(valor)  # type: ignore[operator]
    except ValidationError:
        return False
    return True


def telefono_legible(numero: str) -> str:
    """ "+56989574974" como "+56 9 8957 4974"; otros países quedan tal cual."""
    if re.fullmatch(r"\+569\d{8}", numero):
        return f"+56 9 {numero[4:8]} {numero[8:]}"
    if re.fullmatch(r"\+56\d{9}", numero):
        return f"+56 {numero[3:5]} {numero[5:8]} {numero[8:]}"
    return numero


def _url_archivo(archivo: object) -> str:
    nombre = getattr(archivo, "name", "")
    return getattr(archivo, "url", "") if nombre else ""


@dataclass
class DatosSitio:
    """Vista de solo lectura de la configuración para las plantillas públicas."""

    configuracion: ConfiguracionSitio
    redes_extra: list[Red] = field(default_factory=list)

    def __post_init__(self) -> None:
        try:
            self.redes_extra = [Red(n, u) for n, u in leer_redes(self.configuracion.otras_redes)]
        except ValidationError:
            self.redes_extra = []

    # --- Contacto (HU-66)

    @property
    def whatsapp(self) -> str:
        return telefono_legible(self.configuracion.whatsapp)

    @property
    def enlace_whatsapp(self) -> str:
        numero = self.configuracion.whatsapp
        return f"https://wa.me/{numero[1:]}" if _valido(E164, numero) else ""

    @property
    def telefono(self) -> str:
        return telefono_legible(self.configuracion.telefono)

    @property
    def enlace_telefono(self) -> str:
        numero = self.configuracion.telefono
        return f"tel:{numero}" if _valido(E164, numero) else ""

    @property
    def correo(self) -> str:
        return self.configuracion.correo_contacto

    @property
    def enlace_correo(self) -> str:
        correo = self.configuracion.correo_contacto
        return f"mailto:{correo}" if correo and _valido(validate_email, correo) else ""

    @property
    def instagram(self) -> str:
        usuario = self.configuracion.instagram
        return f"@{usuario}" if usuario and _valido(USUARIO_INSTAGRAM, usuario) else ""

    @property
    def enlace_instagram(self) -> str:
        usuario = self.configuracion.instagram
        if not usuario or not _valido(USUARIO_INSTAGRAM, usuario):
            return ""
        return f"https://www.instagram.com/{quote(usuario)}/"

    @property
    def redes(self) -> list[Red]:
        """Instagram (si hay) y las otras redes, en ese orden."""
        propias = [Red("Instagram", self.enlace_instagram)] if self.enlace_instagram else []
        return propias + self.redes_extra

    @property
    def direccion(self) -> str:
        """Dirección completa en una línea: calle, comuna y región (lo que exista)."""
        c = self.configuracion
        return ", ".join(p for p in (c.direccion, c.comuna, c.region) if p)

    @property
    def enlace_mapa(self) -> str:
        """Búsqueda en Google Maps de la dirección (solo un enlace; nada se embebe)."""
        if not self.direccion:
            return ""
        consulta = urlencode({"api": "1", "query": f"{self.direccion}, Chile"})
        return f"https://www.google.com/maps/search/?{consulta}"

    @property
    def horario(self) -> list[str]:
        """Horario de atención, una línea por elemento."""
        return [linea.strip() for linea in self.configuracion.horario.splitlines() if linea.strip()]

    # --- Portada, Nosotros y pie

    @property
    def portada_titulo(self) -> str:
        return self.configuracion.portada_titulo

    @property
    def portada_lema(self) -> str:
        return self.configuracion.portada_lema

    @property
    def portada_video_url(self) -> str:
        return _url_archivo(self.configuracion.portada_video)

    @property
    def portada_imagen_url(self) -> str:
        return _url_archivo(self.configuracion.portada_imagen)

    @property
    def portada_imagen_alt(self) -> str:
        return self.configuracion.portada_imagen_alt

    @property
    def nosotros_titulo(self) -> str:
        return self.configuracion.nosotros_titulo

    @cached_property
    def nosotros_html(self) -> SafeString:
        return formato_simple(self.configuracion.nosotros_texto)

    @property
    def historia_html(self) -> SafeString:
        return formato_simple(self.configuracion.historia_texto)

    @cached_property
    def preguntas_frecuentes(self) -> list[RespuestaPublica]:
        return preguntas_publicas()

    @property
    def nosotros_imagen_url(self) -> str:
        return _url_archivo(self.configuracion.nosotros_imagen)

    @property
    def nosotros_imagen_alt(self) -> str:
        return self.configuracion.nosotros_imagen_alt

    @property
    def pie_texto(self) -> str:
        return self.configuracion.pie_texto

    # --- Páginas legales (HU-67)

    @cached_property
    def politica_privacidad_html(self) -> SafeString:
        return formato_simple(self.configuracion.politica_privacidad)

    @cached_property
    def terminos_venta_html(self) -> SafeString:
        return formato_simple(self.configuracion.terminos_venta)

    @property
    def es_prueba(self) -> bool:
        return self.configuracion.es_prueba


def datos_sitio() -> DatosSitio:
    """Datos públicos de la configuración vigente (una consulta)."""
    return DatosSitio(ConfiguracionSitio.vigente())
