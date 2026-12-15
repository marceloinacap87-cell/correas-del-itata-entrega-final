"""HU-03: armar un pedido en un carro y ver una fecha estimada (y el envío de HU-02)."""

import re
import uuid
from datetime import date, datetime
from decimal import Decimal
from zoneinfo import ZoneInfo

import pytest
import time_machine
from django.db import connection
from django.test.utils import CaptureQueriesContext
from django.urls import reverse

from apps.catalogo.models import Producto, Variante
from apps.cuentas.models import Rol
from apps.planificacion.models import Calendario, Estacion, TiempoEstandar
from apps.portal import carro as carro_sesion
from apps.ventas.models import Canal, EstadoPedido, LineaPedido, Pedido
from apps.ventas.services import LineaSolicitada, registrar_pedido

pytestmark = pytest.mark.django_db
LUNES = date(2026, 11, 9)
# Mediodía en Santiago: a las 00:00 UTC del lunes, en Chile todavía es domingo.
LUNES_SANTIAGO = datetime(2026, 11, 9, 12, tzinfo=ZoneInfo("America/Santiago"))


@pytest.fixture
def comprador(crear_usuario, empresa):
    """Usuario cliente empresa de CL-04."""
    return crear_usuario(rol=Rol.CLIENTE_EMPRESA, cliente=empresa, nombre="Pedro Soto")


@pytest.fixture
def taller(catalogo, crear_usuario):
    """Las 8 estaciones del caso con sus tiempos para C4-L y C3-L (05_DATOS_SEMILLA.md)."""
    luis = crear_usuario(rol=Rol.OPERARIO, nombre="Luis Fuentes")
    daniela = crear_usuario(rol=Rol.OPERARIO, nombre="Daniela Toro")
    rodrigo = crear_usuario(rol=Rol.DUENO, nombre="Rodrigo Sepúlveda")
    estaciones = [
        (1, "Corte", 33, luis, 60),
        (2, "Virado", 55, luis, 0),
        (3, "Descarnado", 55, luis, 0),
        (4, "Perforado", 155, luis, 0),
        (5, "Teñido", 167, luis, 0),
        (6, "Costura", 245, daniela, 60),
        (7, "Remachado", 167, daniela, 0),
        (8, "Control y empaque", 123, rodrigo, 60),
    ]
    for orden, nombre, minutos, responsable, preparacion in estaciones:
        estacion = Estacion.objects.create(nombre=nombre, orden=orden, responsable=responsable)
        for producto in catalogo.values():
            TiempoEstandar.objects.create(
                estacion=estacion,
                producto=producto,
                minutos_100u=Decimal(minutos),
                preparacion_min=Decimal(preparacion),
                vigente_desde=date(2026, 1, 1),
            )
    return estaciones


@pytest.fixture
def navegador(client, comprador):
    """Cliente de pruebas con la sesión del comprador."""
    client.force_login(comprador)
    return client


def _agregar(navegador, variante, cantidad):
    """Agrega una variante al carro por el formulario."""
    return navegador.post(
        reverse("portal:carro_agregar"), {"variante": variante.pk, "cantidad": cantidad}
    )


def _enviar(navegador, clave=None, **extra):
    """Envía el carro como solicitud; sin clave, usa una nueva."""
    datos = {"fecha_solicitada": "", "clave_operacion": str(clave or uuid.uuid4())}
    datos.update(extra)
    return navegador.post(reverse("portal:solicitar"), datos, follow=True)


# --- Criterio de HU-03


@time_machine.travel(LUNES_SANTIAGO, tick=False)
def test_hu03_elige_producto_color_largo_y_cantidad_y_ve_fecha_estimada(
    navegador, taller, variante
):
    _agregar(navegador, variante, 50)
    respuesta = navegador.get(reverse("portal:solicitar"))
    assert respuesta.status_code == 200
    [linea] = respuesta.context["lineas_carro"]
    assert (linea.variante, linea.cantidad) == (variante, 50)
    estimacion = respuesta.context["estimacion"]
    # Sin cola: Luis el martes, Daniela el miércoles, Rodrigo el jueves; despacho el viernes.
    assert estimacion.fecha_entrega == date(2026, 11, 13)
    assert estimacion.dias_habiles == 4
    contenido = respuesta.content.decode()
    assert "Entrega estimada" in contenido
    assert "Luis" not in contenido  # no se muestra quién limita la fecha


@time_machine.travel(LUNES_SANTIAGO, tick=False)
def test_la_cola_comprometida_atrasa_la_fecha_estimada(
    navegador, taller, jefe_comercial, empresa, variante
):
    _agregar(navegador, variante, 50)
    sin_cola = navegador.get(reverse("portal:solicitar")).context["estimacion"].fecha_entrega
    for _ in range(3):
        pedido = registrar_pedido(
            usuario=jefe_comercial,
            cliente=empresa,
            canal=Canal.TELEFONO,
            lineas=[LineaSolicitada(variante, 300)],
            clave_operacion=uuid.uuid4(),
        ).pedido
        Pedido.objects.filter(pk=pedido.pk).update(estado=EstadoPedido.CONFIRMADO)
    con_cola = navegador.get(reverse("portal:solicitar")).context["estimacion"].fecha_entrega
    assert con_cola > sin_cola


