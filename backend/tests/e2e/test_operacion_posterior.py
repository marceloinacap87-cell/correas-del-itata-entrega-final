"""Verifica el conteo, su autorización y la consulta de indicadores desde el menú."""

import pytest
from django.urls import reverse
from django_vite.core.asset_loader import DjangoViteAssetLoader
from playwright.sync_api import expect, sync_playwright

from apps.catalogo.models import Material, TipoMaterial, Unidad
from apps.cuentas.models import Rol


@pytest.mark.e2e
@pytest.mark.django_db(transaction=True)
def test_conteo_aprobado_aparece_en_bitacora_y_tablero(
    live_server, client, settings, crear_usuario, con_totp, monkeypatch, pytestconfig
):
    settings.DJANGO_VITE = {"default": {**settings.DJANGO_VITE["default"], "dev_mode": False}}
    monkeypatch.setattr(DjangoViteAssetLoader, "_instance", None)
    dueno = con_totp(crear_usuario(rol=Rol.DUENO))
    cuero = Material.objects.create(
        codigo="CU-E2E",
        nombre="Cuero",
        tipo=TipoMaterial.CUERO,
        unidad=Unidad.PIEL,
        stock_fisico=8,
    )
    client.force_login(dueno)
    nombre_cookie = settings.SESSION_COOKIE_NAME
    cookie = client.cookies[nombre_cookie].value
    with sync_playwright() as playwright:
        navegador = playwright.chromium.launch(channel=pytestconfig.getoption("--browser-channel"))
        pagina = navegador.new_page(viewport={"width": 900, "height": 1000})
        pagina.context.add_cookies(
            [{"name": nombre_cookie, "value": cookie, "url": live_server.url}]
        )
        pagina.goto(f"{live_server.url}{reverse('inventario')}")
        pagina.get_by_role("link", name="Conteos físicos").click()
        pagina.get_by_label("Material").select_option(str(cuero.pk))
        pagina.get_by_label("Cantidad contada").fill("6")
        pagina.get_by_label("Motivo").fill("Conteo de cierre")
        pagina.get_by_role("button", name="Registrar conteo").click()
        expect(pagina.get_by_role("cell", name="Pendiente")).to_be_visible()
        pagina.get_by_role("link", name="Volver a inventario").click()
        pagina.get_by_role("button", name="Aprobar ajuste de CU-E2E").click()
        expect(pagina.get_by_text("El ajuste quedó aprobado.")).to_be_visible()
        # Desde I12 el menú del dueño es plano (D-60): la Bitácora está en él y el tablero
        # de indicadores se abre por su dirección.
        menu = pagina.get_by_role("button", name="Menú", exact=True)
        if menu.is_visible():
            menu.click()
        pagina.get_by_role("link", name="Bitácora", exact=True).click()
        expect(pagina.get_by_role("cell", name="aprobar_ajuste")).to_be_visible()
        pagina.goto(f"{live_server.url}{reverse('tablero')}")
        expect(pagina.get_by_role("rowheader", name="Exactitud de inventario (%)")).to_be_visible()
        navegador.close()
    cuero.refresh_from_db()
    assert cuero.stock_fisico == 6
