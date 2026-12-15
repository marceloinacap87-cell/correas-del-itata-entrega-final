"""Referencia de estacionalidad y error de la Tabla B.8."""

from datetime import date
from decimal import Decimal

import pytest

from motores.proyeccion import desplazar_mes, proyectar_demanda

SERIE = [
    405,
    360,
    420,
    445,
    515,
    415,
    410,
    605,
    890,
    610,
    675,
    950,
    760,
    640,
    785,
    820,
    910,
    730,
    720,
    1065,
    1725,
    1085,
    1240,
    1610,
    1220,
    980,
    1280,
    1280,
    1340,
    1040,
    1040,
    1520,
    2220,
    1400,
]


def _historial(serie):
    return {desplazar_mes(date(2024, 1, 1), i): cantidad for i, cantidad in enumerate(serie)}


def test_referencia_tabla_b8():
    # Proyectar a enero de 2026 usando los últimos tres meses reales de 2025.
    enero = proyectar_demanda(_historial(SERIE[:24]), meses=1).mensual[date(2026, 1, 1)]
    assert abs(enero - Decimal("734.64")) < Decimal("0.1")
    assert abs((1220 - enero) / 1220 * 100 - Decimal("39.8")) < Decimal("0.1")
    errores = []
    for i, real in enumerate(SERIE[24:], start=24):
        estimado = next(iter(proyectar_demanda(_historial(SERIE[:i]), meses=1).mensual.values()))
        errores.append(abs(estimado - real) / real)
    assert abs(sum(errores) * 10 - Decimal("10.4")) < Decimal("0.5")
    resultado = proyectar_demanda(_historial(SERIE), meses=3)
    assert list(resultado.mensual) == [date(2026, 11, 1), date(2026, 12, 1), date(2027, 1, 1)]
    assert resultado.mensual[date(2026, 12, 1)] > resultado.mensual[date(2026, 11, 1)]
    assert resultado.meses_con_error == 12


def test_historial_insuficiente_o_con_hueco_reciente():
    with pytest.raises(ValueError, match="al menos 24 meses"):
        proyectar_demanda(_historial(SERIE[:23]))
    historial = _historial(SERIE)
    del historial[date(2026, 9, 1)]
    with pytest.raises(ValueError, match="tres meses consecutivos"):
        proyectar_demanda(historial)


def test_demanda_plana_se_mantiene_y_su_error_es_cero():
    resultado = proyectar_demanda(_historial([100] * 30))
    assert set(resultado.mensual.values()) == {Decimal(100)}
    assert resultado.mape == 0
