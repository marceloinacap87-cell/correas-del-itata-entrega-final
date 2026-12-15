"""Aceptación de la cola de Taller con 50 cortes y una respuesta perdida."""

from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest
from playwright.sync_api import expect, sync_playwright

from apps.cuentas.models import Rol
from apps.planificacion.models import Estacion
from apps.produccion.models import Conflicto, EventoTaller, RegistroAvance
from apps.produccion.services import generar_orden
from apps.ventas.models import Canal, EstadoPedido, LineaPedido, Pedido


@pytest.mark.e2e
@pytest.mark.django_db(transaction=True)
def test_cincuenta_cortes_y_reenvio_sin_duplicados(
    live_server,
    client,
    settings,
    crear_usuario,
    empresa,
    variante,
    pytestconfig,
):
    dueno = crear_usuario(rol=Rol.DUENO)
    operario = crear_usuario(rol=Rol.OPERARIO)
    Estacion.objects.create(nombre="Corte", orden=1, responsable=operario)
    pedido = Pedido.objects.create(
        numero=998,
        cliente=empresa,
        creado_por=dueno,
        canal=Canal.PRESENCIAL,
        estado=EstadoPedido.CONFIRMADO,
    )
    LineaPedido.objects.create(pedido=pedido, variante=variante, cantidad=25, precio_neto=10000)
    orden = generar_orden(usuario=dueno, numero_pedido=pedido.numero, maximo=50, clave=uuid4())
    codigo = str(orden.lotes.get().codigo_qr)
    client.force_login(operario)
    nombre_cookie = settings.SESSION_COOKIE_NAME
    cookie = client.cookies[nombre_cookie].value
    url = f"{live_server.url}/static/dist/taller.html"
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(channel=pytestconfig.getoption("--browser-channel"))
        page = browser.new_page()
        page.set_default_timeout(7000)
        page.context.add_cookies([{"name": nombre_cookie, "value": cookie, "url": live_server.url}])
        page.goto(url, wait_until="domcontentloaded")
        expect(page.get_by_text("Taller conectado.")).to_be_visible()
        page.wait_for_function("navigator.serviceWorker.controller !== null")

        def perder_respuesta(ruta):
            respuesta = ruta.fetch()
            assert respuesta.ok
            ruta.abort()

        page.route("**/api/taller/sincronizar/", perder_respuesta, times=1)
        selector = page.get_by_label("Lotes guardados en este dispositivo")
        selector.select_option(codigo)
        for ciclo in range(50):
            page.context.set_offline(True)
            accion = "Registrar inicio" if ciclo % 2 == 0 else "Registrar término"
            page.get_by_label("Cantidad", exact=True).first.fill("1")
            page.get_by_role("button", name=accion).click()
            expect(page.get_by_text("1 pendientes de sincronizar.")).to_be_visible()
            if ciclo == 0:
                page.reload(wait_until="domcontentloaded")
                expect(page.get_by_text("1 pendientes de sincronizar.")).to_be_visible()
                selector.select_option(codigo)
            if ciclo == 0:
                with page.expect_event(
                    "requestfailed",
                    predicate=lambda solicitud: solicitud.url.endswith("/sincronizar/"),
                ):
                    page.context.set_offline(False)
                expect(
                    page.get_by_text("Sin conexión con el servidor.", exact=False)
                ).to_be_visible()
                expect(page.get_by_text("1 pendientes de sincronizar.")).to_be_visible()
                page.get_by_role("button", name="Sincronizar ahora").click()
            else:
                page.context.set_offline(False)
            expect(page.get_by_text("0 pendientes de sincronizar.")).to_be_visible()
        browser.close()
    assert RegistroAvance.objects.count() == 50
    assert EventoTaller.objects.count() == 50
    assert not Conflicto.objects.exists()


