"""Matriz parametrizada de permisos por rol activo (HU-90, CA-90.2 a CA-90.6)."""

from datetime import date, timedelta
from decimal import Decimal
from uuid import uuid4

import pytest
from django.test import RequestFactory
from django.urls import reverse
from django.utils import timezone

from apps.catalogo.models import (
    CanalPrecio,
    Material,
    PrecioCliente,
    TipoMaterial,
    Unidad,
)
from apps.compras.models import (
    EvaluacionAbastecimiento,
    LineaCompra,
    OrdenCompra,
    Proveedor,
)
from apps.cuentas.models import (
    ROLES_CON_SEGUNDO_FACTOR,
    EstadoSolicitud,
    Region,
    Rol,
    SolicitudMayorista,
)
from apps.cuentas.roles import asignar_rol
from apps.inventario.models import MovimientoInventario, TipoMovimiento
from apps.notificaciones.models import Aviso
from apps.notificaciones.views import enlace as enlace_notificacion
from apps.planificacion.models import Calendario, Estacion
from apps.privacidad.models import Solicitud as SolicitudPrivacidad
from apps.produccion.models import Lote, OrdenTrabajo
from apps.sitio.menu import menu_trabajador
from apps.sitio.models import HitoHistoria, PreguntaFrecuente
from apps.ventas.models import (
    Canal,
    Despacho,
    EstadoDespacho,
    LineaPedido,
    MedioDespacho,
    Pedido,
)

from .matriz_roles import (
    BODEGA,
    COMERCIAL,
    DUENO,
    FINANZAS,
    GESTION,
    MATRIZ_API,
    MATRIZ_PEDIDO_GET,
    MATRIZ_PEDIDO_POST,
    MATRIZ_RUTAS,
    PRODUCCION,
    TALLER,
)

pytestmark = pytest.mark.django_db


def _ingresar(client, crear_usuario, con_totp, empresa, rol):
    usuario = crear_usuario(
        rol=rol,
        cliente=empresa if rol == Rol.CLIENTE_EMPRESA else None,
        is_staff=rol == Rol.DUENO,
    )
    if rol in ROLES_CON_SEGUNDO_FACTOR:
        con_totp(usuario)
    client.force_login(usuario)
    return usuario


