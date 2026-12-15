"""Identificadores y cantidades en atributos HTML sin separador de miles.

Con USE_THOUSAND_SEPARATOR = True, {{ objeto.pk }} se imprime "1.135" desde el identificador
1.000: un enlace ?producto=1.135 o un value="1.200" en un campo numérico deja de funcionar.
Dentro de etiquetas HTML esos valores deben pasar por |unlocalize (o stringformat).
"""

import re
from pathlib import Path

from django.conf import settings
from django.template import Context, Template

PLANTILLAS = Path(settings.BASE_DIR) / "templates"
ETIQUETA = re.compile(r"<[a-zA-Z][^<>]*>", re.S)
IDENTIFICADOR = re.compile(r"\{\{\s*[\w\.]+\.(?:pk|id)\s*\}\}")
NUMERICO = re.compile(r"<input[^<>]*type=\"number\"[^<>]*>", re.S)
ATRIBUTO_NUMERICO = re.compile(r"\b(?:value|min|max|step)=\"\{\{\s*[\w\.]+\s*\}\}\"")


def _hallazgos() -> list[str]:
    hallazgos = []
    for archivo in sorted(PLANTILLAS.rglob("*.html")):
        texto = archivo.read_text(encoding="utf-8")
        nombre = archivo.relative_to(PLANTILLAS).as_posix()
        for etiqueta in ETIQUETA.findall(texto):
            hallazgos += [f"{nombre}: {m}" for m in IDENTIFICADOR.findall(etiqueta)]
        for etiqueta in NUMERICO.findall(texto):
            hallazgos += [f"{nombre}: {m}" for m in ATRIBUTO_NUMERICO.findall(etiqueta)]
    return hallazgos


def test_atributos_sin_separador_de_miles():
    assert _hallazgos() == []


def test_unlocalize_evita_el_punto_de_miles():
    plantilla = Template('{% load l10n %}<a href="?producto={{ pk|unlocalize }}">{{ pk }}</a>')
    html = plantilla.render(Context({"pk": 1135}))
    assert 'href="?producto=1135"' in html
