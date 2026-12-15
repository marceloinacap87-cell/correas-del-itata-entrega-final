"""HU-89 y HU-103: cambio de perfil activo y revisión visual de los 9 perfiles (I12)."""

from pathlib import Path

import pytest
from django.test import Client
from django.urls import reverse
from playwright.sync_api import expect, sync_playwright

from apps.cuentas.models import ROLES_CON_SEGUNDO_FACTOR, ROLES_TRABAJADORES, Bitacora, Rol
from apps.cuentas.roles import asignar_rol

pytestmark = [pytest.mark.e2e, pytest.mark.django_db(transaction=True)]


@pytest.mark.parametrize("ancho", [390, 800, 1280])
def test_elegir_y_cambiar_el_rol_activo(live_server, settings, crear_usuario, pytestconfig, ancho):
    settings.ES_DEMO_LOCAL = True
    settings.DEMO_ACCESO_DIRECTO = True
    dueno = crear_usuario(rol=Rol.DUENO)
    usuario = crear_usuario(rol=Rol.OPERARIO)
    usuario.set_password("clave-para-prueba")
    usuario.save(update_fields=["password"])
    asignar_rol(dueno, usuario, Rol.DUENO, "Apoyo en decisiones")

    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(channel=pytestconfig.getoption("--browser-channel"))
        page = browser.new_page(viewport={"width": ancho, "height": 960})
        page.set_default_timeout(8000)
        page.set_default_navigation_timeout(8000)
        page.goto(live_server.url + reverse("ingreso_trabajadores"))
        page.locator('input[name="login"]').fill(usuario.correo)
        page.locator('input[name="password"]').fill("clave-para-prueba")
        page.locator('form:has(input[name="password"]) button[type="submit"]').click()
        # Con el rol Dueño no se pide elegir rol: cambia de vista desde la barra lateral.
        barra = page.get_by_role("navigation", name="Vistas por rol")
        expect(barra).to_be_visible()
        expect(page.get_by_role("heading", name="Elige tu rol")).to_have_count(0)
        expect(page.get_by_label("Rol activo")).to_have_count(0)
        barra.get_by_role("button", name="Dueño").click()
        expect(page).to_have_url(live_server.url + reverse("inicio"))
        expect(page.locator("body")).to_have_attribute("data-rol", Rol.DUENO)
        color_dueno = page.evaluate(
            "getComputedStyle(document.body).getPropertyValue('--rol').trim()"
        )

        boton_menu = page.get_by_role("button", name="Menú", exact=True)
        if boton_menu.is_visible():
            boton_menu.click()
        expect(page.get_by_role("link", name="Usuarios", exact=True)).to_be_visible()
        if boton_menu.is_visible():
            boton_menu.click()
        barra.get_by_role("button", name="Operario").click()
        expect(page).to_have_url(live_server.url + reverse("produccion:escanear"))
        expect(page.locator("body")).to_have_attribute("data-rol", Rol.OPERARIO)
        color_operario = page.evaluate(
            "getComputedStyle(document.body).getPropertyValue('--rol').trim()"
        )
        assert color_dueno and color_operario and color_dueno != color_operario
        expect(page.get_by_role("link", name="Usuarios", exact=True)).to_have_count(0)
        respuesta = page.goto(live_server.url + reverse("usuarios:lista"))
        assert respuesta is not None and respuesta.status == 403
        browser.close()

    assert Bitacora.objects.filter(usuario=usuario, accion="cambiar_rol_activo").count() == 2


def test_revision_por_perfil_y_capturas_i12(
    live_server, settings, crear_usuario, con_totp, empresa, pytestconfig
):
    """T12.9 y T12.11: colores por rol, sin desbordamiento ni errores a 390, 800 y 1280 px."""
    salida = Path(settings.BASE_DIR) / "evidencia" / "i12"
    salida.mkdir(parents=True, exist_ok=True)
    anchos = ((390, 844), (800, 1280), (1280, 900))
    destinos = {
        Rol.CLIENTE_EMPRESA: reverse("portal:solicitar"),
        Rol.CONSUMIDOR: reverse("mi_cuenta"),
    }

    sesiones: list[tuple[str, str, dict[str, str]]] = []
    for rol in Rol.values:
        usuario = crear_usuario(
            rol=rol,
            cliente=empresa if rol == Rol.CLIENTE_EMPRESA else None,
            is_staff=rol == Rol.DUENO,
        )
        if rol in ROLES_CON_SEGUNDO_FACTOR:
            con_totp(usuario)
        navegador = Client()
        navegador.force_login(usuario)
        cookie = {
            "name": settings.SESSION_COOKIE_NAME,
            "value": navegador.cookies[settings.SESSION_COOKIE_NAME].value,
            "url": live_server.url,
        }
        sesiones.append((rol, destinos.get(rol, reverse("inicio")), cookie))

    colores_por_rol: dict[str, str] = {}
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(channel=pytestconfig.getoption("--browser-channel"))
        for rol, ruta, cookie in sesiones:
            contexto = browser.new_context()
            contexto.add_cookies([cookie])
            pagina = contexto.new_page()
            pagina.set_default_timeout(8000)
            errores: list[str] = []
            pagina.on("pageerror", lambda err, destino=errores: destino.append(str(err)))

            for ancho, alto in anchos:
                pagina.set_viewport_size({"width": ancho, "height": alto})
                respuesta = pagina.goto(live_server.url + ruta)
                assert respuesta is not None and respuesta.status == 200, (rol, ancho, ruta)
                expect(pagina.locator("h1")).to_be_visible()
                if rol in ROLES_TRABAJADORES:
                    expect(pagina.locator("body")).to_have_attribute("data-rol", rol)
                    color_rol = pagina.evaluate(
                        "getComputedStyle(document.body).getPropertyValue('--rol').trim()"
                    )
                    assert color_rol, f"Sin token --rol calculado para {rol}"
                    colores_por_rol[rol] = color_rol
                else:
                    assert pagina.locator("body").get_attribute("data-rol") is None
                assert pagina.evaluate(
                    "document.documentElement.scrollWidth <= window.innerWidth"
                ), (
                    rol,
                    ancho,
                )
                pagina.screenshot(path=str(salida / f"{rol}-{ancho}.png"), full_page=True)

            assert errores == [], (rol, errores)
            contexto.close()
        browser.close()

    assert len(colores_por_rol) == len(ROLES_TRABAJADORES)
    assert len(set(colores_por_rol.values())) == len(ROLES_TRABAJADORES)