@pytest.fixture
def recursos(crear_usuario, con_totp, empresa, variante):
    """Conjunto mínimo de recursos reales para probar rutas parametrizadas."""
    dueno = con_totp(crear_usuario(rol=Rol.DUENO))
    operario = crear_usuario(rol=Rol.OPERARIO)
    solicitante = crear_usuario(rol=Rol.CONSUMIDOR)
    pedido = Pedido.objects.create(numero=700, cliente=empresa, canal=Canal.PRESENCIAL)
    linea = LineaPedido.objects.create(
        pedido=pedido, variante=variante, cantidad=10, precio_neto=Decimal("10000")
    )
    orden = OrdenTrabajo.objects.create(
        numero=700, pedido=pedido, creada_por=dueno, clave_operacion=uuid4()
    )
    lote = Lote.objects.create(orden=orden, linea_pedido=linea, posicion=1, cantidad=10)
    despacho = Despacho.objects.create(
        pedido=pedido,
        creado_por=dueno,
        fecha=timezone.localdate(),
        medio=MedioDespacho.COURIER,
        bultos=1,
        estado=EstadoDespacho.ENTREGADO,
        resuelto_en=timezone.now(),
        clave_operacion=uuid4(),
    )
    estacion = Estacion.objects.create(nombre="Corte", orden=1, responsable=operario)
    excepcion = Calendario.objects.create(
        fecha=date(2026, 12, 25), minutos_disponibles=0, motivo="Feriado"
    )
    precio = PrecioCliente.objects.create(
        producto=variante.producto,
        canal=CanalPrecio.EMPRESA,
        precio_neto=Decimal("11000"),
        vigente_desde=timezone.localdate() + timedelta(days=30),
    )
    material = Material.objects.create(
        codigo="CU-MAT",
        nombre="Cuero matriz",
        tipo=TipoMaterial.CUERO,
        unidad=Unidad.PIEL,
        stock_fisico=Decimal("10"),
    )
    proveedor = Proveedor.objects.create(nombre="Curtiembre Test", condicion_pago="30 días")
    orden_compra = OrdenCompra.objects.create(
        proveedor=proveedor,
        aprobado_por=dueno,
        fecha_estimada=timezone.localdate() + timedelta(days=7),
        clave_operacion=uuid4(),
    )
    linea_compra = LineaCompra.objects.create(
        orden=orden_compra, material=material, cantidad=Decimal("5"), precio_neto=Decimal("20000")
    )
    evaluacion = EvaluacionAbastecimiento.objects.create(
        clave=uuid4(), usuario=dueno, huella="h" * 64, datos={"materiales": [], "pedidos": []}
    )
    movimiento = MovimientoInventario.objects.create(
        material=material,
        usuario=dueno,
        tipo=TipoMovimiento.AJUSTE,
        cantidad=Decimal("1"),
        motivo="Conteo",
        clave_operacion=uuid4(),
    )
    solicitud_mayorista = SolicitudMayorista.objects.create(
        usuario=solicitante,
        rut="76123456-7",
        razon_social="Comercial Test SpA",
        giro="Venta de artículos de cuero",
        direccion="Libertad 100",
        comuna="Chillán",
        region=Region.NUBLE,
        telefono="+56912345678",
        correo_facturacion="fact@test.cl",
        contacto_nombre="Ana Test",
        contacto_cargo="Gerente",
        volumen_mensual=100,
        estado=EstadoSolicitud.PENDIENTE,
        terminos_aceptados_en=timezone.now(),
    )
    solicitud_privacidad = SolicitudPrivacidad.objects.create(
        usuario=solicitante, tipo="acceso", detalle="Solicito mis datos"
    )
    hito = HitoHistoria.objects.create(anio=2015, titulo="Inicio", texto="Taller en Chillán")
    pregunta = PreguntaFrecuente.objects.create(
        pregunta="¿Cómo comprar?",
        respuesta="Desde la tienda.",
        palabras_clave="comprar tienda",
        destino="tienda",
    )
    return {
        "dueno": dueno,
        "operario": operario,
        "empresa": empresa,
        "variante": variante,
        "pedido": pedido,
        "orden": orden,
        "lote": lote,
        "despacho": despacho,
        "estacion": estacion,
        "excepcion": excepcion,
        "precio": precio,
        "orden_compra": orden_compra,
        "linea_compra": linea_compra,
        "evaluacion": evaluacion,
        "movimiento": movimiento,
        "solicitud_mayorista": solicitud_mayorista,
        "solicitud_privacidad": solicitud_privacidad,
        "hito": hito,
        "pregunta": pregunta,
    }


@pytest.mark.parametrize("rol", Rol.values)
@pytest.mark.parametrize("ruta", MATRIZ_RUTAS)
def test_ruta_segun_rol_activo(client, crear_usuario, con_totp, empresa, rol, ruta):
    _ingresar(client, crear_usuario, con_totp, empresa, rol)
    esperado = 200 if rol in MATRIZ_RUTAS[ruta] else 403
    assert client.get(reverse(ruta)).status_code == esperado


@pytest.mark.parametrize(
    "rol", [rol for rol in Rol if rol not in (Rol.CONSUMIDOR, Rol.CLIENTE_EMPRESA)]
)
def test_enlaces_del_menu_de_cada_perfil_son_accesibles(client, crear_usuario, con_totp, rol):
    usuario = crear_usuario(rol=rol)
    if rol in ROLES_CON_SEGUNDO_FACTOR:
        con_totp(usuario)
    client.force_login(usuario)
    request = RequestFactory().get("/")
    request.user = usuario
    rutas = {enlace.url for grupo in menu_trabajador(request) for enlace in grupo.enlaces}
    assert rutas
    for ruta in rutas:
        assert client.get(ruta).status_code == 200, ruta


