"""HU-82: evaluar, guardar y aprobar desde navegador, sin servicios reales."""

from datetime import date
from pathlib import Path

import pytest
from django.urls import reverse
from playwright.sync_api import expect, sync_playwright

from apps.catalogo.models import LineaLista, ListaMateriales, Material
from apps.compras.models import OrdenCompra, Proveedor, ProveedorMaterial
from apps.cuentas.models import Rol
from apps.ventas.models import LineaPedido, Pedido


@pytest.mark.e2e
@pytest.mark.django_db(transaction=True)
@pytest.mark.parametrize(
    "rol,ancho,alto",
    [(Rol.DUENO, 390, 844), (Rol.DUENO, 800, 1280), (Rol.JEFE_BODEGA, 1280, 900)],
)
def test_evaluar_y_proponer_en_navegador(
    live_server,
    client,
    settings,
    crear_usuario,
    con_totp,
    empresa,
    variante,
    pytestconfig,
    rol,
    ancho,
    alto,
):
    usuario = con_totp(crear_usuario(rol=rol))
    material = Material.objects.create(
        codigo="CU82",
        nombre="Cuero prueba",
        tipo="cuero",
        unidad="piel",
        stock_fisico=3,
        stock_reservado=2,
    )
    lista = ListaMateriales.objects.create(
        variante=variante, version=1, vigente_desde=date(2026, 1, 1)
    )
    LineaLista.objects.create(lista=lista, material=material, cantidad="0.4")
    proveedor = Proveedor.objects.create(nombre="Proveedor prueba", condicion_pago="Contado")
    ProveedorMaterial.objects.create(
        proveedor=proveedor,
        material=material,
        lote_minimo=1,
        precio_neto=1000,
        plazo_dias=3,
        plazo_peak_dias=5,
    )
    pedido = Pedido.objects.create(numero=982, cliente=empresa)
    LineaPedido.objects.create(pedido=pedido, variante=variante, cantidad=10, precio_neto=1000)
    client.force_login(usuario)
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(channel=pytestconfig.getoption("--browser-channel"))
        page = browser.new_page(viewport={"width": ancho, "height": alto})
        errores = []
        page.on("pageerror", lambda error: errores.append(str(error)))
        page.context.add_cookies(
            [
                {
                    "name": settings.SESSION_COOKIE_NAME,
                    "value": client.cookies[settings.SESSION_COOKIE_NAME].value,
                    "url": live_server.url,
                }
            ]
        )
        page.goto(live_server.url + reverse("disponibilidad_materiales"))
        expect(page.get_by_role("heading", name="Disponibilidad y abastecimiento")).to_be_visible()
        page.get_by_role("button", name="Guardar evaluación y revisar propuestas").click()
        expect(page.get_by_role("heading", name="Evaluación guardada", exact=False)).to_be_visible()
        assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth")
        carpeta = Path(__file__).resolve().parents[2] / "evidencia/hu82"
        carpeta.mkdir(parents=True, exist_ok=True)
        page.screenshot(path=str(carpeta / f"disponibilidad-{rol}-{ancho}.png"), full_page=True)
        if rol == Rol.DUENO:
            page.get_by_label("Motivo de la compra a Proveedor prueba").fill(
                "Cubrir el faltante de pedidos"
            )
            page.get_by_role("button", name="Aprobar alternativa de CU82").click()
            expect(
                page.get_by_role("heading", name="Órdenes de compra", exact=True)
            ).to_be_visible()
        else:
            expect(
                page.get_by_role("button", name="Aprobar alternativa", exact=False)
            ).to_have_count(0)
        assert not errores
        browser.close()
    assert OrdenCompra.objects.count() == (1 if rol == Rol.DUENO else 0)
    material.refresh_from_db()
    assert material.stock_fisico == 3
