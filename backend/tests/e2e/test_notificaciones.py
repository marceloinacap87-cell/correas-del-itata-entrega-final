"""HU-81 en navegador con base desechable: roles, lectura y anchos reales."""

from datetime import date
from pathlib import Path
from uuid import uuid4

import pytest
from django.urls import reverse
from playwright.sync_api import expect, sync_playwright

from apps.cuentas.models import Rol
from apps.notificaciones.services import emitir
from apps.ventas.models import Canal, Pedido


@pytest.mark.e2e
@pytest.mark.django_db(transaction=True)
@pytest.mark.parametrize(
    "rol,ancho,alto",
    [
        (Rol.DUENO, 390, 844),
        (Rol.JEFE_BODEGA, 1280, 900),
        (Rol.OPERARIO, 800, 1280),
        (Rol.CLIENTE_EMPRESA, 390, 844),
    ],
)
def test_centro_por_rol(
    live_server,
    client,
    settings,
    crear_usuario,
    con_totp,
    empresa,
    variante,
    pytestconfig,
    rol,
    ancho,
    alto,
):
    usuario = crear_usuario(rol=rol, **({"cliente": empresa} if rol == Rol.CLIENTE_EMPRESA else {}))
    if rol == Rol.DUENO:
        con_totp(usuario)
    pedido = Pedido.objects.create(numero=981, cliente=empresa, canal=Canal.PORTAL)
    if rol == Rol.OPERARIO:
        from apps.planificacion.models import Estacion, TiempoEstandar
        from apps.produccion.models import Lote, OrdenTrabajo
        from apps.ventas.models import LineaPedido

        linea = LineaPedido.objects.create(
            pedido=pedido, variante=variante, cantidad=10, precio_neto=1000
        )
        orden = OrdenTrabajo.objects.create(
            numero=981, pedido=pedido, creada_por=usuario, clave_operacion=uuid4()
        )
        lote = Lote.objects.create(orden=orden, linea_pedido=linea, posicion=1, cantidad=10)
        estacion = Estacion.objects.create(nombre="Corte", orden=1, responsable=usuario)
        TiempoEstandar.objects.create(
            estacion=estacion,
            producto=variante.producto,
            minutos_100u=30,
            vigente_desde=date(2026, 1, 1),
        )
        emitir(clave="lote-browser", tipo="lote_asignado", lote=lote)
        titulo = "Trabajo disponible en el taller"
    else:
        emitir(clave="pedido-browser", tipo="pedido_recibido", pedido=pedido)
        from django.utils import timezone

        from apps.catalogo.models import Material
        from apps.compras.models import AlertaAbastecimiento
        from apps.notificaciones.eventos import alerta_material

        material = Material.objects.create(
            codigo="CU-BROWSER", nombre="Cuero café", tipo="cuero", unidad="piel", stock_fisico=0
        )
        alerta = AlertaAbastecimiento.objects.create(
            material=material, punto_reorden=10, fecha_quiebre=timezone.localdate()
        )
        alerta_material(alerta)
        titulo = "Material en riesgo" if rol == Rol.JEFE_BODEGA else "Solicitud recibida"
    client.force_login(usuario)
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(channel=pytestconfig.getoption("--browser-channel"))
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
        page.goto(live_server.url + reverse("notificaciones:centro"))
        expect(page.get_by_role("heading", name="Centro de notificaciones")).to_be_visible()
        expect(page.get_by_role("link", name=titulo, exact=True)).to_be_visible()
        if rol == Rol.CLIENTE_EMPRESA:
            expect(
                page.get_by_role("link", name="Material insuficiente para un pedido")
            ).to_have_count(0)
            expect(page.locator("[data-notificaciones]")).to_have_count(0)
        else:
            expect(page.locator("[data-contador]")).not_to_have_text("…")
        if rol in (Rol.DUENO, Rol.JEFE_BODEGA):
            expect(page.locator("[data-urgentes]")).to_be_visible()
            expect(page.get_by_role("link", name="Material en riesgo", exact=True)).to_be_visible()
        assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth")
        salida = Path(settings.BASE_DIR) / "evidencia" / "hu81"
        salida.mkdir(parents=True, exist_ok=True)
        page.screenshot(path=str(salida / f"centro-{rol}-{ancho}.png"), full_page=True)
        page.get_by_role("link", name=titulo, exact=True).click()
        page.get_by_role("button", name="Marcar como leída", exact=True).click()
        expect(page.get_by_text("Notificación actualizada.", exact=True)).to_be_visible()
        assert not errores
        browser.close()