@pytest.mark.parametrize("rol", Rol.values)
@pytest.mark.parametrize("ruta,autorizados", list(MATRIZ_PEDIDO_GET.items()))
def test_ruta_operativa_con_un_pedido(
    client, crear_usuario, con_totp, empresa, rol, ruta, autorizados
):
    pedido = Pedido.objects.create(numero=700, cliente=empresa, canal=Canal.PRESENCIAL)
    _ingresar(client, crear_usuario, con_totp, empresa, rol)
    estado = client.get(reverse(ruta, args=[pedido.numero])).status_code
    if rol not in autorizados:
        assert estado == 403
    elif ruta in ("ventas:alternativas", "ventas:simular", "flujo:doc_boleta_operativa"):
        # Un pedido sin líneas, estaciones o entregas redirige con aviso en vez de fallar con 403.
        assert estado in (200, 302)
    else:
        assert estado == 200


@pytest.mark.parametrize("rol", Rol.values)
@pytest.mark.parametrize("ruta,autorizados", list(MATRIZ_PEDIDO_POST.items()))
def test_acciones_post_con_un_pedido(
    client, crear_usuario, con_totp, empresa, rol, ruta, autorizados
):
    pedido = Pedido.objects.create(numero=701, cliente=empresa, canal=Canal.PRESENCIAL)
    _ingresar(client, crear_usuario, con_totp, empresa, rol)
    respuesta = client.post(reverse(ruta, args=[pedido.numero]))
    if rol in autorizados:
        assert respuesta.status_code != 403
    else:
        assert respuesta.status_code == 403


@pytest.mark.parametrize("rol", Rol.values)
@pytest.mark.parametrize("ruta,metodo,autorizados,codigo_rechazo", MATRIZ_API)
def test_endpoints_api_segun_rol_activo(
    client, crear_usuario, con_totp, empresa, rol, ruta, metodo, autorizados, codigo_rechazo
):
    pedido = Pedido.objects.create(numero=702, cliente=empresa, canal=Canal.PRESENCIAL)
    _ingresar(client, crear_usuario, con_totp, empresa, rol)
    url = reverse(ruta, args=[pedido.numero]) if ruta == "api_evaluacion" else reverse(ruta)
    if metodo == "GET":
        respuesta = client.get(url)
        if rol in autorizados:
            assert respuesta.status_code == 200
        else:
            assert respuesta.status_code == codigo_rechazo
    else:
        respuesta = client.post(url, data="{}", content_type="application/json")
        if rol in autorizados:
            assert respuesta.status_code != codigo_rechazo
        else:
            assert respuesta.status_code == codigo_rechazo


