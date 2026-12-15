"""Código QR y representación imprimible de un lote."""

from pathlib import Path
from typing import Any

from segno import make_qr

ESTILOS = Path(__file__).resolve().parents[2] / "static" / "produccion" / "etiqueta.css"

# La etiqueta solo incrusta el QR como data: URI. Cualquier otro recurso (http, https, file,
# ftp) se rechaza, para que un texto que llegue a la plantilla no haga que WeasyPrint lea
# archivos del servidor o pida URLs internas (SSRF).
PROTOCOLOS_PERMITIDOS = ("data",)


def qr_lote(codigo: str) -> str:
    """Representación vectorial con zona blanca de cuatro módulos."""
    return make_qr(codigo, error="m").svg_data_uri(border=4, light="white", dark="black")


def crear_url_fetcher(urls: Any) -> Any:
    """Fetcher de WeasyPrint que solo acepta `data:` y no sigue redirecciones."""
    return urls.URLFetcher(allowed_protocols=PROTOCOLOS_PERMITIDOS, allow_redirects=False)


def generar_pdf(html: str, *, estilos: Path | None = ESTILOS) -> bytes | None:
    # En Windows sin Pango todavía se puede imprimir la misma vista desde el navegador.
    try:
        from weasyprint import CSS, HTML, urls  # type: ignore[import-untyped]
    except OSError:
        return None
    fetcher = crear_url_fetcher(urls)
    hojas = [CSS(filename=str(estilos), url_fetcher=fetcher)] if estilos is not None else []
    pdf: bytes = HTML(string=html, url_fetcher=fetcher).write_pdf(stylesheets=hojas)
    return pdf
