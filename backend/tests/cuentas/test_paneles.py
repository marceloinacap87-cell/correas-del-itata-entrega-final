"""HU-75 a HU-78: destinos al ingresar, tarjetas de los paneles y aislamiento por rol."""

import re
from datetime import timedelta
from unittest.mock import patch
from uuid import uuid4

import pytest
from django.db import connection
from django.test import RequestFactory
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from django.utils import timezone

from apps.cuentas.adapters import destino_por_rol
from apps.cuentas.models import Rol
from apps.cuentas.paneles import (
    cobranza_vencida,
    indicadores_del_mes,
    otif_del_mes,
    tarjetas_del_dia,
    tarjetas_por_decidir,
    ventas_netas,
)
from apps.planificacion.models import Estacion
from apps.produccion.models import Lote, OrdenTrabajo, RegistroAvance, TipoAvance
from apps.produccion.views_taller import lotes_del_operario
from apps.sitio.menu import menu_trabajador
from apps.ventas.models import Canal, EstadoPedido, LineaPedido, Pedido

pytestmark = pytest.mark.django_db

EXCLUSIVAS_DUENO = (
    "Por decidir",
    "Propuestas de fecha por aprobar",
    "Urgentes o fuera de cupo",
    "Cuentas mayoristas por decidir",
    "Ajustes de inventario por aprobar",
    "Compras por aprobar",
    "Conflictos del taller",
    "OTIF del mes",
    "Ventas netas del mes",
    "Órdenes con recepción",
)


@pytest.fixture
def dueno(crear_usuario, con_totp):
    return con_totp(crear_usuario(rol=Rol.DUENO))


# --- Qué ve cada rol al ingresar


@pytest.mark.parametrize("rol", [Rol.DUENO, Rol.ADMINISTRACION])
def test_panel_por_rol(client, crear_usuario, con_totp, rol):
    client.force_login(con_totp(crear_usuario(rol=rol)))
    respuesta = client.get(reverse("inicio"))
    assert respuesta.status_code == 200
    texto = respuesta.content.decode()
    plantillas = [t.name for t in respuesta.templates]
    tarjetas_operativas = (
        "Pedidos por revisar",
        "Despachos para hoy",
        "Documentos tributarios",
        "Cobranza vencida",
        "Recepciones de compra",
        "Alertas de material",
        "Pagos de Webpay por conciliar",
        "Pedidos de tienda pagados sin material",
    )
    assert "no-store" in respuesta.headers["Cache-Control"]
    if rol == Rol.DUENO:
        for tarjeta in tarjetas_operativas[:-1]:
            assert tarjeta not in texto, tarjeta
        assert "Nada pendiente" in texto
        assert "paneles/dueno.html" in plantillas
        assert "Panel del dueño" in texto
        assert "Tareas del día de administración" not in texto
        assert len(respuesta.context["indicadores"]) == 7
        assert all(tarjeta.tendencia for tarjeta in respuesta.context["indicadores"])
        for exclusiva in EXCLUSIVAS_DUENO:
            assert exclusiva in texto, exclusiva
        # «Sin material» va en «Por decidir» y no se repite en las tareas del día.
        assert texto.count("Pedidos de tienda pagados sin material") == 1
    else:
        assert "paneles/administracion.html" in plantillas
        assert "Administración" in texto
        for tarjeta in tarjetas_operativas:
            assert tarjeta not in texto, tarjeta
        # Negativo HU-77: nada de lo que solo decide o mide el dueño.
        for exclusiva in EXCLUSIVAS_DUENO:
            assert exclusiva not in texto, exclusiva
        for url in (
            reverse("solicitudes_mayoristas"),
            reverse("produccion:conflictos"),
            reverse("planificacion:gantt"),
            reverse("tablero"),
            reverse("exportar_contabilidad"),
        ):
            assert f'href="{url}' not in texto, url


