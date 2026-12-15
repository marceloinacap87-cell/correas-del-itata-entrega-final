"""Recorrido del carro público y la compra con cuenta de cliente en un ancho de teléfono."""

import pytest
from allauth.account.models import EmailAddress
from django.urls import reverse
from django.utils import timezone
from django_vite.core.asset_loader import DjangoViteAssetLoader
from playwright.sync_api import expect, sync_playwright

from apps.catalogo.models import (
    LineaLista,
    ListaMateriales,
    Material,
    ModoVenta,
    TipoMaterial,
    Unidad,
)
from apps.cuentas.models import Rol, Usuario
from apps.planificacion.models import Estacion, TiempoEstandar
from tests.conftest import CLAVE


@pytest.mark.e2e
@pytest.mark.django_db(transaction=True)
def test_armar_carro_en_telefono(
    live_server, variante, pytestconfig, tmp_path, settings, monkeypatch
):
    settings.DJANGO_VITE = {"default": {**settings.DJANGO_VITE["default"], "dev_mode": False}}
    monkeypatch.setattr(DjangoViteAssetLoader, "_instance", None)
    cuero = Material.objects.create(
        codigo="CU-WEB",
        nombre="Cuero",
        tipo=TipoMaterial.CUERO,
        unidad=Unidad.PIEL,
        stock_fisico=10,
    )
    receta = ListaMateriales.objects.create(
        variante=variante, version=1, vigente_desde=timezone.localdate()
    )
    LineaLista.objects.create(lista=receta, material=cuero, cantidad=1)
    # HU-62: la compra solo ofrece productos publicados y programables.
    producto = variante.producto
    producto.variantes.exclude(pk=variante.pk).update(activa=False)
    estacion = Estacion.objects.create(nombre="Corte de prueba", orden=1)
    TiempoEstandar.objects.create(
        estacion=estacion,
        producto=producto,
        vigente_desde=timezone.localdate(),
        minutos_100u=30,
    )
    producto.publicado_web = True
    producto.modo_venta = ModoVenta.EN_LINEA
    producto.save(update_fields=["publicado_web", "modo_venta"])
    cuenta = Usuario.objects.create_user(
        correo="ana@example.test", password=CLAVE, nombre="Ana Compradora", rol=Rol.CONSUMIDOR
    )
    EmailAddress.objects.create(user=cuenta, email=cuenta.correo, verified=True, primary=True)
    with sync_playwright() as playwright:
        navegador = playwright.chromium.launch(channel=pytestconfig.getoption("--browser-channel"))
        pagina = navegador.new_page(viewport={"width": 390, "height": 844})
        pagina.goto(f"{live_server.url}{reverse('tienda:inicio')}")
        pagina.get_by_label("Modelo, color y largo").select_option(str(variante.pk))
        pagina.get_by_role("button", name="Agregar al carro").click()
        expect(pagina.get_by_role("heading", name="Tu carro")).to_be_visible()
        resumen = pagina.get_by_role("complementary", name="Resumen del carro")
        expect(resumen.get_by_text("$15.000")).to_be_visible()
        expect(resumen.get_by_text("Fecha estimada")).to_be_visible()
        expect(pagina.locator(".carro-disposicion")).to_have_css("display", "grid")
        assert pagina.evaluate("document.documentElement.scrollWidth") == 390
        pagina.screenshot(path=tmp_path / "tienda-movil.png", full_page=True)
        pagina.get_by_role("spinbutton", name="Cantidad de").fill("2")
        pagina.get_by_role("button", name="Actualizar").click()
        expect(resumen.get_by_text("$30.000")).to_be_visible()
        pagina.get_by_role("link", name="Continuar con el encargo").click()
        # HU-73: pagar exige ingresar; el carro se conserva.
        expect(pagina.get_by_role("heading", name="Ingresar")).to_be_visible()
        pagina.locator("input[name=login]").fill(cuenta.correo)
        pagina.locator("input[name=password]").fill(CLAVE)
        pagina.get_by_role("button", name="Ingresar", exact=True).click()
        expect(pagina.get_by_role("heading", name="Completa tu encargo")).to_be_visible()
        resumen_compra = pagina.get_by_role("complementary", name="Resumen de compra")
        expect(resumen_compra.get_by_text("$30.000")).to_be_visible()
        pagina.get_by_label("Nombre completo").fill("Ana Compradora")
        pagina.get_by_label("Teléfono").fill("912345678")
        pagina.get_by_label("Dirección de entrega").fill("Calle Uno 123")
        pagina.get_by_label("Ciudad o comuna").fill("Chillán")
        pagina.get_by_role("button", name="Preparar pago").click()
        expect(pagina.get_by_text("Monto a pagar $15.000")).to_be_visible()
        pagina.get_by_role("button", name="Simular aprobación").click()
        expect(pagina.get_by_role("heading", name="Encargo confirmado")).to_be_visible()
        pagina.get_by_role("link", name="Volver a la tienda").click()
        expect(pagina.get_by_text("Tu carro está vacío.")).to_be_visible()
        navegador.close()
