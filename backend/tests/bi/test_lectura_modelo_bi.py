"""Indicadores que leen del modelo BI (CA-101.6) y rutas antiguas de análisis (CA-102.5)."""

from datetime import date, datetime, time, timedelta
from decimal import Decimal
from uuid import uuid4

import pytest
import time_machine
from django.db.models import Sum
from django.urls import reverse
from django.utils import timezone

from apps.bi.carga import cargar
from apps.bi.consultas import carga_que_cubre, entregas_mensuales
from apps.bi.models import HechoDespacho
from apps.cuentas.models import Rol
from apps.indicadores.analitica import tablero as datos_analisis
from apps.indicadores.operacion import correas_entregadas_del_mes
from apps.indicadores.predictivo import serie_desde
from apps.produccion.models import EstadoProduccion, Lote, OrdenTrabajo
from apps.ventas.models import (
    Canal,
    Despacho,
    EstadoDespacho,
    EstadoPedido,
    LineaDespacho,
    LineaPedido,
    MedioDespacho,
    Pedido,
)

pytestmark = pytest.mark.django_db

OCTUBRE = date(2026, 10, 1)
FIN_OCTUBRE = date(2026, 10, 31)


def _entrega(dueno, empresa, variante, numero: int, dia: date, cantidad: int) -> None:
    instante = timezone.make_aware(datetime.combine(dia, time(12, 0)))
    pedido = Pedido.objects.create(
        numero=numero,
        cliente=empresa,
        canal=Canal.PORTAL,
        estado=EstadoPedido.ENTREGADO,
        fecha_comprometida=dia,
    )
    Pedido.objects.filter(pk=pedido.pk).update(creado_en=instante)
    linea = LineaPedido.objects.create(
        pedido=pedido,
        variante=variante,
        cantidad=cantidad,
        precio_neto=Decimal("1000"),
        cantidad_entregada=cantidad,
    )
    orden = OrdenTrabajo.objects.create(
        numero=numero,
        pedido=pedido,
        creada_por=dueno,
        estado=EstadoProduccion.TERMINADO,
        clave_operacion=uuid4(),
    )
    lote = Lote.objects.create(
        orden=orden,
        linea_pedido=linea,
        posicion=1,
        cantidad=cantidad,
        estado=EstadoProduccion.TERMINADO,
    )
    despacho = Despacho.objects.create(
        pedido=pedido,
        fecha=dia,
        medio=MedioDespacho.RETIRO,
        bultos=1,
        estado=EstadoDespacho.ENTREGADO,
        resuelto_en=instante + timedelta(hours=2),
        clave_operacion=uuid4(),
        creado_por=dueno,
    )
    LineaDespacho.objects.create(despacho=despacho, lote=lote, cantidad=cantidad)


@pytest.fixture(autouse=True)
def _reloj():
    """Fija el 15-11-2026: octubre está cerrado y noviembre es el mes en curso."""
    with time_machine.travel("2026-11-15 15:00:00+00:00", tick=False):
        yield


@pytest.fixture
def dueno(crear_usuario, con_totp):
    return con_totp(crear_usuario(rol=Rol.DUENO))


@pytest.fixture
def octubre(dueno, empresa, variante):
    """Dos entregas de octubre (20 + 30 correas) sin carga BI todavía."""
    _entrega(dueno, empresa, variante, 1701, date(2026, 10, 10), 20)
    _entrega(dueno, empresa, variante, 1702, date(2026, 10, 20), 30)


def _cargar_y_marcar(dueno) -> int:
    """Carga octubre en el BI y altera el hecho para distinguir la fuente.

    Si la pantalla mostrara 50 (los registros), estaría recalculando; con 57 lee del modelo.
    """
    cargar(desde=OCTUBRE, hasta=FIN_OCTUBRE, clave=uuid4(), usuario=dueno)
    hecho = HechoDespacho.objects.order_by("pk").first()
    HechoDespacho.objects.filter(pk=hecho.pk).update(unidades_enviadas=hecho.unidades_enviadas + 7)
    return HechoDespacho.objects.aggregate(t=Sum("unidades_enviadas"))["t"]


def test_ca_101_6_consulta_bi_solo_con_carga_que_cubre_el_periodo_cerrado(dueno, octubre):
    """CA-101.6: sin carga no hay lectura del BI; el mes en curso nunca se lee de una carga."""
    assert entregas_mensuales(desde=OCTUBRE, hasta=FIN_OCTUBRE) is None
    cargar(desde=OCTUBRE, hasta=date(2026, 11, 15), clave=uuid4(), usuario=dueno)
    assert carga_que_cubre(OCTUBRE, FIN_OCTUBRE) is not None
    assert entregas_mensuales(desde=OCTUBRE, hasta=FIN_OCTUBRE) == {"2026-10": 50}
    # Noviembre no ha cerrado: lo registrado después de la carga no estaría en los hechos.
    assert carga_que_cubre(date(2026, 11, 1), date(2026, 11, 30)) is None