@pytest.mark.parametrize(
    ("rol", "destino"),
    [
        (Rol.CONSUMIDOR, "mi_cuenta"),
        (Rol.CLIENTE_EMPRESA, "portal:solicitar"),
        (Rol.OPERARIO, "produccion:escanear"),
    ],
)
def test_otros_roles_redirigen_sin_consultar_paneles(client, crear_usuario, rol, destino):
    client.force_login(crear_usuario(rol=rol))
    with (
        patch("apps.cuentas.views.tarjetas_del_dia") as tareas,
        patch("apps.cuentas.views.tarjetas_por_decidir") as decisiones,
        patch("apps.cuentas.views.indicadores_del_mes") as indicadores,
    ):
        respuesta = client.get(reverse("inicio"))
    if rol == Rol.OPERARIO:
        assert respuesta.status_code == 302
        assert respuesta["Location"] == reverse(destino)
    else:
        assert respuesta.status_code == 200
        assert "sitio/portada.html" in [p.name for p in respuesta.templates]
    tareas.assert_not_called()
    decisiones.assert_not_called()
    indicadores.assert_not_called()


def test_cliente_empresa_sin_empresa_no_ve_paneles(client, crear_usuario, consumidor):
    """Cuenta empresa vinculada por error a un consumidor: sin portal ni paneles."""
    client.force_login(crear_usuario(rol=Rol.CLIENTE_EMPRESA, cliente=consumidor))
    respuesta = client.get(reverse("inicio"))
    assert respuesta.status_code == 200
    texto = respuesta.content.decode()
    assert "Panel del día" not in texto
    assert "Por decidir" not in texto


@pytest.mark.parametrize("rol", [Rol.CONSUMIDOR, Rol.CLIENTE_EMPRESA, Rol.OPERARIO])
def test_funciones_de_panel_no_arman_tarjetas_para_otros_roles(crear_usuario, rol):
    usuario = crear_usuario(rol=rol)
    assert tarjetas_del_dia(usuario) == []
    assert tarjetas_por_decidir(usuario) == []
    assert indicadores_del_mes(usuario) == []


def test_tarjetas_sin_permisos_no_consultan(django_assert_num_queries):
    class SinPermisos:
        rol = Rol.ADMINISTRACION

        def has_perm(self, permiso):
            return False

    with django_assert_num_queries(0):
        assert tarjetas_del_dia(SinPermisos()) == []
        assert tarjetas_por_decidir(SinPermisos()) == []
        assert indicadores_del_mes(SinPermisos()) == []


def test_solo_finanzas_muestra_tareas_de_cobranza_y_documentos(crear_usuario):
    claves = {t.clave for t in tarjetas_del_dia(crear_usuario(rol=Rol.JEFE_COMERCIAL))}
    assert "por_revisar" in claves
    assert not claves & {"cobranza", "documentos", "webpay"}
    finanzas = crear_usuario(rol=Rol.FINANZAS)
    assert {t.clave for t in tarjetas_del_dia(finanzas)} == {
        "cobranza",
        "documentos",
        "webpay",
        "flujo",
    }


def test_menu_por_rol(crear_usuario):
    for rol in Rol.values:
        usuario = crear_usuario(rol=rol)
        request = RequestFactory().get("/")
        request.user = usuario
        grupos = menu_trabajador(request)
        enlaces = {e.url for g in grupos for e in g.enlaces}
        if rol in (Rol.CONSUMIDOR, Rol.CLIENTE_EMPRESA):
            assert grupos == []
        elif rol == Rol.OPERARIO:
            assert enlaces == {reverse("produccion:escanear")}
        elif rol == Rol.ADMINISTRACION:
            assert reverse("usuarios:lista") in enlaces
            assert reverse("sitio:configurar") in enlaces
            assert reverse("ventas:bandeja") not in enlaces
        elif rol == Rol.DUENO:
            # CA-91.1 más «Gráficos», pedido por el usuario (D-73).
            assert [e.texto for g in grupos for e in g.enlaces] == [
                "Panel",
                "Decisiones",
                "BI",
                "Bitácora",
                "Gráficos",
                "Usuarios",
            ]
            assert enlaces == {
                reverse("inicio"),
                reverse("usuarios:lista"),
                reverse("bitacora"),
                reverse("bi:panel"),
                reverse("decisiones"),
                reverse("analisis"),
            }
            assert reverse("motor_predictivo") not in enlaces
        else:
            assert reverse("usuarios:lista") not in enlaces
            assert reverse("sitio:configurar") not in enlaces


# --- Taller del operario (HU-75)


