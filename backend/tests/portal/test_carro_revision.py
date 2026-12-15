"""HU-03, casos de la revisión: cola con evaluados, tiempos incompletos y reintentos."""

import uuid
from datetime import date, datetime
from decimal import Decimal
from zoneinfo import ZoneInfo

import pytest
import time_machine
from django.urls import reverse

from apps.catalogo.models import Producto, Variante
from apps.cuentas.models import Rol
from apps.planificacion.models import Estacion, ParametrosPlanificacion, TiempoEstandar
from apps.planificacion.services import MUY_GRANDE, SIN_DATOS, estimar_para_carro
from apps.ventas.models import Canal, EstadoPedido, Pedido
from apps.ventas.services import LineaSolicitada, registrar_pedido

pytestmark = pytest.mark.django_db
LUNES = date(2026, 11, 9)
LUNES_SANTIAGO = datetime(2026, 11, 9, 12, tzinfo=ZoneInfo("America/Santiago"))


@pytest.fixture
def taller(catalogo, crear_usuario):
    """Las 8 estaciones del caso con sus tiempos para C4-L y C3-L (05_DATOS_SEMILLA.md)."""
    luis = crear_usuario(rol=Rol.OPERARIO, nombre="Luis Fuentes")
    daniela = crear_usuario(rol=Rol.OPERARIO, nombre="Daniela Toro")
    rodrigo = crear_usuario(rol=Rol.DUENO, nombre="Rodrigo Sepúlveda")
    filas = [
        (1, "Corte", 33, luis, 60),
        (2, "Virado", 55, luis, 0),
        (3, "Descarnado", 55, luis, 0),
        (4, "Perforado", 155, luis, 0),
        (5, "Teñido", 167, luis, 0),
        (6, "Costura", 245, daniela, 60),
        (7, "Remachado", 167, daniela, 0),
        (8, "Control y empaque", 123, rodrigo, 60),
    ]
    for orden, nombre, minutos, responsable, preparacion in filas:
        estacion = Estacion.objects.create(nombre=nombre, orden=orden, responsable=responsable)
        for producto in catalogo.values():
            TiempoEstandar.objects.create(
                estacion=estacion,
                producto=producto,
                minutos_100u=Decimal(minutos),
                preparacion_min=Decimal(preparacion),
                vigente_desde=date(2026, 1, 1),
            )
    return filas


@pytest.fixture
def comprador(crear_usuario, empresa):
    """Usuario cliente empresa de CL-04."""
    return crear_usuario(rol=Rol.CLIENTE_EMPRESA, cliente=empresa, nombre="Pedro Soto")


def _pedido_en_estado(usuario, cliente, variante, cantidad, estado):
    """Registra un pedido y lo deja en el estado indicado, para armar la cola."""
    pedido = registrar_pedido(
        usuario=usuario,
        cliente=cliente,
        canal=Canal.TELEFONO,
        lineas=[LineaSolicitada(variante, cantidad)],
        clave_operacion=uuid.uuid4(),
    ).pedido
    Pedido.objects.filter(pk=pedido.pk).update(estado=estado)
    return pedido


def test_parametros_iniciales_existen_tras_migrar():
    parametros = ParametrosPlanificacion.objects.get(pk=1)
    assert (parametros.jornada_minutos, parametros.eficiencia) == (480, Decimal("0.70"))
    assert parametros.lista_meses_peak() == frozenset({9, 12})


def test_pedido_evaluado_ocupa_capacidad(taller, jefe_comercial, empresa, variante):
    """Un pedido evaluado ya tiene una fecha propuesta: no se ofrece dos veces esa capacidad."""
    antes, _ = estimar_para_carro({"C4-L": 60}, LUNES)
    _pedido_en_estado(jefe_comercial, empresa, variante, 800, EstadoPedido.EVALUADO)
    despues, _ = estimar_para_carro({"C4-L": 60}, LUNES)
    assert despues.fecha_entrega > antes.fecha_entrega


