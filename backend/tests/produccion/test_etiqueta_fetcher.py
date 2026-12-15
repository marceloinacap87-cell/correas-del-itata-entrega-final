"""WeasyPrint solo puede leer recursos `data:` al generar la etiqueta (sin archivos ni red).

Esta prueba reemplaza WeasyPrint por dobles, para correr también en Windows sin Pango. La
prueba con WeasyPrint real está en test_etiqueta_pdf.py (contenedor `web`).
"""

import sys
import types
from unittest import mock

from apps.produccion import etiquetas


def test_generar_pdf_pasa_un_fetcher_solo_data_a_html_y_css(monkeypatch):
    falso = types.ModuleType("weasyprint")
    falso.HTML = mock.Mock()
    falso.HTML.return_value.write_pdf.return_value = b"%PDF-1.7"
    falso.CSS = mock.Mock()
    falso.urls = types.SimpleNamespace(URLFetcher=mock.Mock())
    monkeypatch.setitem(sys.modules, "weasyprint", falso)

    assert etiquetas.generar_pdf("<p>lote</p>") == b"%PDF-1.7"

    falso.urls.URLFetcher.assert_called_once_with(
        allowed_protocols=("data",), allow_redirects=False
    )
    fetcher = falso.urls.URLFetcher.return_value
    assert falso.HTML.call_args.kwargs["url_fetcher"] is fetcher
    assert falso.CSS.call_args.kwargs["url_fetcher"] is fetcher
    assert falso.HTML.return_value.write_pdf.call_args.kwargs["stylesheets"] == [
        falso.CSS.return_value
    ]
