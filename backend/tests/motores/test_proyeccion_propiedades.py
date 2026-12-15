"""Propiedades del motor de proyección (02_ALGORITMOS.md §5, HU-19)."""

from datetime import date
from decimal import Decimal

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from motores.proyeccion import desplazar_mes, proyectar_demanda

INICIO = date(2024, 1, 1)


def _historial(serie):
    return {desplazar_mes(INICIO, i): cantidad for i, cantidad in enumerate(serie)}


series = st.lists(st.integers(min_value=1, max_value=5000), min_size=24, max_size=40)
horizontes = st.integers(min_value=1, max_value=14)


@settings(max_examples=80, deadline=None)
@given(series, horizontes)
def test_propiedad_pronostico_no_negativo_y_determinista(serie, meses):
    historial = _historial(serie)
    primero = proyectar_demanda(historial, meses=meses)
    segundo = proyectar_demanda(dict(reversed(list(historial.items()))), meses=meses)
    assert primero == segundo
    assert len(primero.mensual) == meses
    assert list(primero.mensual) == [desplazar_mes(max(historial), i) for i in range(1, meses + 1)]
    assert all(valor >= 0 for valor in primero.mensual.values())
    assert primero.mape is None or primero.mape >= 0
    assert 0 <= primero.meses_con_error <= 12


@settings(max_examples=50, deadline=None)
@given(series, st.integers(min_value=2, max_value=9))
def test_propiedad_escalar_la_demanda_escala_el_pronostico(serie, factor):
    """El método es lineal: k veces la demanda da k veces el pronóstico y el mismo MAPE."""
    base = proyectar_demanda(_historial(serie), meses=6)
    escalado = proyectar_demanda(_historial([valor * factor for valor in serie]), meses=6)
    for periodo, valor in base.mensual.items():
        assert abs(escalado.mensual[periodo] - valor * factor) <= Decimal("1e-15") * (
            1 + valor * factor
        )
    if base.mape is not None:
        assert escalado.mape is not None
        assert abs(escalado.mape - base.mape) < Decimal("1e-15")


@settings(max_examples=40, deadline=None)
@given(st.integers(min_value=1, max_value=5000), st.integers(min_value=24, max_value=40))
def test_propiedad_demanda_constante_se_mantiene(valor, largo):
    resultado = proyectar_demanda(_historial([valor] * largo), meses=4)
    assert all(abs(f - valor) < Decimal("1e-20") for f in resultado.mensual.values())
    assert resultado.mape == 0


@settings(max_examples=60, deadline=None)
@given(st.lists(st.integers(min_value=0, max_value=50), min_size=24, max_size=30))
def test_propiedad_con_ceros_nunca_da_negativos(serie):
    """Con meses en cero el motor puede rechazar la serie, pero nunca devuelve negativos."""
    try:
        resultado = proyectar_demanda(_historial(serie), meses=3)
    except ValueError:
        return
    assert all(valor >= 0 for valor in resultado.mensual.values())


def test_horizonte_no_positivo_se_rechaza():
    with pytest.raises(ValueError, match="positivo"):
        proyectar_demanda(_historial([100] * 24), meses=0)