@pytest.mark.parametrize(
    "estado", [EstadoPedido.CANCELADO, EstadoPedido.RECHAZADO, EstadoPedido.ENTREGADO]
)
def test_pedidos_cerrados_no_ocupan_capacidad(taller, jefe_comercial, empresa, variante, estado):
    antes, _ = estimar_para_carro({"C4-L": 60}, LUNES)
    _pedido_en_estado(jefe_comercial, empresa, variante, 800, estado)
    assert estimar_para_carro({"C4-L": 60}, LUNES)[0] == antes


def test_lo_ya_entregado_no_ocupa_cola(taller, jefe_comercial, empresa, variante):
    pedido = _pedido_en_estado(
        jefe_comercial, empresa, variante, 800, EstadoPedido.PARCIALMENTE_DESPACHADO
    )
    con_pendiente, _ = estimar_para_carro({"C4-L": 60}, LUNES)
    pedido.lineas.update(cantidad_entregada=800)
    sin_pendiente, _ = estimar_para_carro({"C4-L": 60}, LUNES)
    assert sin_pendiente.fecha_entrega < con_pendiente.fecha_entrega


def test_producto_con_tiempos_incompletos_no_se_estima(taller, catalogo):
    TiempoEstandar.objects.filter(
        producto=catalogo["C3-L"], estacion__nombre="Control y empaque"
    ).delete()
    estimacion, motivo = estimar_para_carro({"C3-L": 60}, LUNES)
    assert estimacion is None
    assert motivo == SIN_DATOS
    assert estimar_para_carro({"C4-L": 60}, LUNES)[0] is not None


def test_sin_estaciones_no_se_estima(catalogo):
    assert estimar_para_carro({"C4-L": 60}, LUNES) == (None, SIN_DATOS)


def test_estacion_inactiva_no_exige_tiempos(taller, catalogo):
    sin_uso = Estacion.objects.create(nombre="Grabado", orden=9, activa=False)
    assert not TiempoEstandar.objects.filter(estacion=sin_uso).exists()
    assert estimar_para_carro({"C4-L": 60}, LUNES)[0] is not None


def test_pedido_imposible_de_estimar_tiene_su_propio_mensaje(taller):
    ParametrosPlanificacion.objects.filter(pk=1).update(jornada_minutos=1)
    assert estimar_para_carro({"C4-L": 5000}, LUNES) == (None, MUY_GRANDE)


def test_producto_sin_tiempos_no_se_estima(taller):
    nuevo = Producto.objects.create(codigo="C5-X", nombre="Prototipo", ancho_cm=5)
    Variante.objects.create(producto=nuevo, color="negro", largo_cm=100)
    assert estimar_para_carro({"C5-X": 60}, LUNES) == (None, SIN_DATOS)


@time_machine.travel(LUNES_SANTIAGO, tick=False)
def test_reintento_no_vacia_un_carro_nuevo(client, comprador, taller, variante, catalogo):
    client.force_login(comprador)
    client.post(reverse("portal:carro_agregar"), {"variante": variante.pk, "cantidad": 60})
    clave = str(uuid.uuid4())
    client.post(reverse("portal:solicitar"), {"fecha_solicitada": "", "clave_operacion": clave})
    otra = catalogo["C3-L"].variantes.first()
    client.post(reverse("portal:carro_agregar"), {"variante": otra.pk, "cantidad": 55})
    # El navegador reenvía el formulario anterior (misma clave): no debe borrar el carro nuevo.
    respuesta = client.post(
        reverse("portal:solicitar"), {"fecha_solicitada": "", "clave_operacion": clave}, follow=True
    )
    assert "ya estaba enviada" in respuesta.content.decode()
    assert Pedido.objects.count() == 1
    lineas_carro = client.get(reverse("portal:solicitar")).context["lineas_carro"]
    assert [(linea.variante, linea.cantidad) for linea in lineas_carro] == [(otra, 55)]
