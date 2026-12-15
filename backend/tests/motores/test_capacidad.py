"""Motor de capacidad (02_ALGORITMOS.md §1) y estimación gruesa de entrega (HU-03).

Las pruebas se escribieron antes que el motor, como pide CLAUDE.md.
"""

from datetime import date, timedelta
from decimal import Decimal

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from motores.capacidad import (
    Calendario,
    Parametros,
    SinCapacidadError,
    Tiempo,
    Trabajo,
    capacidad_correas,
    carga_por_recurso,
    cuello_de_botella,
    dias_habiles_entre,
    es_habil,
    estimar_entrega,
    minutos_disponibles,
    orden_de_recursos,
    sumar_habiles,
)

# Tabla de estaciones del caso [C] (05_DATOS_SEMILLA.md): mismos tiempos para los 4 productos.
ESTACIONES = [
    (1, "Corte", 33, "luis"),
    (2, "Virado", 55, "luis"),
    (3, "Descarnado", 55, "luis"),
    (4, "Perforado", 155, "luis"),
    (5, "Teñido", 167, "luis"),
    (6, "Costura", 245, "daniela"),
    (7, "Remachado", 167, "daniela"),
    (8, "Control y empaque", 123, "rodrigo"),
]
PRIMERA_DE_CADA_RECURSO = {"Corte", "Costura", "Control y empaque"}
PRODUCTOS = ["C3-L", "C4-L", "C4-D", "C4-F"]


def tiempos_del_caso() -> list[Tiempo]:
    """Tiempos de las 8 estaciones para los 4 productos.

    Lleva 60 min de preparación en la primera estación de cada persona.
    """
    return [
        Tiempo(
            estacion=nombre,
            orden=orden,
            recurso=recurso,
            producto=producto,
            minutos_100u=Decimal(minutos),
            preparacion_min=Decimal(60) if nombre in PRIMERA_DE_CADA_RECURSO else Decimal(0),
        )
        for orden, nombre, minutos, recurso in ESTACIONES
        for producto in PRODUCTOS
    ]


PARAMETROS = Parametros(
    jornada_minutos=480,
    eficiencia=Decimal("0.70"),
    dias_despacho=1,
    cupo_consumidores_semana=46,
    cupo_consumidores_peak=70,
    meses_peak=frozenset({9, 12}),
)
SIN_RESERVA = Parametros(
    jornada_minutos=480,
    eficiencia=Decimal("0.70"),
    dias_despacho=1,
    cupo_consumidores_semana=0,
    cupo_consumidores_peak=0,
    meses_peak=frozenset(),
)
LUNES = date(2026, 11, 9)


# --- Prueba de calibración obligatoria


def test_calibracion_cuello_de_botella_es_luis_con_465_minutos():
    recurso, minutos = cuello_de_botella(tiempos_del_caso(), "C4-L")
    assert recurso == "luis"
    assert minutos == Decimal(465)


def test_calibracion_capacidad_mensual_cerca_de_1603():
    """22 días hábiles × 480 min × 0,70 / 465 min por 100 ≈ 1.590 correas, ±2 % de 1.603."""
    capacidad = capacidad_correas(22, PARAMETROS, tiempos_del_caso(), "C4-L")
    assert capacidad == pytest.approx(Decimal("1589.68"), abs=Decimal("0.01"))
    assert abs(capacidad - 1603) / 1603 <= Decimal("0.02")


def test_carga_por_recurso_incluye_preparacion_una_vez_por_estacion():
    carga = carga_por_recurso(Trabajo({"C4-L": 100}), tiempos_del_caso())
    assert carga == {
        "luis": Decimal(465 + 60),
        "daniela": Decimal(412 + 60),
        "rodrigo": Decimal(123 + 60),
    }
    # Dos productos en el mismo pedido no duplican la preparación.
    mixto = carga_por_recurso(Trabajo({"C4-L": 50, "C3-L": 50}), tiempos_del_caso())
    assert mixto["luis"] == Decimal(465 + 60)


# --- Días hábiles


def test_dias_habiles_con_fin_de_semana_feriado_y_cierre():
    calendario = Calendario(
        feriados=frozenset({date(2026, 11, 11)}),
        excepciones={(date(2026, 11, 12), None): 0},  # taller cerrado
    )
    assert es_habil(LUNES, calendario)
    assert not es_habil(date(2026, 11, 14), calendario)  # sábado
    assert not es_habil(date(2026, 11, 11), calendario)
    assert not es_habil(date(2026, 11, 12), calendario)
    assert sumar_habiles(LUNES, 2, calendario) == date(2026, 11, 13)
    assert dias_habiles_entre(LUNES, date(2026, 11, 16), calendario) == 3


# --- Caso de referencia calculado a mano


