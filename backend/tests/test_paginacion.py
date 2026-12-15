"""Parcial común de paginación (sitio/parciales/_paginacion.html)."""

from django.contrib.auth.models import AnonymousUser
from django.core.paginator import Paginator
from django.template.loader import render_to_string
from django.test import RequestFactory

PARCIAL = "sitio/parciales/_paginacion.html"


def _render(url: str, numero: int, total: int = 1200, **extra: object) -> str:
    request = RequestFactory().get(url)
    request.user = AnonymousUser()
    pagina = Paginator(range(total), 1).get_page(numero)
    contexto = {"pagina": pagina, "etiqueta": "Páginas de prueba", **extra}
    return render_to_string(PARCIAL, contexto, request=request)


def test_conserva_los_filtros_y_reemplaza_solo_la_pagina():
    html = _render("/ventas/?canal=portal&conciliar=1&pagina=3", 3)
    assert 'href="?canal=portal&amp;conciliar=1&amp;pagina=2"' in html
    assert 'href="?canal=portal&amp;conciliar=1&amp;pagina=4"' in html
    assert 'aria-label="Páginas de prueba"' in html


def test_el_numero_de_pagina_no_lleva_separador_de_miles():
    html = _render("/ventas/", 1000)
    assert "pagina=999" in html and "pagina=1001" in html
    assert "1.001" not in html.split("Página")[0]


def test_estilo_botones_y_ancla():
    html = _render("/catalogo/precios/", 2, total=3, botones=True, ancla="historial")
    assert 'class="boton boton-secundario" rel="prev"' in html
    assert "pagina=1#historial" in html


def test_una_sola_pagina_no_dibuja_nada():
    assert _render("/ventas/", 1, total=1).strip() == ""
