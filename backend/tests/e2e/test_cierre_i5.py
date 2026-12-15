"""Entrega documentada y comparación histórica en navegador."""

from io import StringIO
from uuid import uuid4

import pytest
from django.core.management import call_command
from django.urls import reverse
from django.utils import timezone
from django_vite.core.asset_loader import DjangoViteAssetLoader
from playwright.sync_api import expect, sync_playwright

from apps.cuentas.models import Rol
from apps.produccion.services import generar_orden
from apps.ventas.models import (
    Canal,
    Cliente,
    Despacho,
    EstadoDespacho,
    EstadoPedido,
    LineaDespacho,
    LineaPedido,
    MedioDespacho,
    Pedido,
    ValidacionDespacho,
)


@pytest.mark.e2e
@pytest.mark.django_db(transaction=True)
def test_cierre_documental_y_comparacion(
    live_server, client, settings, crear_usuario, con_totp, monkeypatch, pytestconfig
):
    monkeypatch.delenv("CLAVE_DEMO", raising=False)
    call_command("cargar_caso", forzar=True, stdout=StringIO())
    settings.DJANGO_VITE = {"default": {**settings.DJANGO_VITE["default"], "dev_mode": False}}
    monkeypatch.setattr(DjangoViteAssetLoader, "_instance", None)
    dueno = con_totp(crear_usuario(rol=Rol.DUENO))
    cliente = Cliente.objects.get(codigo="CL-04")
    cliente.giro = "Venta de accesorios"
    cliente.direccion = "Calle Uno 123"
    cliente.save()
    variante = LineaPedido.objects.select_related("variante").first().variante
    pedido = Pedido.objects.create(
        numero=999,
        cliente=cliente,
        creado_por=dueno,
        canal=Canal.PRESENCIAL,
        estado=EstadoPedido.CONFIRMADO,
    )
    LineaPedido.objects.create(pedido=pedido, variante=variante, cantidad=4, precio_neto=10000)
    orden = generar_orden(
        usuario=dueno,
        numero_pedido=pedido.numero,
        maximo=4,
        clave=uuid4(),
        sin_reserva_completa=True,
        motivo="Preparación del caso documental",
    )
    entrega = Despacho.objects.create(
        pedido=pedido,
        fecha=timezone.localdate(),
        medio=MedioDespacho.RETIRO,
        bultos=1,
        creado_por=dueno,
        estado=EstadoDespacho.ENTREGADO,
        validacion=ValidacionDespacho.MIGRACION,
        resuelto_en=timezone.now(),
        clave_operacion=uuid4(),
    )
    LineaDespacho.objects.create(despacho=entrega, lote=orden.lotes.get(), cantidad=2)
    client.force_login(dueno)
    nombre_cookie = settings.SESSION_COOKIE_NAME
    cookie = client.cookies[nombre_cookie].value
    with sync_playwright() as playwright:
        navegador = playwright.chromium.launch(channel=pytestconfig.getoption("--browser-channel"))
        pagina = navegador.new_page(viewport={"width": 900, "height": 1000})
        pagina.context.add_cookies(
            [{"name": nombre_cookie, "value": cookie, "url": live_server.url}]
        )
        pagina.goto(f"{live_server.url}{reverse('ventas:detalle', args=[pedido.numero])}")
        pagina.get_by_role("link", name="Documentos tributarios").click()
        expect(pagina.get_by_text("$23.800", exact=True)).to_be_visible()
        pagina.get_by_role("button", name="Emitir factura").click()
        expect(pagina.get_by_text("Emitido · Simulación")).to_be_visible()
        pagina.goto(f"{live_server.url}{reverse('comparacion')}")
        pagina.get_by_label("Año de la demanda").select_option("2025")
        pagina.get_by_role("button", name="Ejecutar comparación").click()
        expect(pagina.get_by_role("heading", name="Serie 2025", exact=False)).to_be_visible()
        expect(pagina.get_by_role("columnheader", name="Con sistema")).to_be_visible()
        navegador.close()
