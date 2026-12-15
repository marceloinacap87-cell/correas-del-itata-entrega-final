from collections import Counter
from decimal import Decimal

from hypothesis import given
from hypothesis import strategies as st

from motores.corte import LineaCorte, ParametrosCorte, sugerir_corte


def test_referencia_mil_correas_de_cuatro_cm():
    lineas = [
        LineaCorte(4, "negro", largo, cantidad)
        for largo, cantidad in [(90, 150), (100, 350), (110, 300), (120, 200)]
    ]
    (grupo,) = sugerir_corte(lineas, ParametrosCorte())
    assert sum(columna.cantidad for columna in grupo.columnas) == 500
    assert grupo.correas_por_piel == Decimal("30")
    assert grupo.pieles_base == 34
    assert grupo.pieles_estimadas == Decimal("35.70")


@given(
    st.lists(
        st.tuples(
            st.sampled_from([3, 4]),
            st.sampled_from(["negro", "cafe"]),
            st.integers(70, 160),
            st.integers(1, 50),
        ),
        min_size=1,
        max_size=30,
    )
)
def test_conserva_largos_y_cantidades_sin_mezclar_pieles(filas):
    esperado = Counter()
    for ancho, color, largo, cantidad in filas:
        esperado[ancho, color, largo + 12] += cantidad
    calculado = Counter()
    for grupo in sugerir_corte((LineaCorte(*fila) for fila in filas), ParametrosCorte()):
        assert 0 <= grupo.retazo_pct <= 100
        for columna in grupo.columnas:
            assert columna.largo_a_cm + (columna.largo_b_cm or 0) <= 250
            calculado[grupo.ancho_cm, grupo.color, columna.largo_a_cm] += columna.cantidad
            if columna.largo_b_cm is not None:
                calculado[grupo.ancho_cm, grupo.color, columna.largo_b_cm] += columna.cantidad
    assert calculado == esperado