@pytest.fixture
def trabajo(dueno, empresa, variante, crear_usuario):
    operario = crear_usuario(rol=Rol.OPERARIO)
    estacion = Estacion.objects.create(nombre="Corte", orden=1, responsable=operario)
    pedido = Pedido.objects.create(
        numero=731,
        cliente=empresa,
        canal=Canal.PRESENCIAL,
        estado=EstadoPedido.CONFIRMADO,
        fecha_comprometida=timezone.localdate() + timedelta(days=1),
    )
    linea = LineaPedido.objects.create(
        pedido=pedido, variante=variante, cantidad=10, precio_neto=123456
    )
    orden = OrdenTrabajo.objects.create(
        numero=731, pedido=pedido, creada_por=dueno, clave_operacion=uuid4()
    )
    lote = Lote.objects.create(orden=orden, linea_pedido=linea, posicion=1, cantidad=10)
    return operario, estacion, lote


def test_taller_directo_y_sin_datos_comerciales(client, trabajo):
    operario, _, lote = trabajo
    assert destino_por_rol(operario) == reverse("produccion:escanear")
    client.force_login(operario)
    assert client.get(reverse("inicio"))["Location"] == reverse("produccion:escanear")
    for url in (reverse("inicio"), reverse("produccion:escanear")):
        respuesta = client.get(url, follow=True)
        assert respuesta.status_code == 200
        texto = respuesta.content.decode()
        assert "Abrir cámara" in texto
        assert "Lotes pendientes del taller" in texto
        assert str(lote.codigo_qr) in texto
        assert "123456" not in texto
        assert lote.orden.pedido.cliente.razon_social not in texto
        assert "Ventas netas" not in texto
        assert "Panel del día" not in texto


def test_cualquier_operario_ve_lotes_pendientes_y_no_los_terminados(trabajo, crear_usuario):
    """HU-18: en un taller de cuatro personas rotan; cualquier operario avanza en cualquier
    estación activa, aunque no sea su responsable. Los lotes terminados dejan de aparecer."""
    operario, estacion, lote = trabajo
    assert len(lotes_del_operario(operario)) == 1
    otro = crear_usuario(rol=Rol.OPERARIO)
    assert otro != estacion.responsable
    assert [item["lote"] for item in lotes_del_operario(otro)] == [lote]
    for tipo in (TipoAvance.INICIO, TipoAvance.TERMINO):
        RegistroAvance.objects.create(
            lote=lote,
            estacion=estacion,
            usuario=operario,
            tipo=tipo,
            cantidad=10,
            clave_cliente=uuid4(),
            ocurrido_en=timezone.now(),
        )
    assert lotes_del_operario(operario) == []
    assert lotes_del_operario(otro) == []


def test_consultas_taller_constantes(trabajo, django_assert_num_queries):
    operario, _, lote = trabajo
    for posicion in range(2, 12):
        Lote.objects.create(
            orden=lote.orden,
            linea_pedido=lote.linea_pedido,
            posicion=posicion,
            cantidad=10,
        )
    with django_assert_num_queries(4):
        assert len(lotes_del_operario(operario)) == 11


@pytest.mark.parametrize("rol", [Rol.CONSUMIDOR, Rol.CLIENTE_EMPRESA])
def test_cliente_no_abre_taller(client, crear_usuario, rol):
    client.force_login(crear_usuario(rol=rol))
    assert client.get(reverse("produccion:escanear")).status_code == 403


# --- Datos de cada tarjeta


def test_conteos_separan_estados(dueno, empresa):
    for numero, estado in enumerate(
        [EstadoPedido.PENDIENTE_REVISION, EstadoPedido.EVALUADO, EstadoPedido.CANCELADO], 1
    ):
        Pedido.objects.create(numero=numero, cliente=empresa, canal=Canal.PRESENCIAL, estado=estado)
    dia = {t.clave: t for t in tarjetas_del_dia(dueno)}
    decisiones = {t.clave: t for t in tarjetas_por_decidir(dueno)}
    assert dia["por_revisar"].numero == 1
    assert dia["por_revisar"].detalle == ""  # ninguno del portal
    assert decisiones["propuestas"].numero == 1
    assert dia["por_revisar"].filas[0].url == reverse("ventas:detalle", args=[1])
    assert decisiones["propuestas"].filas[0].url == reverse("ventas:detalle", args=[2])
    assert dia["cobranza"].texto_estado == "Nada pendiente"
    assert dia["cobranza"].filas == ()