@pytest.mark.parametrize("rol", Rol.values)
def test_recursos_parametrizados_por_rol(client, crear_usuario, con_totp, recursos, rol):
    """Cubre las rutas GET y POST con parámetros restantes de todas las apps."""
    _ingresar(client, crear_usuario, con_totp, recursos["empresa"], rol)

    rutas_get = (
        (reverse("datos_personales", args=[recursos["empresa"].pk]), COMERCIAL),
        (
            reverse("solicitud_mayorista_detalle", args=[recursos["solicitud_mayorista"].pk]),
            COMERCIAL,
        ),
        (reverse("materiales:variante", args=[recursos["variante"].pk]), BODEGA),
        (reverse("materiales:nueva_version", args=[recursos["variante"].pk]), DUENO),
        (reverse("catalogo_web:producto", args=[recursos["variante"].producto_id]), COMERCIAL),
        (reverse("catalogo:anular", args=[recursos["precio"].pk]), COMERCIAL),
        (reverse("produccion:detalle", args=[recursos["orden"].numero]), PRODUCCION),
        (reverse("produccion:corte", args=[recursos["orden"].numero]), PRODUCCION),
        (
            reverse("produccion:historial_lote", args=[recursos["orden"].numero, 1]),
            PRODUCCION,
        ),
        (reverse("planificacion:estacion", args=[recursos["estacion"].pk]), PRODUCCION),
        (reverse("usuarios:detalle", args=[recursos["operario"].pk]), GESTION),
        (reverse("usuarios:editar", args=[recursos["operario"].pk]), GESTION),
        (reverse("cargas:plantilla", args=["clientes"]), GESTION),
        (reverse("sitio:pregunta_editar", args=[recursos["pregunta"].pk]), GESTION),
        (reverse("sitio:hito_editar", args=[recursos["hito"].pk]), GESTION),
        (
            reverse("privacidad:atender", args=[recursos["solicitud_privacidad"].referencia]),
            GESTION,
        ),
        (reverse("evaluacion_abastecimiento", args=[recursos["evaluacion"].pk]), BODEGA),
        (
            reverse("ventas:reclamos", args=[recursos["pedido"].numero, recursos["despacho"].pk]),
            COMERCIAL | BODEGA,
        ),
        (
            reverse("ventas:courier", args=[recursos["pedido"].numero, recursos["despacho"].pk]),
            COMERCIAL | BODEGA,
        ),
        (
            reverse("ventas:guia", args=[recursos["pedido"].numero, recursos["despacho"].pk]),
            FINANZAS,
        ),
    )
    for url, autorizados in rutas_get:
        estado = client.get(url).status_code
        if rol in autorizados:
            assert estado == 200, f"{rol} -> GET {url} dio {estado}"
        else:
            assert estado == 403, f"{rol} -> GET {url} dio {estado}"

    rutas_post = (
        (
            reverse("produccion:etiqueta", args=[recursos["orden"].numero, 1]),
            PRODUCCION,
        ),
        (reverse("planificacion:quitar_excepcion", args=[recursos["excepcion"].pk]), PRODUCCION),
        (reverse("usuarios:gestionar_rol", args=[recursos["operario"].pk]), GESTION),
        (reverse("usuarios:desactivar", args=[recursos["operario"].pk]), GESTION),
        (reverse("usuarios:activar", args=[recursos["operario"].pk]), GESTION),
        (reverse("usuarios:revocar", args=[recursos["operario"].pk]), GESTION),
        (reverse("cargas:confirmar"), GESTION),
        (reverse("aplicar_abastecimiento", args=[recursos["evaluacion"].pk]), DUENO),
        (reverse("aprobar_orden_compra"), DUENO),
        (reverse("configurar_mezcla_compras"), DUENO),
        (reverse("confirmar_deuda_proveedor"), DUENO),
        (reverse("emitir_orden_compra", args=[recursos["orden_compra"].pk]), BODEGA),
        (reverse("recibir_linea_compra", args=[recursos["linea_compra"].pk]), BODEGA),
        (reverse("aprobar_ajuste", args=[recursos["movimiento"].pk]), DUENO),
        (reverse("revisar_historico"), DUENO),
        (reverse("ventana_sin_stock"), DUENO),
        (
            reverse(
                "ventas:resolver_despacho",
                args=[recursos["pedido"].numero, recursos["despacho"].pk],
            ),
            COMERCIAL | BODEGA,
        ),
        (reverse("catalogo_web:publicar", args=[recursos["variante"].producto_id]), COMERCIAL),
    )
    for url, autorizados in rutas_post:
        if rol not in autorizados:
            estado = client.post(url).status_code
            assert estado == 403, f"{rol} -> POST {url} dio {estado}"

    # Rutas de taller por lote: los roles sin permiso de taller siempre reciben 403.
    if rol not in TALLER:
        codigo = recursos["lote"].codigo_qr
        for nombre in ("produccion:taller_lote", "produccion:corte_taller", "produccion:retazos"):
            assert client.get(reverse(nombre, args=[codigo])).status_code == 403


@pytest.mark.parametrize("rol", Rol.values)
def test_solicitud_mayorista_segun_rol(client, crear_usuario, con_totp, empresa, rol):
    _ingresar(client, crear_usuario, con_totp, empresa, rol)
    respuesta = client.get(reverse("solicitud_mayorista"))
    if rol == Rol.CONSUMIDOR:
        assert respuesta.status_code == 200
    elif rol == Rol.CLIENTE_EMPRESA:
        assert respuesta.status_code == 302
    else:
        assert respuesta.status_code == 403


