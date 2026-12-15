"""I17 (T17.9): E2E de trabajos, documentos operativos imprimibles y facturación por rango."""

from datetime import date, datetime, time
from decimal import Decimal
from uuid import uuid4

import pytest
from django.test import Client
from django.urls import reverse
from django.utils import timezone
from playwright.sync_api import expect, sync_playwright

from apps.cuentas.models import Rol
from apps.facturacion.models import DocumentoTributario, EstadoDocumento, TipoDocumento
from apps.produccion.models import EstadoProduccion, Lote, OrdenTrabajo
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


def _crear_despacho(
    dueno, empresa, variante, *, numero: int, fecha: date, folio_guia: int
) -> tuple[Pedido, Despacho]:
    tz = timezone.get_current_timezone()
    pedido = Pedido.objects.create(
        numero=numero,
        cliente=empresa,
        canal=Canal.PORTAL,
        estado=EstadoPedido.ENTREGADO,
        fecha_comprometida=fecha,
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
    despacho = Despacho.objects.create(
        pedido=pedido,
        fecha=fecha,
        medio=MedioDespacho.COURIER,
        bultos=1,
        seguimiento=f"SEG-{numero}",
        estado=EstadoDespacho.ENTREGADO,
        validacion=ValidacionDespacho.RECEPCION,
        resuelto_en=timezone.make_aware(datetime.combine(fecha, time(14, 0)), tz),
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
        iva=0,
        total=10000,
        detalle={},
        ambiente="falso",
        fecha_emision=fecha,
        siguiente_envio=timezone.now(),
    )
    return pedido, despacho


def test_e2e_i17_trabajos_documentos_y_facturacion_rango(
    live_server, settings, pytestconfig, crear_usuario, empresa, variante
):
    settings.ES_DEMO_LOCAL = True
    settings.DEMO_ACCESO_DIRECTO = True
    settings.OPENFACTURA_MODO = "falso"
    settings.OPENFACTURA_SIMULACION_HABILITADA = True

    empresa.codigo = "CL-17"
    empresa.rut = "76086428-5"
    empresa.razon_social = "Comercial Itata E2E SpA"
    empresa.giro = "Vestuario"
    empresa.direccion = "Av. Libertad 200"
    empresa.ciudad = "Chillán"
    empresa.save()

    dueno = crear_usuario(rol=Rol.DUENO, nombre="Dueño E2E", is_staff=True)
    finanzas = crear_usuario(rol=Rol.FINANZAS, nombre="Finanzas E2E")

    p_oct, d_oct = _crear_despacho(
        dueno, empresa, variante, numero=1701, fecha=date(2026, 10, 28), folio_guia=9101
    )
    p_nov, d_nov = _crear_despacho(
        dueno, empresa, variante, numero=1702, fecha=date(2026, 11, 5), folio_guia=9102
    )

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
        **cookie_dueno,
        "value": c_fin.cookies[settings.SESSION_COOKIE_NAME].value,
    }

    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(channel=pytestconfig.getoption("--browser-channel"))
        # 1. Dueño recorre Trabajos (tablet 800x1280) -> ficha -> documentos operativos.
        ctx_tablet = browser.new_context(viewport={"width": 800, "height": 1280})
        ctx_tablet.add_cookies([cookie_dueno])
        page = ctx_tablet.new_page()
        page.set_default_timeout(10000)

        page.goto(f"{live_server.url}{reverse('flujo:trabajos')}")
        expect(page.get_by_role("heading", name="Trabajos", exact=True)).to_be_visible()
        expect(page.get_by_text(f"Pedido N° {p_oct.numero}")).to_be_visible()
        overflow = page.evaluate(
            "document.documentElement.scrollWidth > document.documentElement.clientWidth"
        )
        assert not overflow

        page.get_by_role("link", name=f"Pedido N° {p_oct.numero}").click()
        expect(page.get_by_role("heading", name=f"Pedido N° {p_oct.numero}")).to_be_visible()
        expect(page.get_by_text("Documentos operativos")).to_be_visible()

        # Ficha de trabajo imprimible
        page.goto(f"{live_server.url}{reverse('flujo:doc_ficha_trabajo', args=[p_oct.numero])}")
        expect(page.get_by_text("Sin validez tributaria").first).to_be_visible()

        # Boleta operativa imprimible
        page.goto(f"{live_server.url}{reverse('flujo:doc_boleta_operativa', args=[p_oct.numero])}")
        expect(page.get_by_text("Boleta operativa")).to_be_visible()

        # Datos de envío imprimibles
        page.goto(
            f"{live_server.url}{reverse('flujo:doc_datos_envio', args=[p_oct.numero, d_oct.pk])}"
        )
        expect(page.get_by_text("Av. Libertad 200")).to_be_visible()
        ctx_tablet.close()

        # 2. Finanzas usa rango Desde/Hasta que cruza meses y emite grupo de octubre.
        ctx_fin = browser.new_context(viewport={"width": 1280, "height": 900})
        ctx_fin.add_cookies([cookie_fin])
        pfin = ctx_fin.new_page()
        pfin.set_default_timeout(10000)

        rango_url = (
            f"{live_server.url}{reverse('factura_periodo')}"
            f"?modo=rango&cliente={empresa.pk}&desde=2026-10-25&hasta=2026-11-10"
        )
        pfin.goto(rango_url)
        pfin.locator(f'input[name="despachos"][value="{d_oct.pk}"]').check()
        pfin.locator(f'input[name="despachos"][value="{d_nov.pk}"]').check()
        pfin.locator('button[name="accion"][value="previsualizar"]').click()

        expect(pfin.get_by_text("D.L. 825")).to_be_visible()
        expect(pfin.locator('[data-grupo-mes="2026-10"]')).to_be_visible()
        expect(pfin.locator('[data-grupo-mes="2026-11"]')).to_be_visible()

        pfin.locator(
            '[data-grupo-mes="2026-10"] button[name="accion"][value="emitir_grupo"]'
        ).click()
        expect(pfin.get_by_text("registrada para su emisión")).to_be_visible()
        expect(pfin.get_by_text(f"Pedido N° {p_nov.numero}")).to_be_visible()
        ctx_fin.close()
        browser.close()
