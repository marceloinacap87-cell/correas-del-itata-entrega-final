"""HU-111 (T16.14): E2E del flujo integrado de punta a punta y revisión visual por perfil."""

from datetime import timedelta
from decimal import Decimal
from pathlib import Path

import pytest
from django.test import Client
from django.urls import reverse
from django.utils import timezone
from playwright.sync_api import Page, expect, sync_playwright

from apps.catalogo.models import LineaLista, ListaMateriales, Material, TipoMaterial, Unidad
from apps.cuentas.models import Bitacora, Rol, Usuario
from apps.cuentas.roles import asignar_rol
from apps.facturacion.models import DocumentoTributario, EstadoDocumento, TipoDocumento
from apps.planificacion.models import Estacion, ParametrosPlanificacion, TiempoEstandar
from apps.ventas.models import Canal, EstadoPedido, LineaPedido, Pedido

pytestmark = [pytest.mark.e2e, pytest.mark.django_db(transaction=True)]


def _preparar_escenario_flujo(
    *,
    crear_usuario,
    empresa,
    variante,
    numero_pedido: int,
    multi_rol: bool,
) -> dict[str, Usuario]:
    """Prepara las estaciones, la lista de materiales con stock y el pedido de 100 correas."""
    dueno = crear_usuario(rol=Rol.DUENO, nombre="Rodrigo Sepúlveda", is_staff=True)
    if multi_rol:
        actor = crear_usuario(rol=Rol.JEFE_COMERCIAL, nombre="Camila Multiárea")
        actor.set_password("clave-flujo-e2e")
        actor.save(update_fields=["password"])
        for rol_extra in (
            Rol.JEFE_BODEGA,
            Rol.DUENO,
            Rol.JEFE_PRODUCCION,
            Rol.OPERARIO,
            Rol.FINANZAS,
        ):
            asignar_rol(dueno, actor, rol_extra, f"Rol {rol_extra} para prueba multi-rol")
        usuarios = {
            Rol.JEFE_COMERCIAL: actor,
            Rol.JEFE_BODEGA: actor,
            Rol.DUENO: actor,
            Rol.JEFE_PRODUCCION: actor,
            Rol.OPERARIO: actor,
            Rol.FINANZAS: actor,
        }
    else:
        usuarios = {
            Rol.JEFE_COMERCIAL: crear_usuario(
                rol=Rol.JEFE_COMERCIAL, nombre="Comercial de demostración"
            ),
            Rol.JEFE_BODEGA: crear_usuario(rol=Rol.JEFE_BODEGA, nombre="Bodega de demostración"),
            Rol.DUENO: dueno,
            Rol.JEFE_PRODUCCION: crear_usuario(
                rol=Rol.JEFE_PRODUCCION, nombre="Producción de demostración"
            ),
            Rol.OPERARIO: crear_usuario(rol=Rol.OPERARIO, nombre="Luis Fuentes"),
            Rol.FINANZAS: crear_usuario(rol=Rol.FINANZAS, nombre="Finanzas de demostración"),
        }

    # Un lote máximo de 100 correas para que el pedido de 100 correas genere 1 lote de 100.
    parametros = ParametrosPlanificacion.vigentes()
    parametros.lote_max = 100
    parametros.save(update_fields=["lote_max"])

    hoy = timezone.localdate()
    estacion = Estacion.objects.create(
        nombre="Corte y Terminación",
        orden=1,
        responsable=usuarios[Rol.OPERARIO],
        activa=True,
    )
    TiempoEstandar.objects.create(
        estacion=estacion,
        producto=variante.producto,
        minutos_100u=Decimal("40"),
        preparacion_min=Decimal("10"),
        vigente_desde=hoy - timedelta(days=30),
    )

    cuero = Material.objects.create(
        codigo=f"CUE-E2E-{numero_pedido}",
        nombre="Cuero negro de prueba",
        tipo=TipoMaterial.CUERO,
        unidad=Unidad.PIEL,
        stock_fisico=Decimal("30"),
    )
    hebilla = Material.objects.create(
        codigo=f"HEB-E2E-{numero_pedido}",
        nombre="Hebilla estándar de prueba",
        tipo=TipoMaterial.HEBILLA,
        unidad=Unidad.UNIDAD,
        stock_fisico=Decimal("500"),
    )
    lista = ListaMateriales.objects.create(
        variante=variante,
        version=1,
        vigente_desde=hoy - timedelta(days=30),
        activa=True,
        motivo="Lista para prueba E2E del flujo integrado",
    )
    LineaLista.objects.create(
        lista=lista, material=cuero, cantidad=Decimal("0.04"), holgura_pct=Decimal("5")
    )
    LineaLista.objects.create(
        lista=lista, material=hebilla, cantidad=Decimal("1"), holgura_pct=Decimal("0")
    )

    empresa.codigo = "CL-01"
    empresa.rut = "76086428-5"
    empresa.razon_social = "Cadena de vestuario Concepción"
    empresa.giro = "Cadena de vestuario"
    empresa.direccion = "Barros Arana 100"
    empresa.ciudad = "Concepción"
    empresa.save()

    pedido = Pedido.objects.create(
        numero=numero_pedido,
        cliente=empresa,
        canal=Canal.PORTAL,
        estado=EstadoPedido.PENDIENTE_REVISION,
        fecha_solicitada=hoy + timedelta(days=10),
        creado_por=usuarios[Rol.JEFE_COMERCIAL],
    )
    LineaPedido.objects.create(
        pedido=pedido,
        variante=variante,
        cantidad=100,
        precio_neto=Decimal("10000"),
    )
    return usuarios


