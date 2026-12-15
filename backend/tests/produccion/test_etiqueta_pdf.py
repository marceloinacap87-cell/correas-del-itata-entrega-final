"""Etiqueta PDF real de un lote con WeasyPrint (HU-32): 80 × 50 mm y QR con el UUID del lote.

WeasyPrint necesita Pango y otras bibliotecas gráficas del sistema. En el Python local de
Windows no están y esta prueba se salta; en el contenedor `web` se ejecuta con:
`docker compose -f infra/docker-compose.yml exec -T web pytest -q <este archivo>`.
"""

import re
import urllib.request
import zlib
from unittest import mock
from uuid import uuid4

import pytest
from django.urls import reverse
from segno import make_qr

from apps.cuentas.models import Rol
from apps.produccion.services import generar_orden
from apps.ventas.models import Canal, EstadoPedido, LineaPedido, Pedido


def _weasyprint_disponible() -> bool:
    try:
        import weasyprint  # type: ignore[import-untyped]  # noqa: F401
    except OSError:
        return False
    return True


pytestmark = [
    pytest.mark.django_db,
    pytest.mark.skipif(
        not _weasyprint_disponible(),
        reason="WeasyPrint no puede cargar sus bibliotecas gráficas (Pango) en este equipo.",
    ),
]

PUNTOS_POR_MM = 72 / 25.4
BORDE_QR = 4  # zona blanca de `qr_lote`, en módulos


def _flujos(pdf: bytes) -> list[bytes]:
    """Contenido descomprimido de cada flujo FlateDecode del PDF."""
    flujos = []
    for inicio in re.finditer(rb">>\s*stream\r?\n", pdf):
        fin = pdf.index(b"endstream", inicio.end())
        try:
            flujos.append(zlib.decompress(pdf[inicio.end() : fin]))
        except zlib.error:
            continue
    return flujos


def _modulos_dibujados(contenido: str) -> set[tuple[int, int]]:
    """Reconstruye los módulos oscuros del QR desde los trazos horizontales de la página.

    WeasyPrint conserva la ruta vectorial de segno: cada tramo oscuro de una fila es un
    `x y+0,5 m` seguido de `x2 y+0,5 l`, en unidades de módulo.
    """
    modulos = set()
    trazos = re.findall(r"^(\d+) (\d+)\.5 m\n(\d+) \2\.5 l$", contenido, re.M)
    for desde, fila, hasta in trazos:
        modulos.update((int(fila), columna) for columna in range(int(desde), int(hasta)))
    return modulos


def _modulos_esperados(codigo: str) -> set[tuple[int, int]]:
    matriz = make_qr(codigo, error="m").matrix
    return {
        (fila + BORDE_QR, columna + BORDE_QR)
        for fila, valores in enumerate(matriz)
        for columna, oscuro in enumerate(valores)
        if oscuro
    }


@pytest.fixture
def orden(crear_usuario, con_totp, empresa, variante):
    dueno = con_totp(crear_usuario(rol=Rol.DUENO))
    pedido = Pedido.objects.create(
        numero=321,
        cliente=empresa,
        canal=Canal.PRESENCIAL,
        creado_por=dueno,
        estado=EstadoPedido.CONFIRMADO,
    )
    LineaPedido.objects.create(pedido=pedido, variante=variante, cantidad=80, precio_neto=10000)
    return dueno, generar_orden(usuario=dueno, numero_pedido=321, maximo=50, clave=uuid4())


def test_etiqueta_genera_pdf_real_de_80_por_50_mm_con_el_qr_del_lote(client, orden):
    dueno, orden_trabajo = orden
    lote, otro = orden_trabajo.lotes.order_by("posicion")
    client.force_login(dueno)

    respuesta = client.post(reverse("produccion:etiqueta", args=[orden_trabajo.numero, 1]))

    assert respuesta.status_code == 200
    assert respuesta["Content-Type"] == "application/pdf"
    pdf = respuesta.content
    assert pdf.startswith(b"%PDF-1.")
    assert pdf.rstrip().endswith(b"%%EOF")
    flujos = _flujos(pdf)
    texto = b"\n".join(flujos).decode("latin-1")

    paginas = re.findall(r"/Type /Page\b(?!s).*?/MediaBox \[([^\]]+)\]", texto)
    assert len(paginas) == 1
    x0, y0, ancho, alto = (float(valor) for valor in paginas[0].split())
    assert (x0, y0) == (0, 0)
    assert ancho / PUNTOS_POR_MM == pytest.approx(80, abs=0.01)
    assert alto / PUNTOS_POR_MM == pytest.approx(50, abs=0.01)

    dibujados = set().union(*(_modulos_dibujados(f.decode("latin-1")) for f in flujos))
    assert dibujados == _modulos_esperados(str(lote.codigo_qr))
    assert dibujados != _modulos_esperados(str(otro.codigo_qr))


@pytest.mark.parametrize(
    "url", ["file:///etc/hostname", "http://127.0.0.1:9/x.png", "https://example.com/x.png"]
)
def test_fetcher_de_la_etiqueta_rechaza_todo_salvo_data(url):
    from weasyprint import urls

    from apps.produccion.etiquetas import crear_url_fetcher

    fetcher = crear_url_fetcher(urls)
    with pytest.raises(ValueError, match="disallowed protocol"):
        fetcher(url)
    respuesta = fetcher("data:text/plain;base64,aG9sYQ==")
    assert respuesta.read() == b"hola"


def test_pdf_ignora_recursos_externos_y_conserva_el_qr(tmp_path):
    from apps.produccion.etiquetas import generar_pdf, qr_lote

    secreto = tmp_path / "secreto.png"
    secreto.write_bytes(b"no se debe leer")
    html = (
        f'<img src="{secreto.as_uri()}"><img src="http://127.0.0.1:9/x.png">'
        f'<img src="{qr_lote("LOTE-1")}">'
    )
    original = urllib.request.OpenerDirector.open
    with mock.patch.object(
        urllib.request.OpenerDirector, "open", autospec=True, side_effect=original
    ) as abrir:
        pdf = generar_pdf(html)
    assert pdf is not None and pdf.startswith(b"%PDF-1.")
    pedidas = [
        llamada.args[1].full_url if hasattr(llamada.args[1], "full_url") else llamada.args[1]
        for llamada in abrir.call_args_list
    ]
    assert pedidas and all(url.startswith("data:") for url in pedidas)
