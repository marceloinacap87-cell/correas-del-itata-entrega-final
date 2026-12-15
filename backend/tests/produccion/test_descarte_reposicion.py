"""Cambio 3: las correas descartadas se vuelven a cortar.

Un descarte no reduce lo que el lote debe completar: las descartadas vuelven a quedar por
cortar en la primera estación y recorren de nuevo todas las estaciones. La reserva de esas
correas no se libera (la merma medida ya registró la pérdida); el recorte consume con la
regla vigente: reserva, luego stock libre real y el resto en `sin_cubrir`, con alerta.
"""

from decimal import Decimal
from io import StringIO
from uuid import uuid4

import pytest
from django.core.management import call_command
from django.urls import reverse
from django.utils import timezone

from apps.compras import abastecimiento
from apps.compras.models import AlertaAbastecimiento
from apps.cuentas.models import Bitacora
from apps.inventario.models import EstadoReserva, Reserva, TipoMovimiento
from apps.inventario.movimientos import registrar_movimiento
from apps.planificacion.models import Estacion
from apps.produccion.avances import calcular_saldos, registrar_avance
from apps.produccion.defectos import registrar_defecto
from apps.produccion.models import EstadoProduccion, ResolucionDefecto, TipoAvance
from apps.produccion.recepciones import lote_recibido
from apps.ventas.despachos import saldos_despacho
from apps.ventas.models import Pedido
from motores.proyeccion import desplazar_mes

from . import test_merma_reserva as base

escenario = base.escenario
_invariantes = base._invariantes

pytestmark = pytest.mark.django_db


def _estaciones(*pks):
    return [Estacion(pk=pk, nombre=f"E{pk}", orden=pk) for pk in pks]


def _totales(**valores):
    """`e1_inicio=5` → {(1, "inicio"): 5}."""
    salida = {}
    for clave, total in valores.items():
        estacion, tipo = clave.split("_")
        salida[int(estacion[1:]), tipo] = total
    return salida


def test_saldos_reponen_las_descartadas_en_la_primera_estacion():
    estaciones = _estaciones(1, 2)
    totales = _totales(e1_inicio=10, e1_termino=10, e2_inicio=10, e2_termino=8)
    primera, segunda = calcular_saldos(10, estaciones, totales, {2: 2})
    # Las 2 descartadas en la segunda estación vuelven a la primera.
    assert primera.por_iniciar == 2 and primera.pendientes_de_inicio == 2
    assert not primera.completada and not segunda.completada
    totales.update(_totales(e1_inicio=12, e1_termino=12))
    primera, segunda = calcular_saldos(10, estaciones, totales, {2: 2})
    assert primera.completada and segunda.por_iniciar == 2
    totales.update(_totales(e2_inicio=12, e2_termino=10))
    primera, segunda = calcular_saldos(10, estaciones, totales, {2: 2})
    assert segunda.completada and segunda.terminadas == 10


def test_descarte_en_la_primera_estacion_vuelve_a_iniciarse_alli():
    estaciones = _estaciones(1, 2)
    (primera, _) = calcular_saldos(10, estaciones, _totales(e1_inicio=10, e1_termino=7), {1: 3})
    assert primera.en_curso == 0 and primera.por_iniciar == 3
    assert not primera.completada
    (primera, _) = calcular_saldos(10, estaciones, _totales(e1_inicio=13, e1_termino=10), {1: 3})
    assert primera.completada and primera.por_iniciar == 0


def test_descarte_ignora_estaciones_inactivas():
    (unica,) = calcular_saldos(5, _estaciones(1), _totales(e1_inicio=5, e1_termino=5), {9: 2})
    assert unica.completada


@pytest.fixture
def dos_estaciones(escenario):
    costura = Estacion.objects.create(nombre="Costura", orden=2, responsable=escenario["operario"])
    return {**escenario, "costura": costura}


def _avance(datos, estacion, tipo, cantidad):
    return registrar_avance(
        usuario=datos["operario"],
        codigo=datos["lote"].codigo_qr,
        estacion_id=estacion.pk,
        tipo=tipo,
        cantidad=cantidad,
        clave=uuid4(),
    )


def _entrada(datos, cantidad):
    registrar_movimiento(
        usuario=datos["dueno"],
        material_id=datos["material"].pk,
        tipo=TipoMovimiento.ENTRADA,
        cantidad=Decimal(cantidad),
        clave=uuid4(),
        referencia="Entrada manual",
    )


def _descartar_en_costura(datos, merma="1"):
    return registrar_defecto(
        usuario=datos["operario"],
        codigo=datos["lote"].codigo_qr,
        estacion_id=datos["costura"].pk,
        causa="Costura torcida",
        cantidad=1,
        resolucion=ResolucionDefecto.DESCARTAR,
        clave=uuid4(),
        material_id=datos["material"].pk,
        merma=Decimal(merma),
    )


def _hasta_descarte_en_costura(datos, entrada):
    _avance(datos, datos["corte"], TipoAvance.TERMINO, 20)  # Consume las 20 reservadas.
    _entrada(datos, entrada)
    _avance(datos, datos["costura"], TipoAvance.INICIO, 20)
    _descartar_en_costura(datos)
    _avance(datos, datos["costura"], TipoAvance.TERMINO, 19)
    datos["lote"].refresh_from_db()
    assert datos["lote"].estado == EstadoProduccion.EN_CURSO