def _cookies_de_sesion(
    live_server_url: str, settings, usuarios: dict[str, Usuario]
) -> dict[str, dict[str, str]]:
    """Crea las sesiones HTTP antes de iniciar el bucle de eventos de Playwright."""
    cookies: dict[str, dict[str, str]] = {}
    for rol, usuario in usuarios.items():
        cliente = Client()
        cliente.force_login(usuario)
        cookies[rol] = {
            "name": settings.SESSION_COOKIE_NAME,
            "value": cliente.cookies[settings.SESSION_COOKIE_NAME].value,
            "url": live_server_url,
        }
    return cookies


def _iniciar_sesion(page: Page, cookie: dict[str, str]) -> None:
    """Inyecta la cookie de sesión en el contexto actual del navegador."""
    page.context.clear_cookies()
    page.context.add_cookies([cookie])


def _cambiar_rol_en_encabezado(page: Page, rol: str) -> None:
    """Cambia el rol activo usando el selector del encabezado (CA-111.3)."""
    page.locator(f'.barra-dueno li[data-rol="{rol}"] button').click()
    expect(page.locator("body")).to_have_attribute("data-rol", rol)


def _recorrer_ocho_etapas_en_navegador(
    *,
    page: Page,
    live_server_url: str,
    cookies: dict[str, dict[str, str]],
    numero_pedido: int,
    multi_rol: bool,
    actor_multirrol: Usuario | None = None,
    directorio_capturas: Path | None = None,
) -> None:
    """Ejecuta en el navegador las 8 etapas del pedido de 100 correas hasta la trazabilidad."""
    if multi_rol and actor_multirrol is not None:
        page.goto(live_server_url + reverse("ingreso_trabajadores"))
        page.locator('input[name="login"]').fill(actor_multirrol.correo)
        page.locator('input[name="password"]').fill("clave-flujo-e2e")
        page.locator('form:has(input[name="password"]) button[type="submit"]').click()
        expect(page.locator("body")).to_have_attribute("data-rol", Rol.JEFE_COMERCIAL)

    def activar_rol(rol: str) -> None:
        if multi_rol:
            page.goto(live_server_url + reverse("flujo:por_atender"))
            if page.locator("body").get_attribute("data-rol") != rol:
                _cambiar_rol_en_encabezado(page, rol)
        else:
            _iniciar_sesion(page, cookies[rol])

    def comprobar_panel(etapa: str) -> None:
        page.goto(live_server_url + reverse("inicio"))
        panel = page.locator("[data-traspasos-url]")
        tarjeta = panel.locator(f'[data-traspaso="{etapa}"]').filter(
            has_text=f"Pedido N° {numero_pedido}"
        )
        expect(tarjeta).to_be_visible()

    # Etapa 1 — Comercial evalúa el pedido de 100 correas.
    activar_rol(Rol.JEFE_COMERCIAL)
    comprobar_panel("evaluacion")
    page.goto(live_server_url + reverse("flujo:por_atender"))
    expect(page.get_by_role("heading", name="Por atender")).to_be_visible()
    if directorio_capturas is not None:
        page.screenshot(
            path=str(directorio_capturas / "01-bandeja-comercial-evaluacion.png"),
            full_page=True,
        )
    page.goto(live_server_url + reverse("ventas:detalle", args=[numero_pedido]))
    page.get_by_role("button", name="Evaluar fecha de entrega").click()
    expect(page.locator('[data-etapa-actual="materiales"]')).to_be_visible()

    # Etapa 2 — Bodega revisa materiales en su bandeja y da el visto bueno en disponibilidad.
    activar_rol(Rol.JEFE_BODEGA)
    comprobar_panel("materiales")
    page.goto(live_server_url + reverse("flujo:por_atender"))
    expect(page.get_by_text(f"Pedido N° {numero_pedido}")).to_be_visible()
    if directorio_capturas is not None:
        page.screenshot(
            path=str(directorio_capturas / "02-bandeja-bodega-materiales.png"),
            full_page=True,
        )
    page.goto(live_server_url + reverse("disponibilidad_materiales"))
    page.locator(f"#resultado-{numero_pedido}").select_option("visto_bueno")
    page.locator(f"#motivo-revision-{numero_pedido}").fill(
        "Stock verificado en bodega para 100 correas"
    )
    page.get_by_role("button", name=f"Registrar revisión del pedido N° {numero_pedido}").click()
    expect(page.get_by_text("Visto bueno vigente")).to_be_visible()

    # Etapa 3 — Dueño aprueba la propuesta (reserva materiales) y registra confirmación del cliente.
    activar_rol(Rol.DUENO)
    comprobar_panel("aprobacion")
    page.goto(live_server_url + reverse("flujo:por_atender"))
    expect(page.get_by_text(f"Pedido N° {numero_pedido}")).to_be_visible()
    if directorio_capturas is not None:
        page.screenshot(
            path=str(directorio_capturas / "03-bandeja-dueno-aprobacion.png"),
            full_page=True,
        )
    page.goto(live_server_url + reverse("ventas:detalle", args=[numero_pedido]))
    page.get_by_role("button", name="Aprobar y reservar").click()
    expect(page.get_by_role("button", name="Registrar aceptación del cliente")).to_be_visible()
    page.get_by_role("button", name="Registrar aceptación del cliente").click()
    expect(page.locator('[data-etapa-actual="orden"]')).to_be_visible()

    # Etapa 4 — Producción recibe el pedido en su bandeja y genera la orden de trabajo.
    activar_rol(Rol.JEFE_PRODUCCION)
    comprobar_panel("orden")
    page.goto(live_server_url + reverse("flujo:por_atender"))
    expect(page.get_by_text(f"Pedido N° {numero_pedido}")).to_be_visible()
    if directorio_capturas is not None:
        page.screenshot(
            path=str(directorio_capturas / "04-bandeja-produccion-orden.png"),
            full_page=True,
        )
    page.goto(live_server_url + reverse("produccion:preparar", args=[numero_pedido]))
    page.get_by_role("button", name="Generar orden de trabajo").click()
    expect(page.get_by_role("heading", name="Lotes de producción")).to_be_visible()

    # Etapa 5 — Operario registra inicio y término de las 100 correas en el taller.
    activar_rol(Rol.OPERARIO)
    page.goto(live_server_url + reverse("inicio"))
    expect(
        page.locator("[data-traspasos-url] li").filter(has_text=f"Pedido N° {numero_pedido}")
    ).to_be_visible()
    page.goto(live_server_url + reverse("flujo:por_atender"))
    expect(page.get_by_text("Lote 1")).to_be_visible()
    if directorio_capturas is not None:
        page.screenshot(
            path=str(directorio_capturas / "05-bandeja-operario-fabricacion.png"),
            full_page=True,
        )
    page.get_by_role("link", name="Registrar avance").first.click()
    page.locator('form:has(button:text-is("Registrar inicio")) input[name="cantidad"]').fill("100")
    page.get_by_role("button", name="Registrar inicio").click()
    page.locator('form:has(button:text-is("Registrar término")) input[name="cantidad"]').fill("100")
    page.get_by_role("button", name="Registrar término").click()
    expect(page.get_by_text("Estación completada.")).to_be_visible()

    # Etapa 6 — Bodega recibe 98 correas conformes y 2 con defecto (CA-111.2 / Gherkin spec.md §7).
    activar_rol(Rol.JEFE_BODEGA)
    comprobar_panel("recepcion")
    page.goto(live_server_url + reverse("flujo:por_atender"))
    expect(page.locator("#contenido").get_by_text("Recepción de terminados")).to_be_visible()
    if directorio_capturas is not None:
        page.screenshot(
            path=str(directorio_capturas / "06-bandeja-bodega-recepcion.png"),
            full_page=True,
        )
    page.goto(live_server_url + reverse("recepciones_bodega"))
    articulo = page.locator("article[data-lote-por-recibir]").first
    expect(articulo).to_be_visible()
    lote_id = articulo.get_attribute("data-lote-por-recibir")
    assert lote_id is not None
    page.locator(f"#conformes-{lote_id}").fill("98")
    page.locator(f"#diferencia-{lote_id}").fill("2")
    page.locator(f"#motivo-dif-{lote_id}").select_option("defecto")
    page.locator(f"#motivo-{lote_id}").fill("Costura descentrada en 2 correas")
    articulo.locator('button[type="submit"]').click()
    expect(page.get_by_text("Costura descentrada en 2 correas")).to_be_visible()

    # Etapa 7 — Comercial verifica tope de 98 correas, despacha 98 y confirma entrega.
    activar_rol(Rol.JEFE_COMERCIAL)
    comprobar_panel("entrega")
    page.goto(live_server_url + reverse("flujo:por_atender"))
    expect(page.get_by_text("Despacho o confirmación de entrega pendiente")).to_be_visible()
    if directorio_capturas is not None:
        page.screenshot(
            path=str(directorio_capturas / "07-bandeja-comercial-despacho.png"),
            full_page=True,
        )
    page.goto(live_server_url + reverse("ventas:despachos", args=[numero_pedido]))
    expect(page.get_by_text("98 recibidas conformes en bodega")).to_be_visible()
    campo_lote = page.locator(f'input[name="lote_{lote_id}"]')
    # CA-106.4 y Gherkin spec.md §7: no se pueden despachar más de 98 correas de ese pedido.
    campo_lote.fill("99")
    page.locator('select[name="medio"]').select_option("ruta_propia")
    page.locator('input[name="bultos"]').fill("2")
    page.locator('input[name="guia"]').fill(f"G-{numero_pedido}")
    page.get_by_role("button", name="Registrar despacho").click()
    expect(page.get_by_text("98 correas recibidas conformes disponibles")).to_be_visible()

    campo_lote = page.locator(f'input[name="lote_{lote_id}"]')
    campo_lote.fill("98")
    page.locator('select[name="medio"]').select_option("ruta_propia")
    page.locator('input[name="bultos"]').fill("2")
    page.locator('input[name="guia"]').fill(f"G-{numero_pedido}")
    page.get_by_role("button", name="Registrar despacho").click()
    page.get_by_role("button", name="Confirmar entrega").click()
    expect(page.get_by_text("98 entregadas")).to_be_visible()

    # Etapa 8 — Finanzas verifica recepción de bodega y entrega, y solicita factura (DTE falso).
    activar_rol(Rol.FINANZAS)
    comprobar_panel("facturacion")
    page.goto(live_server_url + reverse("flujo:por_atender"))
    expect(page.get_by_text(f"Pedido N° {numero_pedido}")).to_be_visible()
    if directorio_capturas is not None:
        page.screenshot(
            path=str(directorio_capturas / "08-bandeja-finanzas-facturacion.png"),
            full_page=True,
        )
    page.goto(live_server_url + reverse("ventas:documentos", args=[numero_pedido]))
    expect(page.get_by_text("Recepción de bodega")).to_be_visible()
    expect(page.get_by_text("Recepción en bodega confirmada por")).to_be_visible()
    expect(page.get_by_text("$980.000")).to_be_visible()
    page.get_by_role("button", name="Emitir factura").click()
    expect(page.get_by_text("Simulación")).to_be_visible()

    # Línea de tiempo final (HU-109, CA-111.2 y CA-111.3).
    page.goto(live_server_url + reverse("ventas:trazabilidad", args=[numero_pedido]))
    expect(
        page.get_by_role("heading", name=f"Trazabilidad · Pedido N° {numero_pedido}")
    ).to_be_visible()
    for clave_hito in (
        "registro",
        "evaluacion",
        "visto_bueno",
        "aprobacion",
        "confirmacion",
        "ordenes",
        "avances",
        "recepcion",
        "despachos",
        "entrega",
        "documentos",
    ):
        fila = page.locator(f'tr[data-hito="{clave_hito}"]')
        expect(fila).to_be_visible()
        expect(fila).to_contain_text("Completado")

    if directorio_capturas is not None:
        for ancho, alto in ((390, 844), (800, 1280), (1280, 900)):
            page.set_viewport_size({"width": ancho, "height": alto})
            page.goto(live_server_url + reverse("ventas:trazabilidad", args=[numero_pedido]))
            assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth"), (
                f"Desbordamiento horizontal en trazabilidad a {ancho}px"
            )
            page.screenshot(
                path=str(directorio_capturas / f"09-trazabilidad-{ancho}.png"),
                full_page=True,
            )
        activar_rol(Rol.DUENO)
        page.set_viewport_size({"width": 1280, "height": 900})
        page.goto(live_server_url + reverse("flujo:tablero"))
        expect(
            page.get_by_role("heading", name="Tablero del flujo entre secciones")
        ).to_be_visible()
        page.screenshot(
            path=str(directorio_capturas / "10-tablero-flujo-1280.png"),
            full_page=True,
        )


