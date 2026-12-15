"""Propiedades del motor de reorden y compra sugerida (02_ALGORITMOS.md §6, HU-14 y HU-15)."""

from dataclasses import replace
from datetime import date, timedelta
from decimal import Decimal

from hypothesis import given, settings
from hypothesis import strategies as st

from motores.reorden import CondicionCompra, calcular_reorden

HOY = date(2026, 9, 1)

cantidades = st.integers(min_value=0, max_value=400).map(Decimal)
dias = st.integers(min_value=-5, max_value=80)
movimientos = st.dictionaries(dias.map(lambda d: HOY + timedelta(days=d)), cantidades, max_size=12)
opcional = st.none() | st.integers(min_value=-50, max_value=500).map(Decimal)


@st.composite
def escenarios(draw):
    condicion = CondicionCompra(
        "Curtiembre",
        draw(st.integers(min_value=0, max_value=30)),
        Decimal(draw(st.integers(min_value=1, max_value=60))),
        Decimal(draw(st.integers(min_value=1, max_value=200_000))),
        draw(opcional),
        draw(st.none() | st.integers(min_value=-1_000_000, max_value=20_000_000).map(Decimal)),
    )
    return {
        "hoy": HOY,
        "disponible": draw(cantidades),
        "consumo_diario": draw(cantidades),
        "consumo_por_dia": draw(movimientos),
        "llegadas": draw(movimientos),
        "condicion": condicion,
        "dias_seguridad": draw(st.integers(min_value=0, max_value=10)),
        "cobertura_dias": draw(st.integers(min_value=0, max_value=60)),
        "espacio_disponible": draw(opcional),
    }


def _es_multiplo(valor, lote):
    return valor % lote == 0


@settings(max_examples=200, deadline=None)
@given(escenarios())
def test_propiedad_compra_en_lotes_dentro_de_los_topes(datos):
    resultado = calcular_reorden(**datos)
    condicion = datos["condicion"]
    lote = condicion.lote_minimo
    assert resultado == calcular_reorden(**datos)
    assert resultado.cantidad_objetivo >= 0
    assert resultado.cantidad_posible >= 0
    assert _es_multiplo(resultado.cantidad_objetivo, lote)
    assert _es_multiplo(resultado.cantidad_posible, lote)
    assert resultado.cantidad_posible <= resultado.cantidad_objetivo
    if datos["espacio_disponible"] is not None:
        assert resultado.cantidad_posible <= max(Decimal(0), datos["espacio_disponible"])
    if condicion.tope_unidades is not None:
        assert resultado.cantidad_posible <= max(Decimal(0), condicion.tope_unidades)
    if condicion.credito_disponible is not None:
        assert resultado.costo_neto <= max(Decimal(0), condicion.credito_disponible)
    assert resultado.costo_neto == resultado.cantidad_posible * condicion.precio_neto
    assert resultado.punto_reorden == datos["consumo_diario"] * (
        condicion.plazo_dias + datos["dias_seguridad"]
    )
    # Sin topes que la recorten, la compra sugerida es la objetivo.
    if not resultado.restricciones:
        assert resultado.cantidad_posible == resultado.cantidad_objetivo


@settings(max_examples=200, deadline=None)
@given(escenarios())
def test_propiedad_la_compra_objetivo_cubre_la_necesidad_con_el_menor_lote(datos):
    """Comprar el objetivo deja saldo no negativo al cierre de la cobertura, y un lote menos no."""
    resultado = calcular_reorden(**datos)
    condicion = datos["condicion"]
    hasta = HOY + timedelta(days=condicion.plazo_dias + datos["cobertura_dias"])
    saldo = datos["disponible"]
    for dia in datos["consumo_por_dia"].keys() | datos["llegadas"].keys():
        if HOY <= dia <= hasta:
            saldo += datos["llegadas"].get(dia, 0) - datos["consumo_por_dia"].get(dia, 0)
    assert saldo + resultado.cantidad_objetivo >= 0
    if resultado.cantidad_objetivo:
        assert saldo + resultado.cantidad_objetivo - condicion.lote_minimo < 0


@settings(max_examples=200, deadline=None)
@given(
    escenarios(),
    st.integers(min_value=0, max_value=80).map(lambda d: HOY + timedelta(days=d)),
    st.integers(min_value=1, max_value=300).map(Decimal),
)
def test_propiedad_mas_demanda_nunca_reduce_la_compra(datos, dia, extra):
    antes = calcular_reorden(**datos)
    consumo = dict(datos["consumo_por_dia"])
    consumo[dia] = consumo.get(dia, Decimal(0)) + extra
    despues = calcular_reorden(**{**datos, "consumo_por_dia": consumo})
    assert despues.cantidad_objetivo >= antes.cantidad_objetivo
    assert despues.cantidad_posible >= antes.cantidad_posible
    # Un quiebre que ya existía no se posterga con más consumo.
    if antes.fecha_quiebre is not None:
        assert despues.fecha_quiebre is not None
        assert despues.fecha_quiebre <= antes.fecha_quiebre
    if antes.requiere_alerta:
        assert despues.requiere_alerta


@settings(max_examples=150, deadline=None)
@given(escenarios(), st.integers(min_value=1, max_value=300).map(Decimal))
def test_propiedad_mas_stock_nunca_aumenta_la_compra(datos, extra):
    antes = calcular_reorden(**datos)
    despues = calcular_reorden(**{**datos, "disponible": datos["disponible"] + extra})
    assert despues.cantidad_objetivo <= antes.cantidad_objetivo


@settings(max_examples=150, deadline=None)
@given(escenarios(), st.integers(min_value=0, max_value=300).map(Decimal))
def test_propiedad_menos_espacio_nunca_aumenta_la_compra(datos, espacio):
    holgado = calcular_reorden(**{**datos, "espacio_disponible": espacio + 100})
    estrecho = calcular_reorden(**{**datos, "espacio_disponible": espacio})
    assert estrecho.cantidad_posible <= holgado.cantidad_posible
    sin_credito = replace(datos["condicion"], credito_disponible=Decimal(0))
    assert calcular_reorden(**{**datos, "condicion": sin_credito}).cantidad_posible == 0