def test_permisos_por_objeto_y_aislamiento_de_rol_activo(client, crear_usuario, con_totp, recursos):
    """Administración no modifica cuentas Dueño; cuenta multi-rol no suma permisos."""
    admin = con_totp(crear_usuario(rol=Rol.ADMINISTRACION))
    client.force_login(admin)
    assert client.get(reverse("usuarios:editar", args=[recursos["dueno"].pk])).status_code == 403
    for nombre in (
        "usuarios:gestionar_rol",
        "usuarios:desactivar",
        "usuarios:activar",
        "usuarios:revocar",
    ):
        assert client.post(reverse(nombre, args=[recursos["dueno"].pk])).status_code == 403

    # También cuando el dueño está operando temporalmente bajo otro rol activo.
    dueno_otro_rol = con_totp(crear_usuario(rol=Rol.DUENO))
    asignar_rol(recursos["dueno"], dueno_otro_rol, Rol.JEFE_BODEGA, "Apoyo")
    dueno_otro_rol.refresh_from_db()
    from apps.cuentas.roles import cambiar_rol_activo

    cambiar_rol_activo(dueno_otro_rol, Rol.JEFE_BODEGA)
    assert client.get(reverse("usuarios:editar", args=[dueno_otro_rol.pk])).status_code == 403
    assert (
        client.post(
            reverse("usuarios:gestionar_rol", args=[recursos["operario"].pk]),
            {"accion": "asignar", "rol": Rol.DUENO, "motivo": "Intento"},
        ).status_code
        == 403
    )

    jefe_com = crear_usuario(rol=Rol.JEFE_COMERCIAL)
    client.force_login(jefe_com)
    assert (
        client.post(
            reverse("solicitud_mayorista_detalle", args=[recursos["solicitud_mayorista"].pk]),
            {"accion": "aprobar"},
        ).status_code
        == 403
    )

    mixta = con_totp(crear_usuario(rol=Rol.JEFE_COMERCIAL))
    asignar_rol(recursos["dueno"], mixta, Rol.FINANZAS, "Apoyo mensual")
    mixta.refresh_from_db()
    client.force_login(mixta)
    assert client.post(reverse("cambiar_rol_activo"), {"rol": Rol.FINANZAS}).status_code == 302
    assert client.get(reverse("finanzas")).status_code == 200
    assert client.get(reverse("factura_periodo")).status_code == 200
    assert client.get(reverse("catalogo:precios")).status_code == 403
    assert client.get(reverse("ventas:bandeja")).status_code == 403
    assert (
        client.post(reverse("cambiar_rol_activo"), {"rol": Rol.JEFE_COMERCIAL}).status_code == 302
    )
    assert client.get(reverse("catalogo:precios")).status_code == 200
    assert client.get(reverse("ventas:bandeja")).status_code == 200
    assert client.get(reverse("finanzas")).status_code == 403
    assert client.get(reverse("factura_periodo")).status_code == 403


def test_enlaces_de_notificaciones_no_devuelven_403(client, crear_usuario, con_totp, recursos):
    """Ningún enlace generado por el centro de notificaciones lleva a un 403 para su perfil."""
    jefe_prod = crear_usuario(rol=Rol.JEFE_PRODUCCION)
    jefe_com = crear_usuario(rol=Rol.JEFE_COMERCIAL)
    aviso_conflicto = Aviso(tipo="conflicto", area="taller", titulo="Conflicto")
    aviso_mayorista = Aviso(tipo="mayorista_pendiente", area="ventas", titulo="Solicitud")

    client.force_login(jefe_prod)
    url_conflicto = enlace_notificacion(aviso_conflicto, jefe_prod)
    assert client.get(url_conflicto).status_code == 200

    client.force_login(jefe_com)
    url_mayorista = enlace_notificacion(aviso_mayorista, jefe_com)
    assert client.get(url_mayorista).status_code == 200