def test_flujo_integrado_con_un_usuario_por_seccion(
    live_server, settings, crear_usuario, empresa, variante, pytestconfig
):
    """CA-111.2 y CA-111.5: 100 correas recorren las 8 etapas con un usuario por sección."""
    settings.ES_DEMO_LOCAL = True
    settings.DEMO_ACCESO_DIRECTO = True
    settings.OPENFACTURA_MODO = "falso"
    settings.OPENFACTURA_SIMULACION_HABILITADA = True

    salida = Path(settings.BASE_DIR) / "evidencia" / "i16"
    salida.mkdir(parents=True, exist_ok=True)

    numero_pedido = 1601
    usuarios = _preparar_escenario_flujo(
        crear_usuario=crear_usuario,
        empresa=empresa,
        variante=variante,
        numero_pedido=numero_pedido,
        multi_rol=False,
    )
    cookies = _cookies_de_sesion(live_server.url, settings, usuarios)

    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(channel=pytestconfig.getoption("--browser-channel"))
        page = browser.new_page(viewport={"width": 1280, "height": 900})
        page.set_default_timeout(10000)
        page.set_default_navigation_timeout(10000)
        _recorrer_ocho_etapas_en_navegador(
            page=page,
            live_server_url=live_server.url,
            cookies=cookies,
            numero_pedido=numero_pedido,
            multi_rol=False,
            directorio_capturas=salida,
        )
        browser.close()

    doc = DocumentoTributario.objects.get(
        despacho__pedido__numero=numero_pedido, tipo=TipoDocumento.FACTURA
    )
    assert doc.estado == EstadoDocumento.EMITIDO
    assert doc.ambiente == "falso"


