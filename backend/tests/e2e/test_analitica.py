from datetime import date
from pathlib import Path
from uuid import uuid4

import pytest
from django.urls import reverse
from playwright.sync_api import expect, sync_playwright

from apps.catalogo.models import Material
from apps.compras.models import LineaCompra, OrdenCompra, Proveedor, RecepcionCompra
from apps.indicadores.historicos import instante
from apps.inventario.models import Reserva
from apps.produccion.models import Lote, OrdenTrabajo
from apps.ventas.models import Despacho, LineaDespacho, LineaPedido, Pedido


@pytest.mark.e2e
@pytest.mark.django_db(transaction=True)
@pytest.mark.parametrize("ancho,alto", [(390, 844), (800, 1280), (1280, 900)])
def test_tablero_graficos_filtros_y_revision(
    live_server,
    client,
    settings,
    crear_usuario,
    con_totp,
    empresa,
    variante,
    pytestconfig,
    ancho,
    alto,
):
    usuario = con_totp(crear_usuario())
    pedido = Pedido.objects.create(numero=984, cliente=empresa, canal="portal", estado="entregado")
    Pedido.objects.filter(pk=pedido.pk).update(creado_en=instante(date(2026, 9, 1)))
    linea = LineaPedido.objects.create(
        pedido=pedido, variante=variante, cantidad=10, precio_neto=1000, cantidad_entregada=10
    )
    orden = OrdenTrabajo.objects.create(
        numero=984, pedido=pedido, clave_operacion=uuid4(), creada_por=usuario, estado="terminado"
    )
    OrdenTrabajo.objects.filter(pk=orden.pk).update(creada_en=instante(date(2026, 9, 1)))
    lote = Lote.objects.create(
        orden=orden, linea_pedido=linea, posicion=1, cantidad=10, estado="terminado"
    )
    despacho = Despacho.objects.create(
        pedido=pedido,
        fecha=date(2026, 9, 2),
        medio="retiro",
        bultos=1,
        estado="entregado",
        clave_operacion=uuid4(),
        creado_por=usuario,
        resuelto_en=instante(date(2026, 9, 2)),
    )
    LineaDespacho.objects.create(despacho=despacho, lote=lote, cantidad=10)
    material = Material.objects.create(
        codigo="CU84",
        nombre="Cuero prueba",
        tipo="cuero",
        unidad="piel",
        stock_fisico=3,
        stock_reservado=1,
    )
    Reserva.objects.create(pedido=pedido, material=material, cantidad=1)
    proveedor = Proveedor.objects.create(nombre="Proveedor gráfico", condicion_pago="Contado")
    compra = OrdenCompra.objects.create(
        proveedor=proveedor,
        aprobado_por=usuario,
        clave_operacion=uuid4(),
        fecha_estimada=date(2026, 9, 5),
    )
    OrdenCompra.objects.filter(pk=compra.pk).update(creada_en=instante(date(2026, 9, 1)))
    lc = LineaCompra.objects.create(orden=compra, material=material, cantidad=2, precio_neto=1000)
    recepcion = RecepcionCompra.objects.create(
        linea=lc, usuario=usuario, aceptada=2, rechazada=0, clave_operacion=uuid4()
    )
    RecepcionCompra.objects.filter(pk=recepcion.pk).update(creada_en=instante(date(2026, 9, 6)))
    client.force_login(usuario)
    with sync_playwright() as p:
        browser = p.chromium.launch(channel=pytestconfig.getoption("--browser-channel"))
        page = browser.new_page(viewport={"width": ancho, "height": alto})
        errores = []
        page.on("pageerror", lambda e: errores.append(str(e)))
        page.context.add_cookies(
            [
                {
                    "name": settings.SESSION_COOKIE_NAME,
                    "value": client.cookies[settings.SESSION_COOKIE_NAME].value,
                    "url": live_server.url,
                }
            ]
        )
        page.goto(live_server.url + reverse("analisis") + "?desde=2026-08&hasta=2026-10")
        expect(
            page.get_by_role("heading", name="Análisis y planificación", exact=True)
        ).to_be_visible()
        # D-74: el dashboard de arriba suma barras por año, dona de OTIF y área real/estimado.
        expect(page.locator("[data-tablero] canvas")).to_have_count(3)
        expect(page.locator("canvas")).to_have_count(9)
        for nombre in ("anual", "otif", "tendencia"):
            assert page.locator(f'[data-tablero="{nombre}"] canvas').evaluate(
                "c => c.width > 100 && c.height > 100"
            ), nombre
        expect(page.get_by_role("heading", name="Ventas netas del mes")).to_be_visible()
        # D-75: el análisis detallado parte cerrado; al abrir una sección su gráfico se dibuja.
        ventas = page.locator("#seccion-ventas")
        expect(ventas).not_to_have_attribute("open", "")
        expect(page.locator('[data-grafico="ventas"]')).to_be_hidden()
        ventas.locator("> summary").click()
        expect(page.locator('[data-grafico="ventas"] canvas')).to_be_visible()
        page.wait_for_timeout(300)
        assert page.locator('[data-grafico="ventas"] canvas').evaluate(
            "c => c.clientWidth > 100 && c.clientHeight > 100"
        )
        page.get_by_role("button", name="Abrir todo").click()
        expect(page.locator("details.analisis-seccion[open]")).to_have_count(9)
        page.get_by_role("button", name="Cerrar todo").click()
        expect(page.locator("details.analisis-seccion[open]")).to_have_count(0)
        page.get_by_role("button", name="Abrir todo").click()
        assert page.locator("canvas").first.evaluate("c => c.width > 100 && c.height > 100")
        assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth")
        carpeta = Path(__file__).resolve().parents[2] / "evidencia/hu84"
        carpeta.mkdir(parents=True, exist_ok=True)
        page.screenshot(path=str(carpeta / f"tablero-{ancho}.png"), full_page=True)
        page.wait_for_timeout(900)
        page.locator("section.tablero").screenshot(path=str(carpeta / f"dashboard-{ancho}.png"))
        page.get_by_label("Color:", exact=True).select_option("cafe")
        page.get_by_role("button", name="Aplicar filtros").click()
        expect(page.locator('[data-grafico="ventas"]')).to_contain_text("Sin registros suficientes")
        page.get_by_role("link", name="Calidad de históricos", exact=True).first.click()
        expect(
            page.get_by_role("heading", name="Calidad de históricos", exact=True)
        ).to_be_visible()
        formulario = page.locator('form[action$="revisar/"]')
        formulario.locator('[name="periodo"]').fill("2026-09")
        formulario.get_by_label("Fuente o evidencia revisada").fill("Libro revisado de pruebas")
        formulario.get_by_label("Motivo:", exact=True).fill("Revisión de prueba")
        formulario.get_by_role("button", name="Registrar revisión", exact=True).click()
        expect(page.get_by_text("Revisión registrada.", exact=False)).to_be_visible()
        assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth")
        assert not errores
        browser.close()
