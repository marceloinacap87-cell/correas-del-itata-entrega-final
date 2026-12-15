from decimal import Decimal

from hypothesis import given
from hypothesis import strategies as st

from motores.disponibilidad import consolidar, multiplo_compra


def test_diez_correas_necesitan_cuatro_solo_una_libre():
    filas, faltante, neto = consolidar(Decimal(1), [Decimal(4)], Decimal(0))
    assert filas == [(Decimal(1), Decimal(3))]
    assert faltante == neto == 3


def test_no_repite_hueco_y_no_confunde_compra_con_stock():
    filas, faltante, neto = consolidar(Decimal(-2), [Decimal(3)], Decimal(4))
    assert filas == [(Decimal(0), Decimal(3))]
    assert faltante == 5
    assert neto == 1
    assert multiplo_compra(neto, Decimal(3)) == 3


@given(st.integers(-500, 500), st.lists(st.integers(0, 100), max_size=30), st.integers(0, 500))
def test_conservacion_y_neteo(disponible, necesidades, compras):
    filas, falta, neto = consolidar(
        Decimal(disponible), list(map(Decimal, necesidades)), Decimal(compras)
    )
    assert sum(c for c, _ in filas) <= max(disponible, 0)
    assert all(
        c >= 0 and f >= 0 and c + f == n for (c, f), n in zip(filas, necesidades, strict=True)
    )
    assert falta == max(0, sum(necesidades) - disponible)
    assert neto == max(0, falta - compras)


@given(st.integers(0, 10000), st.integers(1, 100))
def test_multiplo_minimo_que_cubre(cantidad, lote):
    resultado = multiplo_compra(Decimal(cantidad), Decimal(lote))
    assert resultado >= cantidad
    assert resultado % lote == 0
    assert resultado == 0 or resultado - lote < cantidad


def test_rechaza_cantidades_invalidas():
    import pytest

    for cantidad, lote in [
        (Decimal(-1), Decimal(1)),
        (Decimal(1), Decimal(0)),
        (Decimal("NaN"), Decimal(1)),
    ]:
        with pytest.raises(ValueError):
            multiplo_compra(cantidad, lote)
    with pytest.raises(ValueError):
        consolidar(Decimal(1), [Decimal(-1)], Decimal(0))
    with pytest.raises(ValueError):
        consolidar(Decimal("Infinity"), [], Decimal(0))