def test_pedido_pequeno_sin_cola_recorre_las_tres_personas_en_secuencia():
    """50 C4-L, sin cola, desde el lunes 9-nov.

    Luis: 50 × 4,65 + 60 = 292,5 min. Disponible por día: 480 × 0,70 = 336, menos la reserva de
    consumidores (46 × 4,65 / 5 = 42,78) = 293,22. Termina el martes 10.
    Daniela: 50 × 4,12 + 60 = 266 min; empieza el miércoles 11 y termina ese día.
    Rodrigo: 50 × 1,23 + 60 = 121,5 min; termina el jueves 12. Despacho: viernes 13.
    """
    estimacion = estimar_entrega(
        Trabajo({"C4-L": 50}), [], tiempos_del_caso(), PARAMETROS, Calendario(), LUNES
    )
    assert estimacion.fecha_termino == date(2026, 11, 12)
    assert estimacion.fecha_entrega == date(2026, 11, 13)
    assert estimacion.dias_habiles == 4
    assert estimacion.recurso_limitante == "luis"


def test_orden_de_recursos_sigue_las_estaciones():
    assert orden_de_recursos(tiempos_del_caso()) == ["luis", "daniela", "rodrigo"]


def test_preparacion_solo_en_la_primera_estacion_de_cada_persona():
    """Si alguien pone preparación en otra estación de Luis, no se suma dos veces."""
    tiempos = [
        Tiempo(
            tiempo.estacion,
            tiempo.orden,
            tiempo.recurso,
            tiempo.producto,
            tiempo.minutos_100u,
            Decimal(60) if tiempo.estacion in {"Corte", "Virado"} else tiempo.preparacion_min,
        )
        for tiempo in tiempos_del_caso()
    ]
    assert carga_por_recurso(Trabajo({"C4-L": 100}), tiempos)["luis"] == Decimal(465 + 60)


def test_semana_que_cruza_al_mes_de_peak_usa_el_cupo_del_lunes():
    """La semana del lunes 31-ago no es de peak aunque el viernes ya sea septiembre."""
    lunes_agosto = date(2026, 8, 31)
    viernes_septiembre = date(2026, 9, 4)
    reserva_lunes = minutos_disponibles(
        lunes_agosto, "luis", tiempos_del_caso(), PARAMETROS, Calendario()
    )
    reserva_viernes = minutos_disponibles(
        viernes_septiembre, "luis", tiempos_del_caso(), PARAMETROS, Calendario()
    )
    assert reserva_lunes == reserva_viernes  # misma semana, mismo cupo (46)


def test_manda_la_excepcion_mas_restrictiva():
    martes = date(2026, 11, 10)
    calendario = Calendario(excepciones={(martes, None): 240, (martes, "luis"): 480})
    disponible = minutos_disponibles(martes, "luis", tiempos_del_caso(), PARAMETROS, calendario)
    assert disponible < Decimal(240) * Decimal("0.70")


def test_la_cola_del_caso_atrasa_la_entrega():
    cola = [Trabajo({"C4-L": 150}), Trabajo({"C4-D": 110}), Trabajo({"C3-L": 50})]
    sin_cola = estimar_entrega(
        Trabajo({"C4-L": 100}), [], tiempos_del_caso(), PARAMETROS, Calendario(), LUNES
    )
    con_cola = estimar_entrega(
        Trabajo({"C4-L": 100}), cola, tiempos_del_caso(), PARAMETROS, Calendario(), LUNES
    )
    assert con_cola.fecha_entrega > sin_cola.fecha_entrega
    assert con_cola.carga_minutos["luis"] > sin_cola.carga_minutos["luis"]


def test_peak_reserva_mas_para_consumidores():
    septiembre = date(2026, 9, 7)
    normal = Parametros(**{**PARAMETROS.__dict__, "meses_peak": frozenset()})
    con_peak = estimar_entrega(
        Trabajo({"C4-L": 600}), [], tiempos_del_caso(), PARAMETROS, Calendario(), septiembre
    )
    sin_peak = estimar_entrega(
        Trabajo({"C4-L": 600}), [], tiempos_del_caso(), normal, Calendario(), septiembre
    )
    assert con_peak.fecha_entrega >= sin_peak.fecha_entrega


def test_sin_capacidad_lanza_error():
    cerrado = Parametros(**{**SIN_RESERVA.__dict__, "jornada_minutos": 0})
    with pytest.raises(SinCapacidadError):
        estimar_entrega(Trabajo({"C4-L": 50}), [], tiempos_del_caso(), cerrado, Calendario(), LUNES)


def test_producto_sin_tiempos_lanza_error():
    with pytest.raises(ValueError, match="C9-X"):
        estimar_entrega(
            Trabajo({"C9-X": 50}), [], tiempos_del_caso(), PARAMETROS, Calendario(), LUNES
        )