@pytest.mark.e2e
@pytest.mark.django_db(transaction=True)
def test_dos_dispositivos_sincronizan_doscientos_eventos_cada_uno(
    live_server,
    client,
    settings,
    crear_usuario,
    empresa,
    variante,
    pytestconfig,
):
    dueno = crear_usuario(rol=Rol.DUENO)
    operario = crear_usuario(rol=Rol.OPERARIO)
    estacion = Estacion.objects.create(nombre="Corte", orden=1, responsable=operario)
    pedido = Pedido.objects.create(
        numero=999,
        cliente=empresa,
        creado_por=dueno,
        canal=Canal.PRESENCIAL,
        estado=EstadoPedido.CONFIRMADO,
    )
    LineaPedido.objects.create(pedido=pedido, variante=variante, cantidad=200, precio_neto=10000)
    orden = generar_orden(usuario=dueno, numero_pedido=pedido.numero, maximo=50, clave=uuid4())
    lotes = list(orden.lotes.order_by("pk"))
    client.force_login(operario)
    nombre_cookie = settings.SESSION_COOKIE_NAME
    cookie = client.cookies[nombre_cookie].value
    url = f"{live_server.url}/static/dist/taller.html"
    claves = set()
    paginas = []
    instante = datetime.now(UTC) - timedelta(minutes=10)

    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(channel=pytestconfig.getoption("--browser-channel"))
        for lotes_dispositivo in (lotes[:2], lotes[2:]):
            page = browser.new_page()
            paginas.append(page)
            page.context.add_cookies(
                [{"name": nombre_cookie, "value": cookie, "url": live_server.url}]
            )
            page.goto(url, wait_until="domcontentloaded")
            expect(page.get_by_text("Taller conectado.")).to_be_visible()
            page.wait_for_function("navigator.serviceWorker.controller !== null")
            page.context.set_offline(True)
            filas = []
            for lote in lotes_dispositivo:
                for _ in range(50):
                    for tipo in ("inicio", "termino"):
                        instante += timedelta(seconds=1)
                        clave = str(uuid4())
                        claves.add(clave)
                        filas.append(
                            {
                                "usuario": operario.pk,
                                "evento": {
                                    "clave": clave,
                                    "codigo": str(lote.codigo_qr),
                                    "estacion": estacion.pk,
                                    "cantidad": 1,
                                    "tipo": tipo,
                                    "ts_dispositivo": instante.isoformat(),
                                },
                            }
                        )
            assert len(filas) == 200
            # Cargar IndexedDB reproduce el atraso sin usar cientos de clics para prepararlo.
            page.evaluate(
                """filas => new Promise((resolve, reject) => {
                  const apertura = indexedDB.open("correas-taller");
                  apertura.onerror = () => reject(apertura.error);
                  apertura.onsuccess = () => {
                    const db = apertura.result;
                    const tx = db.transaction("cola", "readwrite");
                    tx.oncomplete = () => { db.close(); resolve(); };
                    tx.onabort = () => { db.close(); reject(tx.error); };
                    for (const fila of filas) tx.objectStore("cola").add(fila);
                  };
                })""",
                filas,
            )
            page.reload(wait_until="domcontentloaded")
            expect(page.get_by_text("200 pendientes de sincronizar.")).to_be_visible()

        for page in paginas:
            peticiones = []
            page.on(
                "request",
                lambda solicitud, peticiones=peticiones: (
                    peticiones.append(len(solicitud.post_data_json["eventos"]))
                    if solicitud.url.endswith("/sincronizar/")
                    else None
                ),
            )
            page.context.set_offline(False)
            expect(page.get_by_text("0 pendientes de sincronizar.", exact=True)).to_be_visible(
                timeout=30000
            )
            assert peticiones == [50, 50, 50, 50]
            page.context.close()
        browser.close()

    assert RegistroAvance.objects.count() == 400
    assert {
        str(clave) for clave in EventoTaller.objects.values_list("clave_cliente", flat=True)
    } == claves
    assert not Conflicto.objects.exists()
