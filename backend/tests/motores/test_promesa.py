"""Programación finita, secado y tope de fragua (HU-23)."""

from datetime import date, datetime, time
from decimal import Decimal

from motores.capacidad import Calendario, Parametros, Tiempo
from motores.promesa import ConfiguracionPromesa, PedidoPlan, programar

PARAMETROS = Parametros(480, Decimal(1), 0, 0, 0, frozenset())
CONFIG = ConfiguracionPromesa(time(8), 50, 4, time(14), 200)
AHORA = datetime(2026, 11, 9, 8)


def test_corte_espera_por_materiales_y_respeta_calendario():
    viernes = date(2026, 11, 13)
    pedido = PedidoPlan(
        1, (("C4-L", 50),), None, material_desde=viernes, material_limitante="CUERO"
    )
    resultado = programar(
        [pedido],
        [Tiempo("Corte", 1, "Luis", "C4-L", Decimal(100))],
        PARAMETROS,
        Calendario(feriados=frozenset({viernes})),
        CONFIG,
        AHORA,
    )[1]
    assert resultado.lotes[0].inicio == datetime(2026, 11, 16, 8)
    assert resultado.limitante == "material:CUERO"


def test_tenido_despues_de_las_catorce_reanuda_el_dia_habil_siguiente():
    pedido = PedidoPlan(1, (("C4-L", 50),), None)
    viernes = datetime(2026, 11, 13, 8)
    resultado = programar(
        [pedido],
        [
            Tiempo("Teñido", 1, "Luis", "C4-L", Decimal(840)),
            Tiempo("Costura", 2, "Daniela", "C4-L", Decimal(60)),
        ],
        PARAMETROS,
        Calendario(),
        CONFIG,
        viernes,
    )[1]
    assert resultado.fecha_entrega == date(2026, 11, 16)
    assert resultado.limitante == "secado"


def test_ca02_fraccionar_250_hebillas_requiere_dos_meses():
    pedido = PedidoPlan(1, (("C4-F", 250),), None)
    resultado = programar(
        [pedido],
        [Tiempo("Corte", 1, "Luis", "C4-F", Decimal(100))],
        PARAMETROS,
        Calendario(),
        CONFIG,
        AHORA,
    )[1]
    assert [lote.inicio.month for lote in resultado.lotes] == [11, 11, 11, 11, 12]
    assert resultado.limitante == "tope_fragua"


def test_pedidos_comparten_recurso_sin_adelantar_la_cola_previa():
    previo = PedidoPlan(1, (("C4-L", 100),), date(2026, 11, 12))
    nuevo = PedidoPlan(2, (("C4-L", 50),), date(2026, 11, 13))
    tiempos = [Tiempo("Corte", 1, "Luis", "C4-L", Decimal(960))]
    base = programar([previo], tiempos, PARAMETROS, Calendario(), CONFIG, AHORA)
    ambos = programar([nuevo, previo], tiempos, PARAMETROS, Calendario(), CONFIG, AHORA)
    assert ambos[1] == base[1]
    assert [lote.inicio.day for lote in ambos[1].lotes] == [9, 10]
    assert ambos[2].lotes[0].inicio == datetime(2026, 11, 11, 8)
    assert ambos[2].limitante == "capacidad:Luis"
    assert ambos[2].inicio_por_carga == datetime(2026, 11, 11, 8)


def test_apertura_de_jornada_sin_cola_se_atribuye_al_calendario():
    pedido = PedidoPlan(1, (("C4-L", 50),), None)
    resultado = programar(
        [pedido],
        [Tiempo("Corte", 1, "Luis", "C4-L", Decimal(100))],
        PARAMETROS,
        Calendario(),
        CONFIG,
        datetime(2026, 11, 9, 18),
    )[1]
    assert resultado.lotes[0].inicio == datetime(2026, 11, 10, 8)
    assert resultado.limitante == "calendario"
    assert resultado.inicio_por_carga is None