def test_trabajo_vacio_lanza_error():
    with pytest.raises(ValueError, match="sin correas"):
        Trabajo({})
    with pytest.raises(ValueError, match="positivas"):
        Trabajo({"C4-L": 0})


def test_ausencia_de_una_persona_atrasa_su_trabajo():
    martes = date(2026, 11, 10)
    ausente = Calendario(excepciones={(martes, "luis"): 0})
    base = estimar_entrega(
        Trabajo({"C4-L": 50}), [], tiempos_del_caso(), PARAMETROS, Calendario(), LUNES
    )
    con_ausencia = estimar_entrega(
        Trabajo({"C4-L": 50}), [], tiempos_del_caso(), PARAMETROS, ausente, LUNES
    )
    assert con_ausencia.fecha_entrega > base.fecha_entrega


# --- Propiedades (Hypothesis)

cantidades = st.integers(min_value=1, max_value=600)
productos = st.sampled_from(PRODUCTOS)
trabajos = st.builds(
    lambda producto, cantidad: Trabajo({producto: cantidad}), productos, cantidades
)
colas = st.lists(trabajos, max_size=6)
dias = st.integers(min_value=0, max_value=120).map(
    lambda desplazamiento: date(2026, 1, 5) + timedelta(desplazamiento)
)


def _estimar(nuevo, cola, hoy, calendario=None, parametros=PARAMETROS):
    """Estima con los tiempos del caso; sin calendario, sin feriados ni excepciones."""
    return estimar_entrega(
        nuevo, cola, tiempos_del_caso(), parametros, calendario or Calendario(), hoy
    )


@settings(max_examples=60, deadline=None)
@given(nuevo=trabajos, cola=colas, extra=trabajos, hoy=dias)
def test_propiedad_agregar_a_la_cola_nunca_adelanta(nuevo, cola, extra, hoy):
    assert (
        _estimar(nuevo, [*cola, extra], hoy).fecha_entrega
        >= _estimar(nuevo, cola, hoy).fecha_entrega
    )


@settings(max_examples=60, deadline=None)
@given(producto=productos, cantidad=cantidades, mas=cantidades, cola=colas, hoy=dias)
def test_propiedad_un_pedido_mas_grande_nunca_sale_antes(producto, cantidad, mas, cola, hoy):
    chico = _estimar(Trabajo({producto: cantidad}), cola, hoy)
    grande = _estimar(Trabajo({producto: cantidad + mas}), cola, hoy)
    assert grande.fecha_entrega >= chico.fecha_entrega


@settings(max_examples=60, deadline=None)
@given(nuevo=trabajos, cola=colas, hoy=dias, desfase=st.integers(min_value=0, max_value=20))
def test_propiedad_un_feriado_nunca_adelanta(nuevo, cola, hoy, desfase):
    feriado = hoy + timedelta(days=desfase)
    base = _estimar(nuevo, cola, hoy)
    con_feriado = _estimar(nuevo, cola, hoy, Calendario(feriados=frozenset({feriado})))
    assert con_feriado.fecha_entrega >= base.fecha_entrega


@settings(max_examples=60, deadline=None)
@given(nuevo=trabajos, cola=colas, hoy=dias)
def test_propiedad_entrega_en_dia_habil_y_posterior_a_hoy(nuevo, cola, hoy):
    estimacion = _estimar(nuevo, cola, hoy)
    assert estimacion.fecha_entrega > hoy
    assert es_habil(estimacion.fecha_entrega, Calendario())
    assert estimacion.fecha_termino <= estimacion.fecha_entrega
    assert estimacion.dias_habiles == dias_habiles_entre(
        hoy, estimacion.fecha_entrega, Calendario()
    )


@settings(max_examples=40, deadline=None)
@given(nuevo=trabajos, cola=colas, hoy=dias)
def test_propiedad_reservar_para_consumidores_nunca_adelanta(nuevo, cola, hoy):
    sin = _estimar(nuevo, cola, hoy, parametros=SIN_RESERVA)
    con = _estimar(nuevo, cola, hoy)
    assert con.fecha_entrega >= sin.fecha_entrega


@settings(max_examples=30, deadline=None)
@given(nuevo=trabajos, cola=colas, hoy=dias)
def test_propiedad_determinista(nuevo, cola, hoy):
    assert _estimar(nuevo, cola, hoy) == _estimar(nuevo, list(cola), hoy)


@settings(max_examples=60, deadline=None)
@given(nuevo=trabajos, cola=colas, hoy=dias)
def test_propiedad_el_pedido_pasa_por_las_tres_personas_antes_de_despacharse(nuevo, cola, hoy):
    """Cada persona toma al menos un día hábil después de la anterior, más el despacho."""
    estimacion = _estimar(nuevo, cola, hoy)
    minimo = sumar_habiles(hoy, 3 + PARAMETROS.dias_despacho, Calendario())
    assert estimacion.fecha_entrega >= minimo
