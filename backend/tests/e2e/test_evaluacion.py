"""Evaluación de una fecha y consulta de una simulación en navegador."""

from datetime import timedelta
from io import StringIO

import pytest
from django.core.management import call_command
from django.urls import reverse
from django.utils import timezone
from django_vite.core.asset_loader import DjangoViteAssetLoader
from playwright.sync_api import expect, sync_playwright

from apps.catalogo.models import Variante
from apps.cuentas.models import Rol
from apps.ventas.models import Canal, Cliente, LineaPedido, Pedido


@pytest.mark.e2e
@pytest.mark.django_db(transaction=True)
def test_evaluacion_y_simulacion_en_navegador(
    live_server, client, settings, crear_usuario, con_totp, monkeypatch, pytestconfig
):
    settings.DJANGO_VITE = {"default": {**settings.DJANGO_VITE["default"], "dev_mode": False}}
    monkeypatch.setattr(DjangoViteAssetLoader, "_instance", None)
    monkeypatch.delenv("CLAVE_DEMO", raising=False)
    call_command("cargar_caso", forzar=True, stdout=StringIO())
    dueno = con_totp(crear_usuario(rol=Rol.DUENO))
    cliente = Cliente.objects.get(codigo="CL-04")
    variante = Variante.objects.get(producto__codigo="C4-L", color="negro", largo_cm=100)
    pedido = Pedido.objects.create(
        numero=999,
        cliente=cliente,
        creado_por=dueno,
        canal=Canal.PRESENCIAL,
        fecha_solicitada=timezone.localdate() + timedelta(days=30),
    )
    LineaPedido.objects.create(pedido=pedido, variante=variante, cantidad=50, precio_neto=10000)
    client.force_login(dueno)
    nombre_cookie = settings.SESSION_COOKIE_NAME
    cookie = client.cookies[nombre_cookie].value
    url = f"{live_server.url}{reverse('ventas:detalle', args=[pedido.numero])}"
    fecha_cierre = (timezone.localdate() + timedelta(days=1)).isoformat()
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(channel=pytestconfig.getoption("--browser-channel"))
        page = browser.new_page()
        page.set_default_timeout(5000)
        page.context.add_cookies([{"name": nombre_cookie, "value": cookie, "url": live_server.url}])
        page.goto(url, wait_until="domcontentloaded")
        # Desde I12 el menú del dueño solo muestra su panel (D-60); la planificación se abre
        # por su dirección, con el mismo permiso que exige la vista.
        page.goto(f"{live_server.url}{reverse('planificacion:configurar')}")
        calendario = page.get_by_role("region", name="Calendario del taller")
        calendario.get_by_label("Fecha").fill(fecha_cierre)
        calendario.get_by_label("Minutos de jornada").fill("0")
        calendario.get_by_label("Motivo").fill("Mantención eléctrica")
        calendario.get_by_role("button", name="Guardar excepción").click()
        expect(calendario.get_by_text("0 min · Mantención eléctrica")).to_be_visible()
        page.goto(url, wait_until="domcontentloaded")
        # Isla React del evaluador: calcula sin guardar y muestra fecha, limitante y margen.
        evaluador = page.get_by_role("region", name="Evaluador de pedido")
        evaluador.get_by_role("button", name="Calcular evaluación").click()
        expect(evaluador.get_by_text("Entrega estimada")).to_be_visible()
        expect(evaluador.get_by_role("heading", name="Margen sobre materiales")).to_be_visible()
        expect(evaluador.get_by_role("button", name="Volver a calcular")).to_be_visible()
        expect(page.get_by_text("Aún sin evaluar")).to_be_visible()
        page.get_by_role("button", name="Evaluar fecha de entrega").click()
        expect(page.get_by_text("Factor limitante:", exact=False)).to_be_visible()
        expect(page.get_by_role("button", name="Aprobar y reservar")).to_be_visible()
        page.get_by_role("link", name="Comparar alternativas y margen").click()
        expect(page.get_by_role("heading", name="Margen estimado")).to_be_visible()
        page.get_by_role("link", name="Volver al pedido").click()
        # Isla React del simulador: calcula sin guardar en el mismo detalle del pedido.
        simulador = page.get_by_role("region", name="Simular como pedido urgente")
        simulador.get_by_role("button", name="Simular urgencia").click()
        expect(simulador.get_by_role("columnheader", name="Con urgencia")).to_be_visible()
        expect(simulador.get_by_role("button", name="Volver a simular")).to_be_visible()
        # La página del servidor sigue disponible como respaldo sin JavaScript.
        page.goto(f"{live_server.url}{reverse('ventas:simular', args=[999])}")
        expect(page.get_by_role("heading", name="Simular urgencia del pedido 999")).to_be_visible()
        expect(page.get_by_role("columnheader", name="Con urgencia")).to_be_visible()
        page.get_by_role("link", name="Volver al pedido 999").click()
        # Desde I16 la aprobación exige el visto bueno de Bodega (HU-104 a HU-111); esta prueba
        # recorre la excepción documentada, que exige motivo y queda en la bitácora.
        excepcion = page.get_by_label("Aprobar sin visto bueno de Bodega (excepción con motivo)")
        if excepcion.count():
            excepcion.check()
            page.get_by_label("Motivo si cambias la fecha", exact=False).fill(
                "Prueba de evaluación en navegador"
            )
        page.get_by_role("button", name="Aprobar y reservar").click()
        page.get_by_role("button", name="Registrar aceptación del cliente").click()
        page.get_by_role("link", name="Preparar orden de trabajo").click()
        page.get_by_label("Máximo de correas por lote").fill("30")
        page.get_by_role("button", name="Recalcular lotes").click()
        expect(page.get_by_role("cell", name="20", exact=True)).to_be_visible()
        page.get_by_role("button", name="Generar orden de trabajo").click()
        expect(page.get_by_role("heading", name="Lotes de producción")).to_be_visible()
        expect(page.get_by_role("cell", name="20", exact=True)).to_be_visible()
        with (
            page.context.expect_event(
                "response", predicate=lambda respuesta: respuesta.url.endswith("/etiqueta/")
            ) as descarga,
            page.expect_popup() as nueva_pestana,
        ):
            page.get_by_role("button", name="Etiqueta QR del lote 2").click()
        etiqueta = nueva_pestana.value
        respuesta = descarga.value
        assert respuesta.ok
        if respuesta.headers["content-type"].startswith("text/html"):
            expect(
                etiqueta.get_by_role("img", name="Código QR para identificar el lote")
            ).to_be_visible()
            assert etiqueta.get_by_role("img").evaluate(
                "(img) => img.complete && img.naturalWidth > 0"
            )
        else:
            assert respuesta.headers["content-type"] == "application/pdf"
        page.get_by_role("link", name="Plan de corte", exact=True).click()
        page.get_by_role("button", name="Calcular vista previa").click()
        expect(page.get_by_role("heading", name="Vista previa")).to_be_visible()
        page.get_by_role("button", name="Publicar plan de corte").click()
        expect(page.get_by_role("heading", name="Plan publicado")).to_be_visible()
        browser.close()