def _sembrar(cantidad, desde, dueno, empresa, variante):
    """`cantidad` registros pendientes para cada tarjeta del día y de «Por decidir»."""
    from apps.catalogo.models import Material, TipoMaterial, Unidad
    from apps.compras.models import AlertaAbastecimiento, EstadoCompra, OrdenCompra, Proveedor
    from apps.cuentas.models import Region, SolicitudMayorista, Usuario
    from apps.facturacion.models import DocumentoTributario, EstadoDocumento, TipoDocumento
    from apps.inventario.models import MovimientoInventario, TipoMovimiento
    from apps.produccion.models import Conflicto, EventoTaller
    from apps.ventas.models import Despacho, MedioDespacho

    hoy = timezone.localdate()
    proveedor, _ = Proveedor.objects.get_or_create(
        nombre="Curtiembre", defaults={"condicion_pago": "Contado"}
    )
    for i in range(desde, desde + cantidad):
        numero = 1000 + i * 10
        for paso, estado, fecha in (
            (0, EstadoPedido.PENDIENTE_REVISION, None),
            (1, EstadoPedido.EVALUADO, None),
            (2, EstadoPedido.EN_PRODUCCION, hoy - timedelta(days=1)),
            (3, EstadoPedido.ENTREGADO, hoy - timedelta(days=10)),
        ):
            pedido = Pedido.objects.create(
                numero=numero + paso,
                cliente=empresa,
                canal=Canal.PORTAL,
                estado=estado,
                fecha_comprometida=fecha,
            )
            LineaPedido.objects.create(
                pedido=pedido, variante=variante, cantidad=2, precio_neto=1000
            )
        despacho = Despacho.objects.create(
            pedido=pedido,
            fecha=hoy,
            medio=MedioDespacho.RETIRO,
            bultos=1,
            clave_operacion=uuid4(),
            creado_por=dueno,
        )
        DocumentoTributario.objects.create(
            despacho=despacho,
            tipo=TipoDocumento.GUIA,
            estado=EstadoDocumento.RECHAZADO,
            neto=1,
            iva=0,
            total=1,
            detalle={},
            ambiente="prueba",
            fecha_emision=hoy,
            siguiente_envio=timezone.now(),
        )
        OrdenCompra.objects.create(
            proveedor=proveedor,
            aprobado_por=dueno,
            estado=EstadoCompra.EMITIDA,
            fecha_estimada=hoy - timedelta(days=1),
            clave_operacion=uuid4(),
        )
        material = Material.objects.create(
            codigo=f"MAT-{i}",
            nombre=f"Hebilla {i}",
            tipo=TipoMaterial.HEBILLA,
            unidad=Unidad.UNIDAD,
        )
        AlertaAbastecimiento.objects.create(material=material, punto_reorden=10, fecha_quiebre=hoy)
        MovimientoInventario.objects.create(
            material=material,
            usuario=dueno,
            tipo=TipoMovimiento.AJUSTE,
            cantidad=-1,
            motivo="Conteo",
            clave_operacion=uuid4(),
        )
        solicitante = Usuario.objects.create_user(
            correo=f"s{i}@empresa.test", password="x" * 20, nombre=f"S {i}", rol=Rol.CONSUMIDOR
        )
        SolicitudMayorista.objects.create(
            usuario=solicitante,
            rut="76086428-5",
            razon_social=f"Empresa {i}",
            giro="Ferretería",
            direccion="Calle 1",
            comuna="Chillán",
            region=Region.values[0],
            telefono="+56911111111",
            correo_facturacion=f"f{i}@empresa.test",
            contacto_nombre="Ana",
            contacto_cargo="Compras",
            volumen_mensual=100,
            terminos_aceptados_en=timezone.now(),
        )
        evento = EventoTaller.objects.create(clave_cliente=uuid4(), usuario=dueno, huella="h")
        Conflicto.objects.create(evento=evento, detalle="Avance repetido")


