"""Propiedades del motor de promesa (02_ALGORITMOS.md §2, HU-23).

Las pruebas de referencia están en `test_promesa.py`; aquí Hypothesis genera colas al azar
para comprobar las propiedades que el documento exige al motor.
"""

from datetime import datetime, time, timedelta
from decimal import Decimal

from hypothesis import given, settings
from hypothesis import strategies as st

from motores.capacidad import Calendario, Parametros, Tiempo
from motores.promesa import ConfiguracionPromesa, PedidoPlan, programar

PARAMETROS = Parametros(480, Decimal(1), 0, 0, 0, frozenset())
CONFIG = ConfiguracionPromesa(time(8), 50, 4, time(14), 200)
AHORA = datetime(2026, 11, 9, 8)
TIEMPOS = [
    Tiempo("Corte", 1, "Luis", "C4-L", Decimal(120)),
    Tiempo("Corte", 1, "Luis", "C3-L", Decimal(90)),
    Tiempo("Costura", 2, "Daniela", "C4-L", Decimal(200)),
    Tiempo("Costura", 2, "Daniela", "C3-L", Decimal(150)),
]

lineas = st.lists(
    st.tuples(st.sampled_from(["C4-L", "C3-L"]), st.integers(min_value=1, max_value=160)),
    min_size=1,
    max_size=2,
).map(tuple)
dias = st.integers(min_value=0, max_value=40)


@st.composite
def colas(draw):
    """Entre 1 y 4 pedidos con fechas comprometidas y, a veces, material que llega después."""
    cantidad = draw(st.integers(min_value=1, max_value=4))
    pedidos = []
    for numero in range(1, cantidad + 1):
        llegada = draw(st.none() | dias)
        pedidos.append(
            PedidoPlan(
                numero,
                draw(lineas),
                AHORA.date() + timedelta(days=draw(dias)),
                material_desde=None if llegada is None else AHORA.date() + timedelta(days=llegada),
                material_limitante="" if llegada is None else "CUERO",
            )
        )
    return pedidos


def _programar(pedidos):
    return programar(pedidos, TIEMPOS, PARAMETROS, Calendario(), CONFIG, AHORA)


@settings(max_examples=60, deadline=None)
@given(colas())
def test_propiedad_determinista_y_conserva_cantidades(pedidos):
    primero = _programar(pedidos)
    assert primero == _programar(list(reversed(pedidos)))
    for pedido in pedidos:
        resultado = primero[pedido.numero]
        assert sum(lote.cantidad for lote in resultado.lotes) == sum(c for _, c in pedido.lineas)
        assert all(1 <= lote.cantidad <= CONFIG.lote_max for lote in resultado.lotes)
        assert resultado.fecha_entrega >= AHORA.date()
        assert all(lote.entrega <= resultado.fecha_entrega for lote in resultado.lotes)


@settings(max_examples=60, deadline=None)
@given(colas())
def test_propiedad_ningun_corte_empieza_antes_del_material(pedidos):
    resultados = _programar(pedidos)
    for pedido in pedidos:
        if pedido.material_desde is None:
            continue
        for lote in resultados[pedido.numero].lotes:
            assert lote.inicio.date() >= pedido.material_desde
            assert lote.inicio.time() >= CONFIG.inicio_jornada


@settings(max_examples=60, deadline=None)
@given(colas(), lineas)
def test_propiedad_agregar_un_pedido_no_adelanta_la_cola_previa(pedidos, nuevas):
    # El pedido nuevo va al final de la cola: fecha posterior y número mayor (RN-07).
    ultima = max(p.fecha for p in pedidos if p.fecha is not None)
    nuevo = PedidoPlan(99, nuevas, ultima + timedelta(days=1))
    base = _programar(pedidos)
    con_nuevo = _programar([*pedidos, nuevo])
    for pedido in pedidos:
        assert con_nuevo[pedido.numero].fecha_entrega >= base[pedido.numero].fecha_entrega
        assert con_nuevo[pedido.numero] == base[pedido.numero]
