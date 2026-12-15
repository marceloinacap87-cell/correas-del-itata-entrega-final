"""Motor de materiales por pedido (HU-09, RN-04). Las pruebas se escribieron antes que el motor."""

from decimal import Decimal

import pytest
from hypothesis import given
from hypothesis import strategies as st

from motores.materiales import Componente, necesidades

# Lista de materiales del caso para C4-L negra y C3-L negra (05_DATOS_SEMILLA.md).
CUERO_C4 = Componente("CUE-NEG", Decimal("0.0368"), Decimal("5"))  # 1 / 27,2 pieles
CUERO_C3 = Componente("CUE-NEG", Decimal("0.0275"), Decimal("5"))  # 1 / 36,3 pieles
HEBILLA = Componente("HEB-EST", Decimal("1"), Decimal("0"))
REMACHES = Componente("REM-PAS", Decimal("2"), Decimal("0"))
RECETAS = {
    "C4-L-negro-100": [CUERO_C4, HEBILLA, REMACHES],
    "C3-L-negro-100": [CUERO_C3, HEBILLA, REMACHES],
}


def test_comprobacion_del_caso_sin_holgura_da_6_9_pieles():
    """150 C4-L + 50 C3-L negras: 150 × 0,0368 + 50 × 0,0275 = 6,895 ≈ 6,9 pieles (Tabla B.12)."""
    sin_holgura = {
        clave: [Componente(c.material, c.cantidad, Decimal(0)) for c in componentes]
        for clave, componentes in RECETAS.items()
    }
    requerido, sin_receta = necesidades(
        [("C4-L-negro-100", 150), ("C3-L-negro-100", 50)], sin_holgura
    )
    assert requerido["CUE-NEG"] == Decimal("6.895")
    assert sin_receta == []


def test_rn04_el_cuero_lleva_5_por_ciento_de_holgura():
    requerido, _ = necesidades([("C4-L-negro-100", 150), ("C3-L-negro-100", 50)], RECETAS)
    assert requerido["CUE-NEG"] == Decimal("6.895") * Decimal("1.05")
    assert requerido["HEB-EST"] == Decimal(200)  # sin holgura
    assert requerido["REM-PAS"] == Decimal(400)


def test_variantes_sin_receta_se_informan_sin_inventar_consumo():
    requerido, sin_receta = necesidades([("C4-L-negro-100", 10), ("C9-X-miel-90", 5)], RECETAS)
    assert sin_receta == ["C9-X-miel-90"]
    assert requerido["HEB-EST"] == Decimal(10)


def test_misma_variante_en_dos_lineas_se_suma():
    requerido, _ = necesidades([("C4-L-negro-100", 30), ("C4-L-negro-100", 20)], RECETAS)
    assert requerido["HEB-EST"] == Decimal(50)


def test_sin_lineas_no_hay_necesidades():
    assert necesidades([], RECETAS) == ({}, [])


def test_cantidades_invalidas_se_rechazan():
    with pytest.raises(ValueError, match="positiva"):
        necesidades([("C4-L-negro-100", 0)], RECETAS)
    with pytest.raises(ValueError, match="holgura"):
        Componente("X", Decimal(1), Decimal("-1"))
    with pytest.raises(ValueError, match="cantidad"):
        Componente("X", Decimal(0), Decimal(0))


# --- Propiedades

claves = st.sampled_from(list(RECETAS))
lineas = st.lists(st.tuples(claves, st.integers(min_value=1, max_value=2000)), max_size=8)


@given(a=lineas, b=lineas)
def test_propiedad_aditiva(a, b):
    """Lo que exigen dos pedidos juntos es la suma de lo que exige cada uno."""
    juntos, _ = necesidades([*a, *b], RECETAS)
    solo_a, _ = necesidades(a, RECETAS)
    solo_b, _ = necesidades(b, RECETAS)
    for material in juntos:
        assert juntos[material] == solo_a.get(material, 0) + solo_b.get(material, 0)


@given(lineas=lineas, factor=st.integers(min_value=1, max_value=10))
def test_propiedad_proporcional(lineas, factor):
    base, _ = necesidades(lineas, RECETAS)
    escalado, _ = necesidades([(c, n * factor) for c, n in lineas], RECETAS)
    assert escalado == {m: v * factor for m, v in base.items()}


@given(lineas=lineas)
def test_propiedad_la_holgura_nunca_reduce_y_nada_es_negativo(lineas):
    con, _ = necesidades(lineas, RECETAS)
    sin_holgura = {
        clave: [Componente(c.material, c.cantidad, Decimal(0)) for c in componentes]
        for clave, componentes in RECETAS.items()
    }
    sin, _ = necesidades(lineas, sin_holgura)
    assert all(valor > 0 for valor in con.values())
    assert all(con[m] >= sin[m] for m in sin)