def test_tarjetas_cuentan_cada_pendiente(dueno, empresa, variante):
    _sembrar(2, 0, dueno, empresa, variante)
    dia = {t.clave: t for t in tarjetas_del_dia(dueno)}
    decisiones = {t.clave: t for t in tarjetas_por_decidir(dueno)}
    assert dia["por_revisar"].numero == 2
    assert dia["por_revisar"].detalle == "2 solicitudes del portal"
    assert dia["despachos"].numero == 2
    assert dia["despachos"].texto_estado == "Atrasado"
    assert dia["despachos"].filas[0].url == reverse("ventas:despachos", args=[1002])
    assert dia["entregas"].numero == 2
    assert dia["documentos"].numero == 2
    assert dia["documentos"].texto_estado == "Requiere atención"
    assert dia["documentos"].filas[0].url == reverse("ventas:documentos", args=[1003])
    # Plazo 0 y sin documentos: vencen los entregados y los en producción con fecha pasada.
    assert dia["cobranza"].numero == 4
    assert dia["cobranza"].detalle == "Saldo vencido $9.520"  # 4 × 2 correas × $1.190
    assert dia["cobranza"].filas[0].url == reverse("ventas:cobranza", args=[1003])
    assert dia["recepciones"].numero == 2
    assert dia["recepciones"].texto_estado == "Atrasado"
    assert dia["alertas"].numero == 2
    assert dia["webpay"].numero == 0
    assert decisiones["propuestas"].numero == 2
    assert decisiones["mayoristas"].numero == 2
    assert decisiones["mayoristas"].filas[0].texto == "Empresa 0"
    assert decisiones["ajustes"].numero == 2
    assert decisiones["compras"].numero == 2
    assert decisiones["conflictos"].numero == 2
    for tarjeta in [*dia.values(), *decisiones.values()]:
        assert tarjeta.enlace.startswith("/")
        assert (tarjeta.texto_estado == "Nada pendiente") == (tarjeta.numero == 0)


def test_compras_por_aprobar_excluye_material_con_orden_en_tramite(dueno, empresa, variante):
    from apps.compras.models import AlertaAbastecimiento, OrdenCompra

    _sembrar(1, 0, dueno, empresa, variante)
    alerta = AlertaAbastecimiento.objects.get()
    OrdenCompra.objects.get().lineas.create(material=alerta.material, cantidad=5, precio_neto=1)
    decisiones = {t.clave: t for t in tarjetas_por_decidir(dueno)}
    dia = {t.clave: t for t in tarjetas_del_dia(dueno)}
    assert decisiones["compras"].numero == 0
    assert dia["alertas"].numero == 1  # la alerta sigue abierta hasta que llegue la compra


def test_cobranza_pagada_o_dentro_del_plazo_no_vence(empresa, variante):
    from apps.facturacion.models import EstadoPago, MedioPago, Pago

    hoy = timezone.localdate()
    pagado = Pedido.objects.create(
        numero=1,
        cliente=empresa,
        canal=Canal.PRESENCIAL,
        estado=EstadoPedido.ENTREGADO,
        fecha_comprometida=hoy - timedelta(days=40),
    )
    en_plazo = Pedido.objects.create(
        numero=2,
        cliente=empresa,
        canal=Canal.PRESENCIAL,
        estado=EstadoPedido.ENTREGADO,
        fecha_comprometida=hoy,
    )
    for pedido in (pagado, en_plazo):
        LineaPedido.objects.create(pedido=pedido, variante=variante, cantidad=1, precio_neto=1000)
    Pago.objects.create(
        pedido=pagado, medio=MedioPago.TRANSFERENCIA, monto=1190, estado=EstadoPago.AUTORIZADO
    )
    assert cobranza_vencida(hoy) == []
    empresa.plazo_pago_dias = 30
    empresa.save()
    assert cobranza_vencida(hoy + timedelta(days=30)) == []
    vencidos = cobranza_vencida(hoy + timedelta(days=31))
    assert [(p.numero, saldo) for p, saldo, _ in vencidos] == [(2, 1190)]