@time_machine.travel(LUNES_SANTIAGO, tick=False)
def test_pedidos_pendientes_de_revision_no_ocupan_cola(
    navegador, taller, jefe_comercial, empresa, variante
):
    _agregar(navegador, variante, 50)
    antes = navegador.get(reverse("portal:solicitar")).context["estimacion"].fecha_entrega
    registrar_pedido(
        usuario=jefe_comercial,
        cliente=empresa,
        canal=Canal.TELEFONO,
        lineas=[LineaSolicitada(variante, 900)],
        clave_operacion=uuid.uuid4(),
    )
    assert navegador.get(reverse("portal:solicitar")).context["estimacion"].fecha_entrega == antes


@time_machine.travel(LUNES_SANTIAGO, tick=False)
def test_taller_cerrado_un_dia_atrasa_la_estimacion(navegador, taller, variante):
    _agregar(navegador, variante, 50)
    antes = navegador.get(reverse("portal:solicitar")).context["estimacion"].fecha_entrega
    Calendario.objects.create(
        fecha=date(2026, 11, 10), minutos_disponibles=0, motivo="Corte de luz"
    )
    despues = navegador.get(reverse("portal:solicitar")).context["estimacion"].fecha_entrega
    assert despues > antes


def test_carro_vacio_invita_a_agregar(navegador, taller):
    respuesta = navegador.get(reverse("portal:solicitar"))
    assert respuesta.context["estimacion"] is None
    assert (
        respuesta.context["motivo_sin_estimacion"] == "Agrega correas para ver una fecha estimada."
    )
    assert respuesta.context["puede_enviar"] is False


def test_sin_tiempos_configurados_no_inventa_una_fecha(navegador, variante):
    _agregar(navegador, variante, 60)
    respuesta = navegador.get(reverse("portal:solicitar"))
    assert respuesta.context["estimacion"] is None
    assert "te la propondrá" in respuesta.context["motivo_sin_estimacion"]


# --- Operaciones del carro


def test_agregar_la_misma_variante_suma(navegador, taller, variante):
    _agregar(navegador, variante, 30)
    _agregar(navegador, variante, 25)
    [linea] = navegador.get(reverse("portal:solicitar")).context["lineas_carro"]
    assert linea.cantidad == 55


def test_actualizar_y_quitar(navegador, taller, catalogo, variante):
    otra = catalogo["C3-L"].variantes.first()
    _agregar(navegador, variante, 30)
    _agregar(navegador, otra, 30)
    navegador.post(reverse("portal:carro_actualizar"), {"variante": variante.pk, "cantidad": 45})
    cantidades = {
        linea.variante: linea.cantidad
        for linea in navegador.get(reverse("portal:solicitar")).context["lineas_carro"]
    }
    assert cantidades == {variante: 45, otra: 30}
    navegador.post(reverse("portal:carro_actualizar"), {"variante": otra.pk, "cantidad": 0})
    navegador.post(reverse("portal:carro_quitar", args=[variante.pk]))
    respuesta = navegador.get(reverse("portal:solicitar"))
    assert respuesta.context["lineas_carro"] == []


def test_actualizar_con_cantidad_invalida_avisa(navegador, taller, variante):
    _agregar(navegador, variante, 30)
    respuesta = navegador.post(
        reverse("portal:carro_actualizar"), {"variante": variante.pk, "cantidad": -3}, follow=True
    )
    assert "entre 0 y 10.000" in respuesta.content.decode()
    assert respuesta.context["lineas_carro"][0].cantidad == 30


def test_agregar_producto_no_ofrecido_no_muestra_el_id(navegador, taller):
    sin_precio = Producto.objects.create(codigo="C5-X", nombre="Prototipo", ancho_cm=5)
    oculta = Variante.objects.create(producto=sin_precio, color="negro", largo_cm=100)
    respuesta = _agregar(navegador, oculta, 60)
    contenido = respuesta.content.decode()
    assert respuesta.status_code == 200
    assert "Ese producto ya no está disponible" in contenido
    assert f"{oculta.pk} no es una de las opciones" not in contenido
    assert navegador.get(reverse("portal:solicitar")).context["lineas_carro"] == []


def test_carro_admite_hasta_30_productos(navegador, taller, catalogo):
    variantes = list(Variante.objects.all())[:24]
    for variante in variantes:
        _agregar(navegador, variante, 1)
    sesion = navegador.session
    sesion[carro_sesion.CLAVE_SESION] = {str(9000 + i): 1 for i in range(30)}
    sesion.save()
    contenido = _agregar(navegador, variantes[0], 1).content.decode()
    assert "hasta 30 productos distintos" in contenido


