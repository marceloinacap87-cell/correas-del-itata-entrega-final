"""Búsqueda local de preguntas frecuentes por solapamiento ponderado."""

import re
import unicodedata
from collections.abc import Iterable
from dataclasses import dataclass

VACIAS = frozenset(
    (
        "a",
        "al",
        "como",
        "con",
        "cual",
        "de",
        "del",
        "donde",
        "el",
        "en",
        "es",
        "la",
        "las",
        "lo",
        "los",
        "me",
        "mi",
        "mis",
        "o",
        "para",
        "por",
        "que",
        "se",
        "si",
        "su",
        "tu",
        "un",
        "una",
        "y",
    )
)
SINONIMOS = {
    "comprar": "compra",
    "compro": "compra",
    "compras": "compra",
    "despacho": "envio",
    "despachos": "envio",
    "envios": "envio",
    "entrega": "envio",
    "entregas": "envio",
    "pedidos": "pedido",
    "encargo": "pedido",
    "encargos": "pedido",
    "mayoreo": "mayorista",
    "mayoristas": "mayorista",
    "b2b": "mayorista",
    "empresas": "empresa",
    "tardan": "demora",
    "demoran": "demora",
    "plazos": "demora",
    "plazo": "demora",
    "ubicacion": "direccion",
    "horarios": "horario",
    "personalizar": "medida",
    "medidas": "medida",
}


@dataclass(frozen=True)
class Pregunta:
    id: int
    pregunta: str
    palabras_clave: str
    orden: int


def palabras(texto: str) -> set[str]:
    descompuesto = unicodedata.normalize("NFKD", texto.casefold())
    normal = "".join(letra for letra in descompuesto if not unicodedata.combining(letra))
    return {
        SINONIMOS.get(palabra, palabra)
        for palabra in re.findall(r"[a-z0-9]+", normal)
        if palabra not in VACIAS
    }


def buscar(consulta: str, preguntas: Iterable[Pregunta], umbral: int) -> list[int]:
    terminos = palabras(consulta)
    if not terminos:
        return []
    coincidencias = []
    for pregunta in preguntas:
        puntaje = len(terminos & palabras(pregunta.pregunta))
        puntaje += 2 * len(terminos & palabras(pregunta.palabras_clave))
        if puntaje >= umbral:
            coincidencias.append((-puntaje, pregunta.orden, pregunta.id))
    return [id_pregunta for _, _, id_pregunta in sorted(coincidencias)[:3]]
