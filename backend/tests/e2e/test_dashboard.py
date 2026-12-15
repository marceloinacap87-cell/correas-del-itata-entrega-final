"""Dashboard de «Gráficos» con dos años de demanda del caso y una ejecución del motor (D-74)."""

from datetime import date
from pathlib import Path
from uuid import uuid4

import pytest
from django.urls import reverse
from django.utils import timezone
from playwright.sync_api import expect, sync_playwright

from apps.compras.models import DemandaHistorica
from apps.indicadores.models import EjecucionPredictiva
from motores.proyeccion import desplazar_mes

# Forma de una temporada de correas: alza en marzo y en diciembre.
CURVA = (820, 860, 1180, 980, 900, 870, 910, 940, 1010, 1060, 1240, 1610)


@pytest.mark.e2e
@pytest.mark.django_db(transaction=True)
@pytest.mark.parametrize("ancho,alto", [(390, 844), (1280, 900)])
def test_dashboard_con_historia_y_motor(
    live_server, client, settings, crear_usuario, con_totp, pytestconfig, ancho, alto
):
    dueno = con_totp(crear_usuario())
    inicio = timezone.localdate().replace(day=1)
    periodo = date(inicio.year - 1, 1, 1)
    while periodo < inicio:
        DemandaHistorica.objects.create(
            periodo=periodo, correas=CURVA[periodo.month - 1], cargado_por=dueno
        )
        periodo = desplazar_mes(periodo, 1)
    EjecucionPredictiva.objects.create(
        clave=uuid4(),
        usuario=dueno,
        parametros={},
        entrada={},
        resultado={
            "pronostico": [
                {
                    "periodo": desplazar_mes(inicio, i).isoformat(),
                    "cantidad": str(CURVA[desplazar_mes(inicio, i).month - 1]),
                    "escenario": str(CURVA[desplazar_mes(inicio, i).month - 1]),
                }
                for i in range(6)
            ]
        },
        huella="e" * 64,
        version="prueba",
    )
    client.force_login(dueno)
    with sync_playwright() as p:
        browser = p.chromium.launch(channel=pytestconfig.getoption("--browser-channel"))
        page = browser.new_page(viewport={"width": ancho, "height": alto})
        errores: list[str] = []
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
        page.goto(live_server.url + reverse("analisis"))
        expect(page.locator("[data-tablero] canvas")).to_have_count(3)
        expect(page.get_by_role("heading", name="Próximos meses")).to_be_visible()
        expect(page.locator(".tablero-lista").last).to_contain_text(
            f"{CURVA[inicio.month - 1]:,}".replace(",", ".")
        )
        assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth")
        carpeta = Path(__file__).resolve().parents[2] / "evidencia/d74"
        carpeta.mkdir(parents=True, exist_ok=True)
        page.wait_for_timeout(900)  # termina la animación de Chart.js antes de capturar
        page.locator("section.tablero").screenshot(path=str(carpeta / f"dashboard-{ancho}.png"))
        # D-75: el análisis detallado se ve como índice cerrado.
        expect(page.locator("details.analisis-seccion[open]")).to_have_count(0)
        page.locator("#detalle").screenshot(path=str(carpeta / f"indice-{ancho}.png"))
        page.locator("#seccion-anual > summary").click()
        expect(page.locator('[data-grafico="anual"]')).to_be_visible()
        page.wait_for_timeout(700)
        page.locator("#detalle").screenshot(path=str(carpeta / f"indice-abierto-{ancho}.png"))
        browser.close()
    assert errores == []
