"""Motor de capacidad (02_ALGORITMOS.md §1) y estimación gruesa de entrega (HU-03).

Python puro, sin Django: recibe dataclasses y devuelve resultados. Los números de entrada
(jornada, eficiencia, tiempos, cupo de consumidores, calendario) son parámetros editables que el
servicio lee de la base de datos.

La estimación es deliberadamente gruesa: suma la carga de la cola comprometida y del pedido nuevo
sobre cada persona, la consume día a día con su capacidad y encadena a las personas en el orden
de sus estaciones (el pedido pasa por Luis, luego por Daniela y luego por Rodrigo). No divide en
lotes ni modela el secado, los materiales ni el tope de fragua; eso lo hace el motor de promesa
(§2, I3), que reemplazará esta estimación. Por eso el portal la muestra como "estimada".
"""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from datetime import date, timedelta
from decimal import Decimal

CIEN = Decimal(100)
# Tope de búsqueda. `_dia_de_termino` recorre hasta MAX_DIAS días HÁBILES (unos 2,9 años) y
# `siguiente_habil`, hasta MAX_DIAS días corridos. Llegar al tope indica un error de parámetros
# (jornada 0, taller cerrado, reserva que consume todo el día), no un pedido real.
MAX_DIAS = 730


class SinCapacidadError(Exception):
    """Con los parámetros y el calendario no hay minutos para terminar el trabajo."""


@dataclass(frozen=True)
class Tiempo:
    """Tiempo estándar de una estación para un producto (TiempoEstandar)."""

    estacion: str
    orden: int
    recurso: str  # persona responsable de la estación (o la estación, si no tiene responsable)
    producto: str
    minutos_100u: Decimal
    preparacion_min: Decimal = Decimal(0)
    nombre_recurso: str = ""


@dataclass(frozen=True)
class Parametros:
    """Parámetros de capacidad (ParametrosPlanificacion, D-18).

    `jornada_minutos` son los minutos de jornada de un día hábil; `eficiencia` es la fracción
    productiva de la jornada, entre 0 y 1; los cupos de consumidores son correas por semana
    (RN-09) y `meses_peak`, los meses (1 a 12) en que rige el cupo mayor.
    """

    jornada_minutos: int
    eficiencia: Decimal
    dias_despacho: int
    cupo_consumidores_semana: int
    cupo_consumidores_peak: int
    meses_peak: frozenset[int]


@dataclass(frozen=True)
class Calendario:
    """Feriados y excepciones. Una excepción fija los minutos de jornada de ese día.

    La clave es (fecha, recurso); recurso None significa todo el taller (0 = cerrado).
    """

    feriados: frozenset[date] = frozenset()
    excepciones: Mapping[tuple[date, str | None], int] = field(default_factory=dict)


@dataclass(frozen=True)
class Trabajo:
    """Correas pendientes de un pedido, por código de producto."""

    correas: Mapping[str, int]

    def __post_init__(self) -> None:
        if not self.correas:
            raise ValueError("Un trabajo sin correas no se puede estimar.")
        if any(cantidad <= 0 for cantidad in self.correas.values()):
            raise ValueError("Las cantidades de un trabajo deben ser positivas.")


@dataclass(frozen=True)
class Estimacion:
    """Resultado de la estimación.

    `fecha_termino` es el día en que la última persona de la secuencia termina el pedido;
    `fecha_entrega` le suma los días de despacho. `recurso_limitante` es la persona cuya carga
    total (cola más pedido nuevo) termina más tarde, y `carga_minutos`, esa carga por persona.
    """

    fecha_termino: date
    fecha_entrega: date
    dias_habiles: int
    recurso_limitante: str
    carga_minutos: dict[str, Decimal]


# --- Calendario


def es_habil(dia: date, calendario: Calendario) -> bool:
    """Lunes a viernes que no es feriado ni día de cierre del taller.

    Solo una excepción de todo el taller con 0 minutos cierra el día; una excepción con minutos
    en un sábado o feriado no lo vuelve hábil.
    """
    if dia.weekday() >= 5 or dia in calendario.feriados:
        return False
    return calendario.excepciones.get((dia, None)) != 0


def siguiente_habil(dia: date, calendario: Calendario) -> date:
    """Primer día hábil posterior a `dia` (nunca el mismo día)."""
    siguiente = dia + timedelta(days=1)
    for _ in range(MAX_DIAS):
        if es_habil(siguiente, calendario):
            return siguiente
        siguiente += timedelta(days=1)
    raise SinCapacidadError("No hay días hábiles en el calendario.")


def sumar_habiles(dia: date, cantidad: int, calendario: Calendario) -> date:
    """Día hábil que queda `cantidad` días hábiles después de `dia`."""
    for _ in range(cantidad):
        dia = siguiente_habil(dia, calendario)
    return dia


def dias_habiles_entre(desde: date, hasta: date, calendario: Calendario) -> int:
    """Días hábiles en (desde, hasta]."""
    return sum(
        1
        for desplazamiento in range(1, (hasta - desde).days + 1)
        if es_habil(desde + timedelta(days=desplazamiento), calendario)
    )