@pytest.mark.parametrize("rol", [Rol.DUENO, Rol.FINANZAS])
def test_tope_de_consultas_del_panel(client, crear_usuario, con_totp, empresa, variante, rol):
    """Sin N+1: el panel hace las mismas consultas con 1 y con 6 registros por tarjeta."""
    usuario = con_totp(crear_usuario(rol=rol))
    client.force_login(usuario)
    _sembrar(1, 0, usuario, empresa, variante)
    with CaptureQueriesContext(connection) as una:
        assert client.get(reverse("inicio"), follow=True).status_code == 200
    _sembrar(5, 1, usuario, empresa, variante)
    with CaptureQueriesContext(connection) as varias:
        respuesta = client.get(reverse("inicio"), follow=True)
    assert respuesta.status_code == 200
    if rol == Rol.DUENO:
        propuestas = next(t for t in respuesta.context["decisiones"] if t.clave == "propuestas")
        assert propuestas.numero == 6
        assert len(propuestas.filas) == 5
        # El panel conserva su resumen y muestra el pedido en el traspaso directo.
        assert 'data-traspaso="aprobacion"' in respuesta.content.decode()
        assert "Pedido N° 1001" in respuesta.content.decode()
        assert 'data-resumen="propuestas"' in respuesta.content.decode()
        assert "Pedido N° 1001" in client.get(reverse("decisiones")).content.decode()
    else:
        assert 1000 in {pedido.numero for pedido in respuesta.context["pedidos"]}
    assert len(varias) == len(una)


# --- Indicadores del mes (HU-77)


def test_indicadores_del_mes_solo_para_el_dueno(dueno, crear_usuario):
    claves = [t.clave for t in indicadores_del_mes(dueno)]
    assert claves == [
        "otif",
        "ventas",
        "entregados",
        "ingresados",
        "recepciones",
        "defectos",
        "flujo",
    ]
    # Administración no tiene el tablero, el Gantt ni las ventas del mes (su panel ni los pide).
    administracion = crear_usuario(rol=Rol.ADMINISTRACION)
    assert indicadores_del_mes(administracion) == []


def test_ventas_netas_descuentan_credito_y_excluyen_guias_y_rechazos(trabajo):
    from apps.facturacion.models import DocumentoTributario, EstadoDocumento, TipoDocumento
    from apps.ventas.models import Despacho, MedioDespacho

    operario, _, lote = trabajo
    hoy = timezone.localdate()
    despacho = Despacho.objects.create(
        pedido=lote.orden.pedido,
        fecha=hoy,
        medio=MedioDespacho.RETIRO,
        bultos=1,
        clave_operacion=uuid4(),
        creado_por=operario,
    )
    for tipo, estado, neto, fecha in [
        (TipoDocumento.FACTURA, EstadoDocumento.EMITIDO, 10000, hoy),
        (TipoDocumento.CREDITO, EstadoDocumento.EMITIDO, 2000, hoy),
        (TipoDocumento.DEBITO, EstadoDocumento.EMITIDO, 1000, hoy),
        (TipoDocumento.GUIA, EstadoDocumento.EMITIDO, 50000, hoy),
        (TipoDocumento.DEBITO, EstadoDocumento.RECHAZADO, 40000, hoy),
        (TipoDocumento.DEBITO, EstadoDocumento.EMITIDO, 30000, hoy - timedelta(days=1)),
    ]:
        DocumentoTributario.objects.create(
            despacho=despacho,
            tipo=tipo,
            estado=estado,
            neto=neto,
            iva=0,
            total=neto,
            detalle={},
            ambiente="prueba",
            fecha_emision=fecha,
            siguiente_envio=timezone.now(),
        )
    assert ventas_netas(hoy, hoy + timedelta(days=1)) == 9000


