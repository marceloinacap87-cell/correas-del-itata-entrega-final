"""HU-92 y HU-93 (T13.7): E2E de emisión de factura por período y resumen mensual."""

from datetime import datetime, time
from decimal import Decimal
from pathlib import Path
from uuid import uuid4

import pytest
from django.test import Client
from django.urls import reverse
from django.utils import timezone
from playwright.sync_api import expect, sync_playwright

from apps.cuentas.models import Rol
from apps.facturacion.models import (
    DocumentoTributario,
    EstadoDocumento,
    TipoDocumento,
)
from apps.produccion.models import EstadoProduccion, Lote, OrdenTrabajo
from apps.produccion.recepciones import lote_recibido
from apps.ventas.models import (
    Canal,
    Despacho,
    EstadoDespacho,
    EstadoPedido,
    LineaDespacho,
    LineaPedido,
    MedioDespacho,
    Pedido,
    ValidacionDespacho,
)

pytestmark = [pytest.mark.e2e, pytest.mark.django_db(transaction=True)]


def _crear_despacho_facturable(dueno, empresa, variante, numero: int, folio_guia: int) -> Despacho:
    hoy = timezone.localdate()
    resuelto = timezone.make_aware(datetime.combine(hoy, time(14, 0)))
    pedido = Pedido.objects.create(
        numero=numero, cliente=empresa, canal=Canal.PORTAL, estado=EstadoPedido.ENTREGADO
    )
    linea = LineaPedido.objects.create(
        pedido=pedido,
        variante=variante,
        cantidad=10,
        precio_neto=Decimal("1000"),
        cantidad_entregada=10,
    )
    ot = OrdenTrabajo.objects.create(
        numero=numero,
        pedido=pedido,
        creada_por=dueno,
        estado=EstadoProduccion.TERMINADO,
        clave_operacion=uuid4(),
    )
    lote = Lote.objects.create(
        orden=ot,
        linea_pedido=linea,
        posicion=1,
        cantidad=10,
        estado=EstadoProduccion.TERMINADO,
    )
    lote_recibido(lote, usuario=dueno)
    despacho = Despacho.objects.create(
        pedido=pedido,
        fecha=hoy,
        medio=MedioDespacho.RUTA_PROPIA,
        bultos=1,
        estado=EstadoDespacho.ENTREGADO,
        validacion=ValidacionDespacho.RECEPCION,
        resuelto_en=resuelto,
        clave_operacion=uuid4(),
        creado_por=dueno,
    )
    LineaDespacho.objects.create(despacho=despacho, lote=lote, cantidad=10)
    DocumentoTributario.objects.create(
        despacho=despacho,
        tipo=TipoDocumento.GUIA,
        estado=EstadoDocumento.EMITIDO,
        folio=folio_guia,
        neto=10000,
        iva=1900,
        total=11900,
        detalle={},
        ambiente="falso",
        fecha_emision=hoy,
        siguiente_envio=resuelto,
    )
    return despacho


def test_e2e_facturacion_por_periodo_y_resumen(
    live_server, settings, crear_usuario, empresa, variante, pytestconfig
):
    """T13.7: Finanzas previsualiza y emite factura de período, y consulta /facturacion/resumen/."""
    settings.ES_DEMO_LOCAL = True
    settings.DEMO_ACCESO_DIRECTO = True
    settings.OPENFACTURA_MODO = "falso"
    settings.OPENFACTURA_SIMULACION_HABILITADA = True

    empresa.codigo = "CL-01"
    empresa.rut = "76086428-5"
    empresa.razon_social = "Cadena de vestuario Concepción"
    empresa.giro = "Vestuario"
    empresa.direccion = "Barros Arana 100"
    empresa.ciudad = "Concepción"
    empresa.save()

    dueno = crear_usuario(rol=Rol.DUENO, nombre="Rodrigo Sepúlveda", is_staff=True)
    finanzas = crear_usuario(rol=Rol.FINANZAS, nombre="Finanzas de demostración")
    d1 = _crear_despacho_facturable(dueno, empresa, variante, 1371, 5271)
    d2 = _crear_despacho_facturable(dueno, empresa, variante, 1372, 5272)

    hoy = timezone.localdate()
    cliente_http = Client()
    cliente_http.force_login(finanzas)
    cookie = {
        "name": settings.SESSION_COOKIE_NAME,
        "value": cliente_http.cookies[settings.SESSION_COOKIE_NAME].value,
        "url": live_server.url,
    }

    comprador = crear_usuario(rol=Rol.CLIENTE_EMPRESA, cliente=empresa)
    cliente_mayorista = Client()
    cliente_mayorista.force_login(comprador)
    cookie_mayorista = {
        **cookie,
        "value": cliente_mayorista.cookies[settings.SESSION_COOKIE_NAME].value,
    }

    salida = Path(settings.BASE_DIR) / "evidencia" / "i13"
    salida.mkdir(parents=True, exist_ok=True)

    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(channel=pytestconfig.getoption("--browser-channel"))
        context = browser.new_context(viewport={"width": 1280, "height": 900})
        context.add_cookies([cookie])
        page = context.new_page()
        page.set_default_timeout(10000)

        url = (
            f"{live_server.url}{reverse('factura_periodo')}"
            f"?cliente={empresa.pk}&ano={hoy.year}&mes={hoy.month}"
        )
        page.goto(url)
        page.locator(f'input[name="despachos"][value="{d1.pk}"]').check()
        page.locator(f'input[name="despachos"][value="{d2.pk}"]').check()
        page.locator('button[name="accion"][value="previsualizar"]').click()
        expect(page.get_by_text("$20.000")).to_be_visible()
        page.screenshot(path=str(salida / "01-periodo-previa-1280.png"), full_page=True)

        page.locator('button[name="accion"][value="emitir"]').click()
        expect(page.get_by_text("registrada para su emisión")).to_be_visible()
        page.screenshot(path=str(salida / "02-periodo-emitida-1280.png"), full_page=True)

        page.goto(
            f"{live_server.url}{reverse('resumen_facturacion')}?ano={hoy.year}&mes={hoy.month}"
        )
        expect(page.get_by_role("heading", name="Resumen de facturación")).to_be_visible()
        expect(page.get_by_text("$23.800").first).to_be_visible()
        page.screenshot(path=str(salida / "03-resumen-1280.png"), full_page=True)
        context.clear_cookies()
        context.add_cookies([cookie_mayorista])
        page.goto(f"{live_server.url}{reverse('portal:mis_pedidos')}")
        page.get_by_role("link", name="Facturas", exact=True).click()
        expect(page.get_by_role("heading", name="Facturas por período")).to_be_visible()
        folio_visible = page.locator("tbody tr td").first.inner_text()
        page.screenshot(path=str(salida / "04-facturas-mayorista-1280.png"), full_page=True)
        browser.close()

    factura = DocumentoTributario.objects.get(
        cliente=empresa, periodo=hoy.replace(day=1), estado=EstadoDocumento.EMITIDO
    )
    assert folio_visible == str(factura.folio)