# --- Capacidad


def _minutos_100_por_recurso(tiempos: Sequence[Tiempo], producto: str) -> dict[str, Decimal]:
    """Minutos por 100 correas del producto que suma cada persona en todas sus estaciones."""
    por_recurso: dict[str, Decimal] = {}
    for tiempo in tiempos:
        if tiempo.producto == producto:
            por_recurso[tiempo.recurso] = por_recurso.get(tiempo.recurso, Decimal(0)) + (
                tiempo.minutos_100u
            )
    if not por_recurso:
        raise ValueError(f"No hay tiempos estándar para el producto {producto}.")
    return por_recurso


def cuello_de_botella(tiempos: Sequence[Tiempo], producto: str) -> tuple[str, Decimal]:
    """Recurso con más minutos por 100 correas del producto (empate: orden alfabético)."""
    por_recurso = _minutos_100_por_recurso(tiempos, producto)
    recurso = max(sorted(por_recurso), key=lambda candidato: por_recurso[candidato])
    return recurso, por_recurso[recurso]


def capacidad_correas(
    dias_habiles: int, parametros: Parametros, tiempos: Sequence[Tiempo], producto: str
) -> Decimal:
    """Correas que el cuello de botella procesa en esos días (sin reserva de consumidores)."""
    _, minutos_100 = cuello_de_botella(tiempos, producto)
    disponibles = Decimal(dias_habiles * parametros.jornada_minutos) * parametros.eficiencia
    return (disponibles * CIEN / minutos_100).quantize(Decimal("0.01"))


def orden_de_recursos(tiempos: Sequence[Tiempo]) -> list[str]:
    """Personas en el orden de su primera estación (Luis, Daniela, Rodrigo en el caso)."""
    primera: dict[str, int] = {}
    for tiempo in tiempos:
        primera[tiempo.recurso] = min(primera.get(tiempo.recurso, tiempo.orden), tiempo.orden)
    return sorted(primera, key=lambda recurso: (primera[recurso], recurso))


def carga_por_recurso(trabajo: Trabajo, tiempos: Sequence[Tiempo]) -> dict[str, Decimal]:
    """Minutos por persona: tiempo por correa más una preparación por pedido.

    §1: la preparación se carga a la primera estación de cada responsable; si los productos del
    pedido tienen preparaciones distintas en esa estación, se toma la mayor.
    """
    primera_estacion: dict[str, tuple[int, str]] = {}
    for tiempo in tiempos:
        actual = primera_estacion.get(tiempo.recurso)
        if actual is None or (tiempo.orden, tiempo.estacion) < actual:
            primera_estacion[tiempo.recurso] = (tiempo.orden, tiempo.estacion)
    carga: dict[str, Decimal] = {}
    preparacion: dict[str, Decimal] = {}
    for producto, cantidad in sorted(trabajo.correas.items()):
        del_producto = [tiempo for tiempo in tiempos if tiempo.producto == producto]
        if not del_producto:
            raise ValueError(f"No hay tiempos estándar para el producto {producto}.")
        for tiempo in del_producto:
            carga[tiempo.recurso] = (
                carga.get(tiempo.recurso, Decimal(0)) + tiempo.minutos_100u * cantidad / CIEN
            )
            if tiempo.estacion == primera_estacion[tiempo.recurso][1]:
                preparacion[tiempo.recurso] = max(
                    preparacion.get(tiempo.recurso, Decimal(0)), tiempo.preparacion_min
                )
    for recurso, minutos in preparacion.items():
        carga[recurso] += minutos
    return carga


def _promedio_minutos_100(tiempos: Sequence[Tiempo], recurso: str) -> Decimal:
    """Promedio simple, entre todos los productos, de los minutos por 100 correas de la persona.

    RN-09 reserva un cupo en correas, sin saber qué productos pedirán los consumidores; por eso
    se convierte a minutos con el promedio de los productos (02_ALGORITMOS.md §1). Un producto
    que no pasa por la persona cuenta como 0 minutos.
    """
    productos = sorted({tiempo.producto for tiempo in tiempos})
    totales = [
        _minutos_100_por_recurso(tiempos, producto).get(recurso, Decimal(0))
        for producto in productos
    ]
    return sum(totales, Decimal(0)) / len(totales)


def _reserva_consumidores(
    dia: date,
    recurso: str,
    tiempos: Sequence[Tiempo],
    parametros: Parametros,
    calendario: Calendario,
) -> Decimal:
    """RN-09: minutos del día reservados a encargos de consumidores, repartidos en la semana.

    El cupo de la semana lo define el mes de su lunes, para no mezclar cupos al cruzar de mes.
    """
    lunes = dia - timedelta(days=dia.weekday())
    cupo = (
        parametros.cupo_consumidores_peak
        if lunes.month in parametros.meses_peak
        else parametros.cupo_consumidores_semana
    )
    if cupo <= 0:
        return Decimal(0)
    habiles = sum(
        1
        for desplazamiento in range(5)
        if es_habil(lunes + timedelta(days=desplazamiento), calendario)
    )
    if habiles == 0:
        return Decimal(0)
    return Decimal(cupo) * _promedio_minutos_100(tiempos, recurso) / CIEN / habiles