def test_otif_exige_entrega_completa_y_a_tiempo(trabajo):
    from apps.ventas.models import Despacho, EstadoDespacho, MedioDespacho

    operario, _, lote = trabajo
    hoy = timezone.localdate()
    pedido = lote.orden.pedido
    pedido.estado = EstadoPedido.ENTREGADO
    pedido.fecha_comprometida = hoy
    pedido.save()
    linea = lote.linea_pedido
    linea.cantidad_entregada = linea.cantidad
    linea.save()
    despacho = Despacho.objects.create(
        pedido=pedido,
        fecha=hoy,
        medio=MedioDespacho.RETIRO,
        estado=EstadoDespacho.ENTREGADO,
        bultos=1,
        clave_operacion=uuid4(),
        creado_por=operario,
        resuelto_en=timezone.now(),
    )
    fin = hoy + timedelta(days=1)
    assert otif_del_mes(hoy, fin) == (1, 1)
    linea.cantidad_entregada = 0
    linea.save()
    assert otif_del_mes(hoy, fin) == (0, 1)
    linea.cantidad_entregada = linea.cantidad
    linea.save()
    pedido.fecha_comprometida = hoy - timedelta(days=1)
    pedido.save()
    assert otif_del_mes(hoy, fin) == (0, 1)
    despacho.estado = EstadoDespacho.FALLIDO
    despacho.save()
    assert otif_del_mes(hoy, fin) == (0, 0)


def test_urgentes_o_fuera_de_cupo_en_panel_dueno(dueno, empresa, variante):
    """CA-91.2 y CA-91.4: detecta fecha solicitada más corta que sugerida y exceso de cupo."""
    from decimal import Decimal

    hoy = timezone.localdate()
    empresa.plazo_pago_dias = 30
    empresa.cupo_credito = Decimal("10000")
    empresa.save()

    # Pedido 1: evaluado normal (en fecha y dentro del cupo) -> no entra.
    normal = Pedido.objects.create(
        numero=801,
        cliente=empresa,
        canal=Canal.PORTAL,
        estado=EstadoPedido.EVALUADO,
        fecha_solicitada=hoy + timedelta(days=10),
        fecha_sugerida=hoy + timedelta(days=5),
    )
    LineaPedido.objects.create(pedido=normal, variante=variante, cantidad=1, precio_neto=1000)

    # Pedido 2: urgente por fecha solicitada < sugerida.
    urgente_fecha = Pedido.objects.create(
        numero=802,
        cliente=empresa,
        canal=Canal.PORTAL,
        estado=EstadoPedido.EVALUADO,
        fecha_solicitada=hoy + timedelta(days=3),
        fecha_sugerida=hoy + timedelta(days=8),
    )
    LineaPedido.objects.create(
        pedido=urgente_fecha, variante=variante, cantidad=1, precio_neto=1000
    )

    # Pedido 3: excede el cupo de crédito ($11.900 > $10.000).
    fuera_cupo = Pedido.objects.create(
        numero=803,
        cliente=empresa,
        canal=Canal.PORTAL,
        estado=EstadoPedido.EVALUADO,
        fecha_solicitada=hoy + timedelta(days=10),
        fecha_sugerida=hoy + timedelta(days=5),
    )
    LineaPedido.objects.create(pedido=fuera_cupo, variante=variante, cantidad=10, precio_neto=1000)

    # Pedido 4: cumple ambas condiciones -> se cuenta una sola vez.
    ambos = Pedido.objects.create(
        numero=804,
        cliente=empresa,
        canal=Canal.PORTAL,
        estado=EstadoPedido.EVALUADO,
        fecha_solicitada=hoy + timedelta(days=2),
        fecha_sugerida=hoy + timedelta(days=9),
    )
    LineaPedido.objects.create(pedido=ambos, variante=variante, cantidad=10, precio_neto=1000)

    # Pedido 5: confirmado (ya decidido) -> no entra.
    confirmado = Pedido.objects.create(
        numero=805,
        cliente=empresa,
        canal=Canal.PORTAL,
        estado=EstadoPedido.CONFIRMADO,
        fecha_solicitada=hoy + timedelta(days=1),
        fecha_sugerida=hoy + timedelta(days=10),
    )
    LineaPedido.objects.create(pedido=confirmado, variante=variante, cantidad=1, precio_neto=1000)

    decisiones = {t.clave: t for t in tarjetas_por_decidir(dueno)}
    tarjeta = decisiones["urgentes_cupo"]
    assert tarjeta.numero == 3
    assert tarjeta.estado == "peligro"
    assert tarjeta.texto_estado == "Requiere decisión"
    assert "2 por fecha solicitada" in tarjeta.detalle
    assert "2 por cupo de crédito" in tarjeta.detalle
    assert [fila.url for fila in tarjeta.filas] == [
        reverse("ventas:detalle", args=[802]),
        reverse("ventas:detalle", args=[803]),
        reverse("ventas:detalle", args=[804]),
    ]


