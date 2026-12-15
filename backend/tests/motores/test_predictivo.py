from datetime import date
from decimal import Decimal

import pytest
from hypothesis import given
from hypothesis import strategies as st

from motores.predictivo import conciliar, evaluar, pronosticar
from motores.proyeccion import desplazar_mes


def serie(n=36, valor=100):
    return {desplazar_mes(date(2023, 1, 1), i): Decimal(valor) for i in range(n)}


def test_serie_constante_comparacion_y_desempate():
    resultado = evaluar(serie(), horizonte=3)
    assert resultado["metodo"] == "estacional"
    assert all(f["cantidad"] == 100 for f in resultado["pronostico"])
    assert resultado["metricas"][0]["mae"] == 0
    assert resultado["metricas"][0]["casos"] > 0


def test_ceros_sin_mape_ni_division_por_cero():
    r = evaluar(serie(valor=0), horizonte=2)
    assert r["metricas"][0]["wape"] is None
    assert all(f["cantidad"] == 0 for f in r["pronostico"])
    assert any(f["motivo"] for f in r["metricas"] if f["metodo"] == "vigente")


def test_periodo_ausente_no_se_convierte_en_cero():
    datos = serie()
    del datos[date(2024, 6, 1)]
    with pytest.raises(ValueError, match="consecutivos"):
        evaluar(datos)


@pytest.mark.parametrize("valor", [Decimal(-1), Decimal("NaN"), Decimal("Infinity")])
def test_cantidades_invalidas(valor):
    datos = serie()
    datos[min(datos)] = valor
    with pytest.raises(ValueError):
        evaluar(datos)


@pytest.mark.parametrize("horizonte", [0, 7, -1])
def test_horizonte_acotado(horizonte):
    with pytest.raises(ValueError):
        evaluar(serie(), horizonte=horizonte)


def test_24_meses_permiten_proyectar_sin_inventar_validacion():
    r = evaluar(serie(n=24))
    assert r["metodo"] == "estacional"
    assert not r["cortes"]
    assert r["advertencias"]
    assert all(f["inferior"] is None for f in r["pronostico"])


def test_mismos_cortes_y_sin_datos_futuros():
    datos = serie()
    r = evaluar(datos, horizonte=3)
    por_modelo = {}
    for f in r["pruebas"]:
        assert f["origen"] < f["periodo"]
        pasado = {p: q for p, q in datos.items() if p <= f["origen"]}
        pred = pronosticar(pasado, f["metodo"], f["horizonte"], Decimal("0.3"))
        assert pred[-1] == f["estimado"]
        por_modelo.setdefault(f["metodo"], set()).add((f["origen"], f["periodo"]))
    assert len({frozenset(cortes) for cortes in por_modelo.values()}) == 1


def test_conserva_estacionalidad():
    datos = {p: Decimal(p.month * 10) for p in serie()}
    r = evaluar(datos, horizonte=3)
    assert [f["cantidad"] for f in r["pronostico"]] == [10, 20, 30]


def test_conciliacion_ejemplo_y_superacion_de_prevision():
    assert conciliar(Decimal(1000), 200, 500) == (Decimal(300), Decimal(800))
    assert conciliar(Decimal(100), 20, 200) == (Decimal(0), Decimal(200))
    with pytest.raises(ValueError):
        conciliar(Decimal(1), -1, 1)


@given(st.integers(0, 10000), st.integers(0, 10000), st.integers(0, 10000))
def test_propiedad_firme_no_desaparece_y_no_hay_doble_demanda(prevision, entregado, firme):
    adicional, plan = conciliar(Decimal(prevision), entregado, firme)
    assert adicional >= 0 and plan >= firme
    assert plan == max(Decimal(firme), Decimal(prevision - entregado))


@given(st.integers(0, 10000), st.integers(1, 6))
def test_propiedad_pronostico_finito_no_negativo(valor, horizonte):
    r = evaluar(serie(n=26, valor=valor), horizonte=horizonte)
    assert all(f["cantidad"].is_finite() and f["cantidad"] >= 0 for f in r["pronostico"])