def minutos_disponibles(
    dia: date,
    recurso: str,
    tiempos: Sequence[Tiempo],
    parametros: Parametros,
    calendario: Calendario,
) -> Decimal:
    """Minutos productivos de la persona ese día, ya descontada la reserva RN-09.

    El orden importa: primero se toma la jornada (o la excepción más restrictiva), luego se
    multiplica por la eficiencia y al final se resta la reserva de consumidores. Nunca devuelve
    un valor negativo.
    """
    if not es_habil(dia, calendario):
        return Decimal(0)
    jornada = jornada_del_recurso(dia, recurso, parametros, calendario)
    bruto = Decimal(jornada) * parametros.eficiencia
    neto = bruto - _reserva_consumidores(dia, recurso, tiempos, parametros, calendario)
    return max(neto, Decimal(0))


def jornada_del_recurso(
    dia: date, recurso: str, parametros: Parametros, calendario: Calendario
) -> int:
    """Jornada de reloj, antes de aplicar eficiencia y cupos."""
    candidatas = [
        calendario.excepciones[llave]
        for llave in ((dia, recurso), (dia, None))
        if llave in calendario.excepciones
    ]
    return min(candidatas) if candidatas else parametros.jornada_minutos


def _dia_de_termino(
    carga: Decimal,
    recurso: str,
    desde: date,
    tiempos: Sequence[Tiempo],
    parametros: Parametros,
    calendario: Calendario,
) -> date:
    """Día hábil en que la persona termina `carga` minutos si empieza después de `desde`.

    El consumo parte el día hábil siguiente a `desde`: el día de hoy (o el día en que terminó
    la persona anterior) no cuenta. Lanza SinCapacidadError si no termina en MAX_DIAS días
    hábiles.
    """
    restante = carga
    dia = desde
    for _ in range(MAX_DIAS):
        dia = siguiente_habil(dia, calendario)
        restante -= minutos_disponibles(dia, recurso, tiempos, parametros, calendario)
        if restante <= 0:
            return dia
    raise SinCapacidadError(f"Sin capacidad para {recurso} en {MAX_DIAS} días.")


def estimar_entrega(
    nuevo: Trabajo,
    cola: Sequence[Trabajo],
    tiempos: Sequence[Tiempo],
    parametros: Parametros,
    calendario: Calendario,
    hoy: date,
) -> Estimacion:
    """Fecha estimada de entrega del trabajo nuevo detrás de la cola comprometida.

    Las personas trabajan en secuencia, en el orden de sus estaciones: cada una termina el pedido
    nuevo no antes de que (a) consuma toda su carga, incluida la cola, y (b) haya procesado el
    pedido nuevo a partir del día siguiente a que la persona anterior lo terminó.
    """
    carga: dict[str, Decimal] = {}
    for trabajo in [*cola, nuevo]:
        for recurso, minutos in carga_por_recurso(trabajo, tiempos).items():
            carga[recurso] = carga.get(recurso, Decimal(0)) + minutos
    del_nuevo = carga_por_recurso(nuevo, tiempos)
    terminos: dict[str, date] = {}
    por_capacidad: dict[str, date] = {}
    anterior = hoy
    for recurso in orden_de_recursos(tiempos):
        if del_nuevo.get(recurso, Decimal(0)) <= 0:
            continue
        por_capacidad[recurso] = _dia_de_termino(
            carga[recurso], recurso, hoy, tiempos, parametros, calendario
        )
        por_secuencia = _dia_de_termino(
            del_nuevo[recurso], recurso, anterior, tiempos, parametros, calendario
        )
        terminos[recurso] = max(por_capacidad[recurso], por_secuencia)
        anterior = terminos[recurso]
    if not terminos:
        raise ValueError("El trabajo no carga a ninguna persona: revisa los tiempos estándar.")
    # Limitante: la persona cuya carga total termina más tarde (el cuello de capacidad).
    limitante = max(
        sorted(por_capacidad), key=lambda recurso: (por_capacidad[recurso], carga[recurso])
    )
    # El término es el de la última persona de la secuencia, no el de la limitante: el pedido
    # está listo cuando la última termina, y su fecha ya incluye la espera por las anteriores.
    termino = anterior
    entrega = sumar_habiles(termino, parametros.dias_despacho, calendario)
    return Estimacion(
        fecha_termino=termino,
        fecha_entrega=entrega,
        dias_habiles=dias_habiles_entre(hoy, entrega, calendario),
        recurso_limitante=limitante,
        carga_minutos={
            recurso: minutos.quantize(Decimal("0.01")) for recurso, minutos in sorted(carga.items())
        },
    )