def _recortar(datos):
    _avance(datos, datos["corte"], TipoAvance.INICIO, 1)
    _avance(datos, datos["corte"], TipoAvance.TERMINO, 1)
    _avance(datos, datos["costura"], TipoAvance.INICIO, 1)
    _avance(datos, datos["costura"], TipoAvance.TERMINO, 1)


def test_recorte_tras_descarte_en_costura_usa_stock_libre(dos_estaciones):
    datos = dos_estaciones
    material = datos["material"]
    _hasta_descarte_en_costura(datos, "3")  # Físico 3, la merma deja 2 libres.
    pedido = Pedido.objects.get(pk=datos["pedido"].pk)
    (saldo,) = saldos_despacho(pedido)
    assert saldo.terminadas == 19
    _recortar(datos)
    reserva = Reserva.objects.get(pedido=pedido)
    material.refresh_from_db()
    assert reserva.consumida == 20 and reserva.recuperada == 1 and reserva.faltante == 0
    assert reserva.estado == EstadoReserva.CONSUMIDA
    assert material.stock_fisico == 1
    datos["lote"].refresh_from_db()
    assert datos["lote"].estado == EstadoProduccion.TERMINADO
    lote_recibido(datos["lote"], conformes=20)
    (saldo,) = saldos_despacho(pedido)
    assert saldo.terminadas == 20 and saldo.disponibles == 20
    _invariantes(material)


def test_recorte_sin_material_queda_como_faltante_con_alerta(dos_estaciones):
    datos = dos_estaciones
    material = datos["material"]
    _hasta_descarte_en_costura(datos, "1")  # La merma de 1 deja el físico en 0.
    _recortar(datos)
    reserva = Reserva.objects.get(pedido=datos["pedido"])
    assert reserva.sin_cubrir == 1 and reserva.faltante == 1
    assert Bitacora.objects.filter(accion="corte_sin_reserva", entidad_id=reserva.pk).exists()
    assert AlertaAbastecimiento.objects.filter(material=material, cerrada_en=None).exists()
    datos["lote"].refresh_from_db()
    assert datos["lote"].estado == EstadoProduccion.TERMINADO
    _invariantes(material)


def test_descarte_en_corte_mantiene_la_reserva_para_el_recorte(escenario):
    material = escenario["material"]
    # Sin stock libre: la merma de 0,50 se descuenta de la reserva del pedido.
    registrar_defecto(
        usuario=escenario["operario"],
        codigo=escenario["lote"].codigo_qr,
        estacion_id=escenario["corte"].pk,
        causa="Corte desviado",
        cantidad=2,
        resolucion=ResolucionDefecto.DESCARTAR,
        clave=uuid4(),
        material_id=material.pk,
        merma=Decimal("0.50"),
    )
    reserva = Reserva.objects.get(pedido=escenario["pedido"])
    assert reserva.liberada == 0 and reserva.pendiente == Decimal("19.50")
    _avance(escenario, escenario["corte"], TipoAvance.TERMINO, 18)
    _avance(escenario, escenario["corte"], TipoAvance.INICIO, 2)
    _avance(escenario, escenario["corte"], TipoAvance.TERMINO, 2)
    reserva.refresh_from_db()
    # 19,50 de la reserva y 0,50 sin cubrir: la merma ya se llevó ese material.
    assert reserva.consumida == Decimal("19.50") and reserva.sin_cubrir == Decimal("0.50")
    assert reserva.estado == EstadoReserva.CONSUMIDA
    _invariantes(material)


def test_detalle_de_orden_y_gantt_siguen_respondiendo(client, dos_estaciones):
    datos = dos_estaciones
    _hasta_descarte_en_costura(datos, "3")
    client.force_login(datos["dueno"])
    detalle = client.get(reverse("produccion:detalle", args=[datos["orden"].numero]))
    assert detalle.status_code == 200
    assert client.get(reverse("planificacion:gantt")).status_code in (200, 302)


def test_reorden_de_compras_usa_el_disponible_real(monkeypatch):
    monkeypatch.delenv("CLAVE_DEMO", raising=False)
    call_command("cargar_caso", forzar=True, stdout=StringIO())
    pedido = Pedido.objects.order_by("numero").first()
    material = abastecimiento.Material.objects.get(codigo="CUE-CAF")
    abastecimiento.Material.objects.filter(pk=material.pk).update(
        stock_fisico=material.stock_reservado + 10
    )
    Reserva.objects.create(
        pedido=pedido,
        material=material,
        cantidad=1,
        consumida=1,
        sin_cubrir=4,
        estado=EstadoReserva.CONSUMIDA,
    )
    vistos = []
    original = abastecimiento.calcular_reorden

    def espiar(**datos):
        vistos.append(datos["disponible"])
        return original(**datos)

    monkeypatch.setattr(abastecimiento, "calcular_reorden", espiar)
    hoy = timezone.localdate()
    inicio = hoy.replace(day=1)
    mensual = {desplazar_mes(inicio, i): Decimal(100) for i in range(5)}
    simulaciones = abastecimiento.simular_reordenes(
        hoy, mensual, {"CUE-CAF": Decimal("0.04")}, incluir_sin_riesgo=True
    )
    assert simulaciones and vistos
    assert set(vistos) == {Decimal(6)}  # 10 libres registrados − 4 cortados sin existencia.
    Reserva.objects.filter(material=material).update(sin_cubrir=20)
    vistos.clear()
    abastecimiento.simular_reordenes(
        hoy, mensual, {"CUE-CAF": Decimal("0.04")}, incluir_sin_riesgo=True
    )
    assert set(vistos) == {Decimal(0)}  # El motor nunca recibe un saldo negativo.