def test_flujo_integrado_con_una_cuenta_multirrol_cambiando_rol_activo(
    live_server, settings, crear_usuario, empresa, variante, pytestconfig
):
    """CA-111.3 y CA-108.4: una cuenta con varios roles recorre el flujo cambiando rol activo."""
    settings.ES_DEMO_LOCAL = True
    settings.DEMO_ACCESO_DIRECTO = True
    settings.OPENFACTURA_MODO = "falso"
    settings.OPENFACTURA_SIMULACION_HABILITADA = True

    numero_pedido = 1602
    usuarios = _preparar_escenario_flujo(
        crear_usuario=crear_usuario,
        empresa=empresa,
        variante=variante,
        numero_pedido=numero_pedido,
        multi_rol=True,
    )
    actor = usuarios[Rol.JEFE_COMERCIAL]

    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(channel=pytestconfig.getoption("--browser-channel"))
        page = browser.new_page(viewport={"width": 1280, "height": 900})
        page.set_default_timeout(10000)
        page.set_default_navigation_timeout(10000)
        _recorrer_ocho_etapas_en_navegador(
            page=page,
            live_server_url=live_server.url,
            cookies={},
            numero_pedido=numero_pedido,
            multi_rol=True,
            actor_multirrol=actor,
            directorio_capturas=None,
        )
        # En la línea de tiempo, la misma persona figura con el rol activo de cada etapa.
        texto_tabla = page.locator("table.tabla").inner_text()
        for etiqueta_rol in (
            Rol.JEFE_COMERCIAL.label,
            Rol.JEFE_BODEGA.label,
            Rol.DUENO.label,
            Rol.JEFE_PRODUCCION.label,
            Rol.FINANZAS.label,
        ):
            assert etiqueta_rol in texto_tabla, etiqueta_rol
        browser.close()

    roles_registrados = set(
        Bitacora.objects.filter(usuario=actor)
        .exclude(accion="cambiar_rol_activo")
        .values_list("rol", flat=True)
    )
    assert {
        Rol.JEFE_COMERCIAL,
        Rol.JEFE_BODEGA,
        Rol.DUENO,
        Rol.JEFE_PRODUCCION,
        Rol.OPERARIO,
        Rol.FINANZAS,
    } <= roles_registrados
