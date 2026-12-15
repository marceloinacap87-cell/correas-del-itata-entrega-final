"""Formato simple y seguro para los textos largos del sitio (Nosotros y páginas legales).

No es Markdown completo ni acepta HTML: todo el texto se escapa primero y solo después se
convierten unas pocas marcas conocidas. Así ningún contenido guardado puede inyectar etiquetas,
atributos ni enlaces `javascript:`.

- Un párrafo por bloque, separado por una línea en blanco; un salto de línea simple es un <br>.
- `## Título` y `### Subtítulo` al inicio de un bloque.
- Un bloque cuyas líneas empiezan con `- ` es una lista.
- `**negrita**` y `*cursiva*` dentro de una línea.
"""

import re

from django.utils.html import escape
from django.utils.safestring import SafeString, mark_safe

_NEGRITA = re.compile(r"\*\*(?=\S)(.+?)(?<=\S)\*\*")
_CURSIVA = re.compile(r"(?<![*\w])\*(?=\S)(.+?)(?<=\S)\*(?![*\w])")


def _en_linea(texto: str) -> str:
    texto = _NEGRITA.sub(r"<strong>\1</strong>", texto)
    return _CURSIVA.sub(r"<em>\1</em>", texto)


def formato_simple(texto: str | None) -> SafeString:
    """Convierte el texto con formato simple en HTML seguro (todo lo demás queda escapado)."""
    bloques = re.split(r"\n\s*\n", (texto or "").replace("\r\n", "\n").strip())
    partes: list[str] = []
    for bloque in bloques:
        lineas = [linea.strip() for linea in bloque.strip().split("\n") if linea.strip()]
        if not lineas:
            continue
        seguras = [escape(linea) for linea in lineas]
        primera = seguras[0]
        if len(seguras) == 1 and primera.startswith("### "):
            partes.append(f"<h3>{_en_linea(primera[4:])}</h3>")
        elif len(seguras) == 1 and primera.startswith("## "):
            partes.append(f"<h2>{_en_linea(primera[3:])}</h2>")
        elif all(linea.startswith("- ") for linea in seguras):
            items = "".join(f"<li>{_en_linea(linea[2:])}</li>" for linea in seguras)
            partes.append(f"<ul>{items}</ul>")
        else:
            partes.append("<p>" + "<br>".join(_en_linea(linea) for linea in seguras) + "</p>")
    # Seguro: cada fragmento de texto pasó por escape() antes de agregar etiquetas fijas.
    return mark_safe("\n".join(partes))  # noqa: S308  # nosec B308 B703
