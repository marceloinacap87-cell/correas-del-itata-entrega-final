"""Paneles y menú de I6 en navegador: móvil y tablet."""

from pathlib import Path

import pytest
from django.urls import reverse
from django_vite.core.asset_loader import DjangoViteAssetLoader
from playwright.sync_api import expect, sync_playwright

from apps.cuentas.models import Rol


@pytest.mark.e2e
@pytest.mark.django_db(transaction=True)
@pytest.mark.parametrize(
    "rol,ancho,alto",
    [
        (Rol.DUENO, 390, 844),
        (Rol.DUENO, 800, 1280),
        (Rol.DUENO, 1280, 900),
        (Rol.ADMINISTRACION, 800, 1280),
        (Rol.OPERARIO, 800, 1280),
    ],
)
def test_inicio_por_rol_en_navegador(
    live_server,
    client,
    settings,
    crear_usuario,
    con_totp,
    monkeypatch,
    pytestconfig,
    rol,
    ancho,
    alto,
):
    settings.DJANGO_VITE = {"default": {**settings.DJANGO_VITE["default"], "dev_mode": False}}
    monkeypatch.setattr(DjangoViteAssetLoader, "_instance", None)
    usuario = crear_usuario(rol=rol)
    if rol in (Rol.DUENO, Rol.ADMINISTRACION):
        con_totp(usuario)
    client.force_login(usuario)
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(channel=pytestconfig.getoption("--browser-channel"))
        page = browser.new_page(viewport={"width": ancho, "height": alto})
        page.context.add_cookies(
            [
                {
                    "name": settings.SESSION_COOKIE_NAME,
                    "value": client.cookies[settings.SESSION_COOKIE_NAME].value,
                    "url": live_server.url,
                }
            ]
        )
        page.goto(live_server.url + reverse("inicio"))
        if rol == Rol.OPERARIO:
            expect(page.get_by_role("button", name="Abrir cámara")).to_be_visible()
            expect(page.get_by_role("heading", name="Lotes pendientes del taller")).to_be_visible()
            expect(page.get_by_role("link", name="Pedidos", exact=True)).to_have_count(0)
        else:
            if rol == Rol.DUENO:
                expect(
                    page.get_by_role("heading", name="Panel del dueño", exact=True)
                ).to_be_visible()
                expect(page.get_by_role("heading", name="Por decidir", exact=True)).to_be_visible()
                expect(page.get_by_role("heading", name="OTIF del mes")).to_be_visible()
            else:
                expect(
                    page.get_by_role("heading", name="Administración", exact=True)
                ).to_be_visible()
                expect(page.get_by_role("heading", name="Por decidir", exact=True)).to_have_count(0)
            menu = page.get_by_role("button", name="Menú", exact=True)
            if menu.is_visible():
                menu.click()
            if rol == Rol.DUENO:
                expect(page.get_by_role("link", name="Decisiones", exact=True)).to_be_visible()
                expect(page.get_by_role("link", name="BI", exact=True)).to_be_visible()
                expect(page.get_by_role("link", name="Gráficos", exact=True)).to_be_visible()
                # «Decisiones» abre su propia página, distinta del panel (CA-91.2).
                page.get_by_role("link", name="Decisiones", exact=True).click()
                page.wait_for_url("**" + reverse("decisiones"))
                expect(
                    page.get_by_role("heading", name="Decisiones pendientes", exact=True)
                ).to_be_visible()
                expect(page.get_by_role("heading", name="Por decidir", exact=True)).to_have_count(0)
                assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth")
                salida = Path(settings.BASE_DIR) / "evidencia" / "i6"
                salida.mkdir(parents=True, exist_ok=True)
                page.screenshot(path=str(salida / f"decisiones-{rol}-{ancho}.png"), full_page=True)
                page.goto(live_server.url + reverse("inicio"))
            else:
                page.locator("summary").filter(has_text="Configuración").click()
                expect(page.get_by_role("link", name="Usuarios", exact=True)).to_be_visible()
        assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth")
        salida = Path(settings.BASE_DIR) / "evidencia" / "i6"
        salida.mkdir(parents=True, exist_ok=True)
        page.screenshot(path=str(salida / f"panel-{rol}-{ancho}.png"), full_page=True)
        browser.close()


@pytest.mark.e2e
@pytest.mark.django_db(transaction=True)
@pytest.mark.parametrize("ancho,alto", [(390, 844), (1280, 900)])
def test_paginas_publicas_compiladas(live_server, settings, monkeypatch, pytestconfig, ancho, alto):
    settings.DJANGO_VITE = {"default": {**settings.DJANGO_VITE["default"], "dev_mode": False}}
    monkeypatch.setattr(DjangoViteAssetLoader, "_instance", None)
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(channel=pytestconfig.getoption("--browser-channel"))
        page = browser.new_page(viewport={"width": ancho, "height": alto})
        errores = []
        page.on("pageerror", lambda error: errores.append(str(error)))
        for ruta in ["/", "/catalogo/", "/nosotros/", "/contacto/", "/privacidad/", "/terminos/"]:
            respuesta = page.goto(live_server.url + ruta)
            assert respuesta.status == 200
            expect(page.locator("h1")).to_be_visible()
            assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth")
        page.goto(live_server.url)
        menu = page.get_by_role("button", name="Menú", exact=True)
        if menu.is_visible():
            menu.click()
            expect(menu).to_have_attribute("aria-expanded", "true")
        page.get_by_role("navigation", name="Principal").get_by_role(
            "link", name="Catálogo", exact=True
        ).click()
        expect(page).to_have_url(live_server.url + "/catalogo/")
        assert errores == []
        salida = Path(settings.BASE_DIR) / "evidencia" / "i6"
        salida.mkdir(parents=True, exist_ok=True)
        page.screenshot(path=str(salida / f"catalogo-publico-{ancho}.png"), full_page=True)
        browser.close()
