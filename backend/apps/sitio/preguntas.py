"""Búsqueda y representación pública de las preguntas administradas en el sitio."""

from dataclasses import dataclass

from django.db.models import F
from django.urls import reverse
from django.utils import timezone

from motores.coincidencia import Pregunta, buscar

from .models import ConfiguracionSitio, ConsultaSinRespuesta, DestinoPregunta, PreguntaFrecuente

RUTAS_DESTINO = {
    DestinoPregunta.TIENDA: "tienda:inicio",
    DestinoPregunta.CATALOGO: "sitio:catalogo",
    DestinoPregunta.PEDIDOS: "portal:mis_pedidos",
    DestinoPregunta.MAYORISTA: "solicitud_mayorista",
    DestinoPregunta.PORTAL: "portal:solicitar",
    DestinoPregunta.CONTACTO: "sitio:contacto",
}


@dataclass(frozen=True)
class RespuestaPublica:
    pregunta: str
    respuesta: str
    url: str
    enlace: str


def _publicar(pregunta: PreguntaFrecuente) -> RespuestaPublica:
    destino = DestinoPregunta(pregunta.destino)
    return RespuestaPublica(
        pregunta.pregunta, pregunta.respuesta, reverse(RUTAS_DESTINO[destino]), destino.label
    )


def preguntas_publicas() -> list[RespuestaPublica]:
    return [_publicar(pregunta) for pregunta in PreguntaFrecuente.objects.filter(activa=True)]


def responder(texto: str) -> list[RespuestaPublica]:
    activas = {pregunta.pk: pregunta for pregunta in PreguntaFrecuente.objects.filter(activa=True)}
    consultables = [
        Pregunta(pregunta.pk, pregunta.pregunta, pregunta.palabras_clave, pregunta.orden)
        for pregunta in activas.values()
    ]
    coincidencias = buscar(texto, consultables, ConfiguracionSitio.vigente().preguntas_umbral)
    if not coincidencias:
        contador, _ = ConsultaSinRespuesta.objects.get_or_create(fecha=timezone.localdate())
        ConsultaSinRespuesta.objects.filter(pk=contador.pk).update(cantidad=F("cantidad") + 1)
    return [_publicar(activas[pk]) for pk in coincidencias]
