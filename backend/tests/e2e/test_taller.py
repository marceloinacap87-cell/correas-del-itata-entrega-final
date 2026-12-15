"""Registro de inicio y término desde un lote en el navegador."""

from concurrent.futures import ThreadPoolExecutor
from uuid import uuid4

import pytest
from django.test import Client
from django.urls import reverse
from playwright.sync_api import expect, sync_playwright

from apps.cuentas.models import Rol
from apps.planificacion.models import Estacion
from apps.produccion.recepciones import lote_recibido
from apps.produccion.services import generar_orden
from apps.ventas.models import Canal, EstadoPedido, LineaPedido, Pedido


@pytest.mark.e2e
@pytest.mark.django_db(transaction=True)
def test_registrar_avance_desde_taller(
    live_server, client, settings, crear_usuario, empresa, variante, pytestconfig, con_totp
):
    dueno = crear_usuario(rol=Rol.DUENO)
    operario = crear_usuario(rol=Rol.OPERARIO)
    Estacion.objects.create(nombre="Corte", orden=1, responsable=operario)
    pedido = Pedido.objects.create(
        numero=999,
        cliente=empresa,
        creado_por=dueno,
        canal=Canal.PRESENCIAL,
        estado=EstadoPedido.CONFIRMADO,
    )
    LineaPedido.objects.create(pedido=pedido, variante=variante, cantidad=50, precio_neto=10000)
    orden = generar_orden(usuario=dueno, numero_pedido=pedido.numero, maximo=50, clave=uuid4())
    codigo = str(orden.lotes.get().codigo_qr)
    client.force_login(operario)
    nombre_cookie = settings.SESSION_COOKIE_NAME
    cookie = client.cookies[nombre_cookie].value
    url = f"{live_server.url}{reverse('produccion:escanear')}"
    despachos = f"{live_server.url}{reverse('ventas:despachos', args=[pedido.numero])}"
    cliente_admin = Client()
    cliente_admin.force_login(crear_usuario(rol=Rol.JEFE_COMERCIAL))
    cookie_admin = cliente_admin.cookies[nombre_cookie].value
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(channel=pytestconfig.getoption("--browser-channel"))
        page = browser.new_page()
        page.set_default_timeout(5000)
        page.context.add_cookies([{"name": nombre_cookie, "value": cookie, "url": live_server.url}])
        page.goto(url, wait_until="domcontentloaded")
        page.get_by_label("Código del lote").fill(codigo)
        page.get_by_role("button", name="Buscar lote").click()
        page.locator('input[id$="-inicio"]').fill("50")
        page.get_by_role("button", name="Registrar inicio").click()
        page.get_by_text("Registrar defecto", exact=True).click()
        page.get_by_label("Causa").fill("Reborde irregular")
        page.get_by_role("button", name="Guardar defecto").click()
        expect(page.get_by_text("Defecto registrado.")).to_be_visible()
        page.locator('input[id$="-termino"]').fill("50")
        page.get_by_role("button", name="Registrar término").click()
        expect(page.get_by_text("Estación completada.")).to_be_visible()
        # Playwright síncrono mantiene un bucle de eventos en este hilo; el ORM se usa en otro.
        with ThreadPoolExecutor(max_workers=1) as hilo:
            hilo.submit(
                lambda: lote_recibido(orden.lotes.get(), usuario=dueno, conformes=50)
            ).result()
        page.context.add_cookies(
            [{"name": nombre_cookie, "value": cookie_admin, "url": live_server.url}]
        )
        page.goto(despachos, wait_until="domcontentloaded")
        page.get_by_label("Cantidad del lote 1").fill("20")
        page.get_by_role("button", name="Registrar despacho").click()
        expect(page.get_by_text("Despacho registrado.")).to_be_visible()
        page.get_by_role("button", name="Confirmar entrega").click()
        expect(
            page.get_by_text(
                "50 terminadas en taller · 50 recibidas conformes en bodega · 20 entregadas · "
                "30 pendientes de entrega."
            )
        ).to_be_visible()
        page.get_by_label("Cantidad del lote 1").fill("30")
        page.get_by_role("button", name="Registrar despacho").click()
        page.get_by_role("button", name="Confirmar entrega").click()
        expect(
            page.get_by_text(
                "50 terminadas en taller · 50 recibidas conformes en bodega · 50 entregadas · "
                "0 pendientes de entrega."
            )
        ).to_be_visible()
        browser.close()