def test_urgentes_o_fuera_de_cupo_sin_n_mas_uno(dueno, empresa, variante):
    """Con clientes con plazo de crédito, el número de consultas no crece con los pedidos."""
    from decimal import Decimal

    hoy = timezone.localdate()
    empresa.plazo_pago_dias = 30
    empresa.cupo_credito = Decimal("50000")
    empresa.save()

    def _crear(numero: int) -> None:
        p = Pedido.objects.create(
            numero=numero,
            cliente=empresa,
            canal=Canal.PORTAL,
            estado=EstadoPedido.EVALUADO,
            fecha_solicitada=hoy + timedelta(days=2),
            fecha_sugerida=hoy + timedelta(days=5),
        )
        LineaPedido.objects.create(pedido=p, variante=variante, cantidad=2, precio_neto=1000)

    _crear(901)
    with CaptureQueriesContext(connection) as con_uno:
        tarjetas_por_decidir(dueno)
    for n in range(902, 910):
        _crear(n)
    with CaptureQueriesContext(connection) as con_nueve:
        tarjetas_por_decidir(dueno)
    assert len(con_nueve) == len(con_uno)


# --- Página de decisiones del dueño (CA-91.2)


def test_decisiones_separa_pendientes_y_al_dia(client, crear_usuario, con_totp, empresa, variante):
    dueno = con_totp(crear_usuario(rol=Rol.DUENO))
    client.force_login(dueno)
    _sembrar(2, 0, dueno, empresa, variante)
    respuesta = client.get(reverse("decisiones"))
    assert respuesta.status_code == 200
    assert "no-store" in respuesta.headers["Cache-Control"]
    assert "paneles/decisiones.html" in [t.name for t in respuesta.templates]
    pendientes = respuesta.context["pendientes"]
    al_dia = respuesta.context["al_dia"]
    assert pendientes and all(t.pendiente for t in pendientes)
    assert all(not t.pendiente for t in al_dia)
    claves = {t.clave for t in pendientes} | {t.clave for t in al_dia}
    assert claves == {t.clave for t in tarjetas_por_decidir(dueno)}
    texto = respuesta.content.decode()
    assert "Decisiones pendientes" in texto
    assert "Pedido N° " in texto
    for tarjeta in pendientes:
        assert f'id="tarjeta-{tarjeta.clave}"' in texto
        assert tarjeta.enlace.replace("&", "&amp;") in texto
    # El menú marca «Decisiones» como la página actual.
    nav = texto.split('aria-label="Áreas de trabajo"', 1)[1].split("</nav>", 1)[0]
    assert re.search(rf'href="{reverse("decisiones")}"[^>]*aria-current="page"', nav)


def test_decisiones_sin_pendientes(client, crear_usuario, con_totp):
    client.force_login(con_totp(crear_usuario(rol=Rol.DUENO)))
    respuesta = client.get(reverse("decisiones"))
    assert respuesta.status_code == 200
    assert respuesta.context["pendientes"] == []
    assert "No hay decisiones esperando" in respuesta.content.decode()


def test_panel_del_dueno_resume_y_enlaza_a_decisiones(client, crear_usuario, con_totp):
    client.force_login(con_totp(crear_usuario(rol=Rol.DUENO)))
    texto = client.get(reverse("inicio")).content.decode()
    assert "Resumen de decisiones pendientes" in texto
    assert f'href="{reverse("decisiones")}#tarjeta-propuestas"' in texto
    assert "Ver y resolver decisiones" in texto


@pytest.mark.parametrize(
    "rol",
    [Rol.ADMINISTRACION, Rol.FINANZAS, Rol.JEFE_COMERCIAL, Rol.OPERARIO, Rol.CONSUMIDOR],
)
def test_decisiones_solo_para_el_dueno(client, crear_usuario, con_totp, rol):
    client.force_login(con_totp(crear_usuario(rol=rol)))
    assert client.get(reverse("decisiones")).status_code == 403


def test_decisiones_exige_sesion(client):
    respuesta = client.get(reverse("decisiones"))
    assert respuesta.status_code == 302
    assert reverse("decisiones") in respuesta["Location"]
