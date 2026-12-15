"""Recorrido de compra y recepción parcial en un navegador real."""

from datetime import timedelta
from io import StringIO

import pytest
from django.core.management import call_command
from django.urls import reverse
from django.utils import timezone
from playwright.sync_api import expect, sync_playwright

from apps.compras.models import ProveedorMaterial
from apps.cuentas.models import Rol


@pytest.mark.e2e
@pytest.mark.django_db(transaction=True)
def test_compra_y_recepcion_en_navegador(
    live_server, client, settings, crear_usuario, con_totp, monkeypatch, pytestconfig
):
    monkeypatch.delenv("CLAVE_DEMO", raising=False)
    call_command("cargar_caso", forzar=True, stdout=StringIO())
    oferta = ProveedorMaterial.objects.get(material__codigo="CUE-CAF", es_respaldo=True)
    client.force_login(con_totp(crear_usuario(rol=Rol.DUENO)))
    cookie = client.cookies[settings.SESSION_COOKIE_NAME]
    url = f"{live_server.url}{reverse('ordenes_compra')}"
    fecha = (timezone.localdate() + timedelta(days=3)).isoformat()
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(channel=pytestconfig.getoption("--browser-channel"))
        page = browser.new_page()
        page.set_default_timeout(5000)
        page.context.add_cookies(
            [{"name": settings.SESSION_COOKIE_NAME, "value": cookie.value, "url": live_server.url}]
        )
        page.goto(url, wait_until="domcontentloaded")
        expect(page.get_by_role("heading", name="Órdenes de compra")).to_be_visible()
        page.get_by_label("Material y proveedor").select_option(str(oferta.pk))
        page.get_by_role("spinbutton", name="Cantidad").fill("4")
        page.get_by_label("Llegada estimada").fill(fecha)
        page.get_by_role("button", name="Aprobar compra").click()
        page.get_by_role("button", name="Registrar emisión de OC").click()
        page.get_by_label("Cantidad aceptada").fill("2")
        page.get_by_label("Motivo de una diferencia o rechazo").fill(
            "Entrega parcial del proveedor"
        )
        page.get_by_role("button", name="Registrar recepción").click()
        expect(page.get_by_text("Recepción parcial", exact=False).first).to_be_visible()
        expect(page.get_by_text("Pedido 4,00 · Aceptado 2,00 · Pendiente 2,00")).to_be_visible()
        browser.close()