def test_ca_101_6_tablero_lee_correas_entregadas_del_modelo(client, dueno, octubre):
    """CA-101.6: el tablero usa la consulta BI cuando hay carga y su valor es el del hecho."""
    assert correas_entregadas_del_mes(OCTUBRE, date(2026, 11, 1)) == (50, "Registros de despacho")
    total_bi = _cargar_y_marcar(dueno)
    assert total_bi == 57
    assert correas_entregadas_del_mes(OCTUBRE, date(2026, 11, 1)) == (57, "Modelo BI")
    client.force_login(dueno)
    respuesta = client.get(reverse("tablero"), {"mes": "2026-10"})
    assert respuesta.status_code == 200
    assert respuesta.context["fuente_entregas"] == "Modelo BI"
    # El mes en curso conserva el respaldo transaccional y la pantalla no queda en blanco.
    actual = client.get(reverse("tablero"))
    assert actual.status_code == 200
    assert actual.context["fuente_entregas"] == "Registros de despacho"


def test_ca_101_6_analisis_lee_unidades_entregadas_del_modelo(client, dueno, octubre, variante):
    """CA-101.6: el análisis toma las unidades entregadas del hecho BI; con filtro, respaldo."""
    sin_carga = datos_analisis(usuario=dueno, desde=OCTUBRE, hasta=OCTUBRE)
    assert sin_carga["fuente_entregas"] == "Registros de despacho"
    assert sin_carga["ventas"][0]["entregadas"] == 50
    total_bi = _cargar_y_marcar(dueno)
    datos = datos_analisis(usuario=dueno, desde=OCTUBRE, hasta=OCTUBRE)
    assert datos["fuente_entregas"] == "Modelo BI"
    assert datos["ventas"][0]["entregadas"] == total_bi
    assert datos["resumen"]["entregadas"] == total_bi
    # El neto no está en HechoDespacho: sigue saliendo de las líneas (50 x $1.000).
    assert datos["ventas"][0]["neto_entregado"] == Decimal("50000")
    filtrado = datos_analisis(
        usuario=dueno, desde=OCTUBRE, hasta=OCTUBRE, producto=variante.producto_id
    )
    assert filtrado["fuente_entregas"] == "Registros de despacho"
    assert filtrado["ventas"][0]["entregadas"] == 50
    client.force_login(dueno)
    respuesta = client.get(reverse("analisis"), {"desde": "2026-10", "hasta": "2026-10"})
    assert respuesta.status_code == 200
    assert "Unidades entregadas: Modelo BI" in respuesta.content.decode()


def test_ca_101_6_motor_parte_de_la_serie_del_modelo(dueno, octubre):
    """CA-101.6: la serie «entregas» que alimenta al motor viene del hecho BI si hay carga."""
    serie, _ = serie_desde("entregas", OCTUBRE, OCTUBRE)
    assert serie == {OCTUBRE: Decimal(50)}
    total_bi = _cargar_y_marcar(dueno)
    serie, _ = serie_desde("entregas", OCTUBRE, OCTUBRE)
    assert serie == {OCTUBRE: Decimal(total_bi)}


@pytest.mark.parametrize(
    ("ruta", "area"),
    [("analisis_redirigir_bi", "general"), ("indicadores_redirigir_bi", "produccion")],
)
def test_ca_102_5_rutas_antiguas_redirigen_a_su_pestana_con_el_periodo(client, dueno, ruta, area):
    """CA-102.5: cada ruta antigua del BI redirige (301) a su pestaña y conserva filtros."""
    client.force_login(dueno)
    respuesta = client.get(reverse(ruta), {"desde": "2026-10-01", "hasta": "2026-10-31"})
    assert respuesta.status_code == 301
    destino = respuesta["Location"]
    assert destino.startswith(reverse("bi:panel"))
    assert f"area={area}" in destino
    assert "desde=2026-10-01" in destino and "hasta=2026-10-31" in destino
    assert client.get(destino).status_code == 200


@pytest.mark.parametrize(
    "ruta",
    [
        "tablero",
        "analisis",
        "motor_predictivo",
        "comparacion",
        "calidad_historicos",
        "exportar_historicos",
        "tarifas_laborales",
    ],
)
def test_ca_102_5_pantallas_sin_pestana_equivalente_siguen_respondiendo(client, dueno, ruta):
    """CA-102.5: las pantallas sin equivalente en /bi/ no se redirigen y responden 200."""
    client.force_login(dueno)
    assert client.get(reverse(ruta)).status_code == 200