def test_producto_que_deja_de_ofrecerse_sale_del_carro(navegador, taller, variante):
    _agregar(navegador, variante, 60)
    variante.activa = False
    variante.save()
    respuesta = navegador.get(reverse("portal:solicitar"))
    assert respuesta.context["lineas_carro"] == []
    assert "ya no están disponibles" in respuesta.content.decode()


def test_carro_ignora_datos_de_sesion_mal_formados(navegador, taller, variante):
    sesion = navegador.session
    sesion[carro_sesion.CLAVE_SESION] = {"x": 3, str(variante.pk): "50", "99": -1}
    sesion.save()
    assert navegador.get(reverse("portal:solicitar")).context["lineas_carro"] == []


def test_las_vistas_del_carro_solo_aceptan_post(navegador, variante):
    assert navegador.get(reverse("portal:carro_agregar")).status_code == 405
    assert navegador.get(reverse("portal:carro_actualizar")).status_code == 405
    assert navegador.get(reverse("portal:carro_quitar", args=[variante.pk])).status_code == 405


@pytest.mark.parametrize("rol", [Rol.DUENO, Rol.ADMINISTRACION, Rol.OPERARIO, Rol.CONSUMIDOR])
def test_carro_negado_a_otros_roles(client, crear_usuario, con_totp, variante, rol):
    usuario = crear_usuario(rol=rol)
    if usuario.exige_segundo_factor:
        con_totp(usuario)  # sin TOTP el middleware lo envía a activarlo antes del 403
    client.force_login(usuario)
    assert (
        client.post(
            reverse("portal:carro_agregar"), {"variante": variante.pk, "cantidad": 50}
        ).status_code
        == 403
    )
    assert client.post(reverse("portal:carro_quitar", args=[variante.pk])).status_code == 403


# --- Envío (HU-02 con el carro)


def test_enviar_el_carro_crea_la_solicitud_y_lo_vacia(navegador, taller, empresa, variante):
    _agregar(navegador, variante, 60)
    respuesta = _enviar(navegador)
    pedido = Pedido.objects.get()
    assert respuesta.redirect_chain[-1][0] == reverse("portal:solicitud", args=[pedido.numero])
    assert f"Solicitud N° {pedido.numero} enviada" in respuesta.content.decode()
    assert (pedido.cliente, pedido.canal) == (empresa, Canal.PORTAL)
    assert pedido.estado == EstadoPedido.PENDIENTE_REVISION
    assert pedido.lineas.get().precio_neto == Decimal("10000.00")
    assert navegador.get(reverse("portal:solicitar")).context["lineas_carro"] == []


def test_doble_envio_no_duplica(navegador, taller, variante):
    _agregar(navegador, variante, 60)
    clave = uuid.uuid4()
    _enviar(navegador, clave)
    respuesta = _enviar(navegador, clave)  # el carro ya está vacío: el servicio devuelve el mismo
    assert Pedido.objects.count() == 1
    assert "ya estaba enviada" in respuesta.content.decode()


def test_bajo_el_minimo_no_se_envia(navegador, taller, variante):
    _agregar(navegador, variante, 42)
    pagina = navegador.get(reverse("portal:solicitar"))
    assert pagina.context["falta_para_minimo"] == 8
    assert pagina.context["puede_enviar"] is False
    assert "Te faltan 8 correas" in pagina.content.decode()
    respuesta = _enviar(navegador)
    assert "mínimo para empresas" in respuesta.content.decode()
    assert not Pedido.objects.exists()


def test_carro_vacio_no_se_envia(navegador, taller):
    respuesta = _enviar(navegador)
    assert "al menos una línea" in respuesta.content.decode()
    assert not Pedido.objects.exists()


def test_precio_inyectado_en_el_envio_se_ignora(navegador, taller, variante):
    _agregar(navegador, variante, 60)
    _enviar(navegador, **{"precio_neto": "1", "lineas-0-precio_neto": "1", "cliente": "999"})
    assert LineaPedido.objects.get().precio_neto == Decimal("10000.00")


def test_la_pagina_del_carro_no_muestra_precios(navegador, taller, variante):
    _agregar(navegador, variante, 60)
    contenido = navegador.get(reverse("portal:solicitar")).content.decode()
    principal = contenido[contenido.index("<main") : contenido.index("</main>")]
    assert "precio" not in principal.lower()
    assert not re.search(r"\$\s?\d", principal)


def test_consultas_del_carro_no_crecen_con_los_productos(navegador, taller, catalogo):
    variantes = list(Variante.objects.filter(producto=catalogo["C4-L"]).order_by("pk"))
    _agregar(navegador, variantes[0], 60)
    with CaptureQueriesContext(connection) as uno:
        navegador.get(reverse("portal:solicitar"))
    for variante in variantes[1:10]:
        _agregar(navegador, variante, 6)
    with CaptureQueriesContext(connection) as diez:
        navegador.get(reverse("portal:solicitar"))
    assert len(diez) == len(uno), [consulta["sql"] for consulta in diez.captured_queries]
