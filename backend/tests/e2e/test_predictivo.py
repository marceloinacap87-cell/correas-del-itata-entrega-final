from io import StringIO
from pathlib import Path

import pytest
from django.core.management import call_command
from django.urls import reverse
from playwright.sync_api import expect, sync_playwright

pytestmark = [pytest.mark.e2e, pytest.mark.django_db(transaction=True)]


@pytest.mark.parametrize("ancho,alto", [(390, 844), (800, 1280), (1280, 900)])
def test_motor_caso_grafico_escenario_historial(
    live_server, client, settings, crear_usuario, con_totp, pytestconfig, monkeypatch, ancho, alto
):
    monkeypatch.delenv("CLAVE_DEMO", raising=False)
    call_command("cargar_caso", forzar=True, stdout=StringIO())
    client.force_login(con_totp(crear_usuario()))
    with sync_playwright() as p:
        browser = p.chromium.launch(channel=pytestconfig.getoption("--browser-channel"))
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
        page.goto(live_server.url + reverse("motor_predictivo"))
        page.locator('[name="mes_evento"]').fill("2026-12")
        page.locator('[name="ajuste"]').fill("20")
        page.locator('[name="motivo"]').fill("Campaña Navidad del escenario")
        page.get_by_role("button", name="Calcular y conservar escenario").click()
        demanda = page.locator("#grafico-predictivo canvas")
        expect(demanda).to_have_count(1)
        expect(page.get_by_role("heading", name="Pedidos y demanda adicional")).to_be_visible()
        expect(page.get_by_text("Campaña Navidad del escenario", exact=False)).to_be_visible()
        assert demanda.evaluate("c => c.width > 100 && c.height > 100")
        assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth")
        carpeta = Path(__file__).resolve().parents[2] / "evidencia/hu87"
        carpeta.mkdir(exist_ok=True, parents=True)
        page.screenshot(path=str(carpeta / f"motor-{ancho}.png"), full_page=True)
        assert not errores
        browser.close()
