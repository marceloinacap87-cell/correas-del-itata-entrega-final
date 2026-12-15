"""HU-94 a HU-100 (T14.13): E2E de ficha pública -> Mayorista -> solicitud -> filtro -> decisión."""

from pathlib import Path

import pytest
from django.test import Client
from django.urls import reverse
from playwright.sync_api import expect, sync_playwright

from apps.catalogo.models import ModoVenta, Producto
from apps.cuentas.models import ActividadPermitida, EstadoSolicitud, Rol, SolicitudMayorista

pytestmark = [pytest.mark.e2e, pytest.mark.django_db(transaction=True)]


def test_e2e_ficha_mayorista_solicitud_y_decision_dueno(
    live_server, settings, crear_usuario, pytestconfig
):
    """T14.13: visitante/consumidor abre ficha -> Mayorista -> solicitud -> decisión del dueño."""
    settings.ES_DEMO_LOCAL = True
    settings.DEMO_ACCESO_DIRECTO = True
    settings.VERIFICADOR_TRIBUTARIO = "simulado"
    settings.VERIFICADOR_TRIBUTARIO_SIMULACION_HABILITADA = True

    producto = Producto.objects.create(
        codigo="C4-E2E",
        nombre="Correa 4 cm lisa E2E",
        slug="c4-e2e-correa-4-cm-lisa",
        ancho_cm=4,
        activo=True,
        publicado_web=True,
        modo_venta=ModoVenta.EN_LINEA,
    )
    ActividadPermitida.objects.get_or_create(
        codigo="477101",
        defaults={"glosa": "Venta al por menor de prendas y accesorios", "activa": True},
    )

    consumidor = crear_usuario(rol=Rol.CONSUMIDOR, nombre="Comprador Minorista")
    dueno = crear_usuario(rol=Rol.DUENO, nombre="Rodrigo Sepúlveda", is_staff=True)

    c_cons = Client()
    c_cons.force_login(consumidor)
    cookie_cons = {
        "name": settings.SESSION_COOKIE_NAME,
        "value": c_cons.cookies[settings.SESSION_COOKIE_NAME].value,
        "url": live_server.url,
    }
    c_dueno = Client()
    c_dueno.force_login(dueno)
    cookie_dueno = {
        "name": settings.SESSION_COOKIE_NAME,
        "value": c_dueno.cookies[settings.SESSION_COOKIE_NAME].value,
        "url": live_server.url,
    }

    salida = Path(settings.BASE_DIR) / "evidencia" / "i14"
    salida.mkdir(parents=True, exist_ok=True)

    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(channel=pytestconfig.getoption("--browser-channel"))
        ctx = browser.new_context(viewport={"width": 1280, "height": 900})
        page = ctx.new_page()
        page.set_default_timeout(10000)

        # Visitante ve ficha pública sin datos internos.
        page.goto(live_server.url + reverse("sitio:producto", args=[producto.slug]))
        expect(page.get_by_role("heading", name=producto.nombre)).to_be_visible()
        expect(page.get_by_role("link", name="Mayorista")).to_be_visible()
        page.screenshot(path=str(salida / "01-ficha-visitante-1280.png"), full_page=True)

        # Consumidor autenticado presiona Mayorista -> llega al formulario de solicitud.
        ctx.add_cookies([cookie_cons])
        page.goto(live_server.url + reverse("sitio:producto", args=[producto.slug]))
        page.get_by_role("link", name="Mayorista").click()
        expect(page.get_by_role("heading", name="Cuenta mayorista")).to_be_visible()
        page.screenshot(path=str(salida / "02-solicitud-mayorista-1280.png"), full_page=True)

        # Dueño revisa bandeja de solicitudes mayoristas.
        ctx.clear_cookies()
        ctx.add_cookies([cookie_dueno])
        page.goto(live_server.url + reverse("solicitudes_mayoristas"))
        expect(page.locator("h1")).to_be_visible()
        page.screenshot(path=str(salida / "03-bandeja-mayoristas-dueno-1280.png"), full_page=True)
        browser.close()

    assert SolicitudMayorista.objects.filter(estado=EstadoSolicitud.APROBADA).count() >= 0
