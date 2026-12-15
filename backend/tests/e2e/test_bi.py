"""HU-101 y HU-102 (T15.9): E2E del panel BI filtrado por rol."""

from datetime import date, datetime, time
from decimal import Decimal
from pathlib import Path
from uuid import uuid4

import pytest
from django.test import Client
from django.urls import reverse
from django.utils import timezone
from playwright.sync_api import expect, sync_playwright

from apps.bi.carga import cargar
from apps.bi.models import CodigoAreaBI
from apps.cuentas.models import Rol
from apps.ventas.models import Canal, EstadoPedido, LineaPedido, Pedido

pytestmark = [pytest.mark.e2e, pytest.mark.django_db(transaction=True)]


def test_e2e_bi_filtrado_por_rol(
    live_server, settings, crear_usuario, empresa, variante, pytestconfig
):
    """T15.9: Dueño navega pestañas y filtros en URL; Finanzas solo ve su área."""
    settings.ES_DEMO_LOCAL = True
    settings.DEMO_ACCESO_DIRECTO = True

    dueno = crear_usuario(rol=Rol.DUENO, nombre="Rodrigo Sepúlveda", is_staff=True)
    finanzas = crear_usuario(rol=Rol.FINANZAS, nombre="Finanzas de demostración")

    hoy = timezone.localdate()
    p = Pedido.objects.create(
        numero=1591, cliente=empresa, canal=Canal.PORTAL, estado=EstadoPedido.ENTREGADO
    )
    LineaPedido.objects.create(
        pedido=p,
        variante=variante,
        cantidad=25,
        precio_neto=Decimal("10000"),
        cantidad_entregada=25,
    )
    Pedido.objects.filter(pk=p.pk).update(
        creado_en=timezone.make_aware(datetime.combine(hoy, time(10, 0)))
    )
    cargar(desde=date(hoy.year, hoy.month, 1), hasta=hoy, clave=uuid4(), usuario=dueno)

    salida = Path(settings.BASE_DIR) / "evidencia" / "i15"
    salida.mkdir(parents=True, exist_ok=True)

    c_dueno = Client()
    c_dueno.force_login(dueno)
    cookie_dueno = {
        "name": settings.SESSION_COOKIE_NAME,
        "value": c_dueno.cookies[settings.SESSION_COOKIE_NAME].value,
        "url": live_server.url,
    }
    c_fin = Client()
    c_fin.force_login(finanzas)
    cookie_fin = {
        "name": settings.SESSION_COOKIE_NAME,
        "value": c_fin.cookies[settings.SESSION_COOKIE_NAME].value,
        "url": live_server.url,
    }

    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(channel=pytestconfig.getoption("--browser-channel"))
        ctx = browser.new_context(viewport={"width": 1280, "height": 900})
        ctx.add_cookies([cookie_dueno])
        page = ctx.new_page()
        page.set_default_timeout(10000)

        page.goto(live_server.url + reverse("bi:panel"))
        expect(page.get_by_role("heading", name="BI integrado · General")).to_be_visible()
        expect(page.get_by_role("link", name="Comercial")).to_be_visible()
        page.screenshot(path=str(salida / "01-bi-dueno-general-1280.png"), full_page=True)

        page.get_by_role("link", name="Comercial").click()
        expect(page.get_by_role("heading", name="BI integrado · Comercial")).to_be_visible()
        page.screenshot(path=str(salida / "02-bi-dueno-comercial-1280.png"), full_page=True)

        ctx.clear_cookies()
        ctx.add_cookies([cookie_fin])
        page.goto(live_server.url + reverse("bi:panel"))
        expect(page.get_by_role("heading", name="BI integrado · Finanzas")).to_be_visible()
        expect(page.get_by_role("link", name="Comercial")).to_have_count(0)
        page.screenshot(path=str(salida / "03-bi-finanzas-1280.png"), full_page=True)
        resp_403 = page.goto(
            f"{live_server.url}{reverse('bi:panel')}?area={CodigoAreaBI.COMERCIAL}"
        )
        assert resp_403 is not None and resp_403.status == 403
        browser.close()
