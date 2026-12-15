"""Propiedades de la comparación con y sin sistema (02_ALGORITMOS.md §8, HU-58)."""

from datetime import date, time, timedelta
from decimal import Decimal

from hypothesis import given, settings
from hypothesis import strategies as st

from motores.capacidad import Calendario, Parametros, Tiempo
from motores.comparacion import Encargo, Insumo, Medicion, comparar, resumen
from motores.promesa import ConfiguracionPromesa

INICIO = date(2026, 8, 3)
TIEMPOS = [
    Tiempo("Corte", 1, "Luis", "C4-L", Decimal(60)),
    Tiempo("Corte", 1, "Luis", "C3-L", Decimal(45)),
    Tiempo("Costura", 2, "Daniela", "C4-L", Decimal(90)),
    Tiempo("Costura", 2, "Daniela", "C3-L", Decimal(70)),
]
PARAMETROS = Parametros(480, Decimal(1), 0, 0, 0, frozenset({9}))
CONFIG = ConfiguracionPromesa(time(8), 50, 0, time(14), 200)


@st.composite
def series_de_pedidos(draw):
    pedidos = []
    for numero in range(1, draw(st.integers(min_value=1, max_value=6)) + 1):
        ingreso = INICIO + timedelta(days=draw(st.integers(min_value=0, max_value=40)))
        pedidos.append(
            Encargo(
                numero,
                ingreso,
                ingreso + timedelta(days=draw(st.integers(min_value=1, max_value=40))),
                draw(st.sampled_from(["C4-L", "C3-L"])),
                draw(st.integers(min_value=1, max_value=120)),
                {
                    "CUERO": Decimal(draw(st.integers(min_value=0, max_value=8))),
                    "HEBILLA": Decimal(draw(st.integers(min_value=0, max_value=150))),
                },
            )
        )
    return draw(st.permutations(pedidos))


@st.composite
def insumos(draw):
    def insumo(proveedor, maximo, tope):
        plazo = draw(st.integers(min_value=0, max_value=15))
        return Insumo(
            Decimal(draw(st.integers(min_value=0, max_value=maximo))),
            proveedor,
            plazo,
            plazo + draw(st.integers(min_value=0, max_value=10)),
            Decimal(draw(st.integers(min_value=1, max_value=50))),
            Decimal(draw(st.integers(min_value=1, max_value=100_000))),
            draw(st.none() | st.just(tope)),
        )

    return {"CUERO": insumo("Curtiembre", 30, None), "HEBILLA": insumo("Fragua", 300, Decimal(200))}


def _comparar(pedidos, materiales, retraso):
    return comparar(
        pedidos, materiales, TIEMPOS, PARAMETROS, Calendario(), CONFIG, retraso_proveedor=retraso
    )


@settings(max_examples=40, deadline=None)
@given(series_de_pedidos(), insumos(), st.integers(min_value=0, max_value=5))
def test_propiedad_determinista_y_completa(pedidos, materiales, retraso):
    primero = _comparar(pedidos, materiales, retraso)
    assert primero == _comparar(list(reversed(pedidos)), materiales, retraso)
    numeros = sorted(pedido.numero for pedido in pedidos)
    for nombre in ("sin_sistema", "con_sistema"):
        assert sorted(fila.numero for fila in primero[nombre]) == numeros
    por_numero = {pedido.numero: pedido for pedido in pedidos}
    for fila in primero["sin_sistema"]:
        assert fila.prometida == por_numero[fila.numero].solicitada
    for nombre in ("sin_sistema", "con_sistema"):
        for fila in primero[nombre]:
            if fila.entrega is not None:
                assert fila.entrega >= por_numero[fila.numero].ingreso


@settings(max_examples=40, deadline=None)
@given(series_de_pedidos(), insumos(), st.integers(min_value=0, max_value=5))
def test_propiedad_indicadores_en_rango(pedidos, materiales, retraso):
    for filas in _comparar(pedidos, materiales, retraso).values():
        indicadores = resumen(filas)
        _verificar_rangos(indicadores, len(filas))


filas_medidas = st.lists(
    st.builds(
        Medicion,
        st.integers(min_value=1, max_value=999),
        st.dates(date(2026, 1, 1), date(2026, 12, 31)),
        st.none() | st.dates(date(2026, 1, 1), date(2026, 12, 31)),
        st.none() | st.dates(date(2026, 1, 1), date(2027, 3, 31)),
        st.booleans(),
    ),
    max_size=30,
)


@settings(max_examples=200, deadline=None)
@given(filas_medidas)
def test_propiedad_resumen_en_rango_y_determinista(filas):
    indicadores = resumen(filas)
    assert indicadores == resumen(list(reversed(filas)))
    _verificar_rangos(indicadores, len(filas))


def _verificar_rangos(indicadores, total):
    """OTIF se informa en porcentaje (0 a 100); los errores y conteos nunca son negativos."""
    assert indicadores["pedidos"] == total
    entregados = indicadores["entregados"]
    assert isinstance(entregados, int)
    assert 0 <= entregados <= total
    if total == 0:
        assert indicadores["otif_solicitado"] is None
        assert indicadores["otif_prometido"] is None
    else:
        for clave in ("otif_solicitado", "otif_prometido"):
            valor = indicadores[clave]
            assert valor is not None
            assert 0 <= valor <= 100
    error = indicadores["error_medio_dias"]
    assert error is None or error >= 0
    acertadas = indicadores["fechas_acertadas"]
    assert isinstance(acertadas, int)
    assert 0 <= acertadas <= entregados
    faltas = indicadores["faltas_material"]
    assert isinstance(faltas, int)
    assert 0 <= faltas <= total
