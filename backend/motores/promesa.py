"""Programación determinista por lote con capacidad finita."""

from collections import defaultdict
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from decimal import ROUND_CEILING, Decimal

from . import capacidad
from .proyeccion import desplazar_mes

MICROSEGUNDOS_MINUTO = 60_000_000
MAX_LOTES = 5_000


@dataclass(frozen=True)
class ConfiguracionPromesa:
    inicio_jornada: time
    lote_max: int
    secado_horas: int
    corte_secado: time
    cupo_fragua: int


@dataclass(frozen=True)
class PedidoPlan:
    numero: int
    lineas: tuple[tuple[str, int], ...]
    fecha: date | None
    categoria: str = ""
    prioridad: int = 0
    material_desde: date | None = None
    material_limitante: str = ""


@dataclass(frozen=True)
class LotePlan:
    producto: str
    cantidad: int
    inicio: datetime
    entrega: date


@dataclass(frozen=True)
class ResultadoPromesa:
    fecha_entrega: date
    limitante: str
    lotes: tuple[LotePlan, ...]
    inicio_por_carga: datetime | None = None


def programar(
    pedidos: Sequence[PedidoPlan],
    tiempos: Sequence[capacidad.Tiempo],
    parametros: capacidad.Parametros,
    calendario: capacidad.Calendario,
    configuracion: ConfiguracionPromesa,
    ahora: datetime,
) -> dict[int, ResultadoPromesa]:
    """Ordena la cola y asigna operaciones sin solapar el trabajo de un recurso."""
    if min(configuracion.lote_max, configuracion.cupo_fragua) <= 0:
        raise ValueError("El tamaño de lote y el cupo de fragua deben ser positivos.")
    lote_fragua = min(configuracion.lote_max, configuracion.cupo_fragua)
    total_lotes = 0
    for pedido in pedidos:
        for producto, cantidad in pedido.lineas:
            maximo = lote_fragua if producto == "C4-F" else configuracion.lote_max
            total_lotes += (cantidad + maximo - 1) // maximo
    if total_lotes > MAX_LOTES:
        raise ValueError("La cola excede el máximo de lotes para una evaluación interactiva.")
    por_producto: dict[str, list[capacidad.Tiempo]] = defaultdict(list)
    preparaciones: dict[tuple[str, str], Decimal] = {}
    for tiempo in sorted(tiempos, key=lambda t: t.orden):
        por_producto[tiempo.producto].append(tiempo)
        preparaciones.setdefault((tiempo.producto, tiempo.recurso), tiempo.preparacion_min)
    libres: dict[str, datetime] = {}
    fragua: dict[date, int] = defaultdict(int)
    turnos: dict[tuple[date, str], tuple[datetime, datetime, Decimal]] = {}
    limite = ahora.date() + timedelta(days=capacidad.MAX_DIAS)

    def turno(dia: date, recurso: str) -> tuple[datetime, datetime, Decimal]:
        clave = (dia, recurso)
        if clave not in turnos:
            apertura = datetime.combine(dia, configuracion.inicio_jornada)
            jornada = capacidad.jornada_del_recurso(dia, recurso, parametros, calendario)
            cierre = apertura + timedelta(minutes=jornada)
            if cierre > datetime.combine(dia + timedelta(days=1), time()):
                raise ValueError("La jornada configurada no cabe en un día.")
            neto = capacidad.minutos_disponibles(dia, recurso, tiempos, parametros, calendario)
            turnos[clave] = apertura, cierre, neto / jornada if jornada else Decimal(0)
        return turnos[clave]

    def siguiente(instante: datetime, recurso: str) -> datetime:
        while instante.date() <= limite:
            apertura, cierre, tasa = turno(instante.date(), recurso)
            if tasa > 0 and instante < cierre:
                return max(instante, apertura)
            instante = datetime.combine(instante.date() + timedelta(days=1), time())
        raise capacidad.SinCapacidadError("No hay capacidad suficiente en el horizonte de cálculo.")

    def ejecutar(inicio: datetime, recurso: str, minutos: Decimal) -> datetime:
        while minutos > 0:
            inicio = siguiente(inicio, recurso)
            _, cierre, tasa = turno(inicio.date(), recurso)
            disponibles = Decimal((cierre - inicio) // timedelta(microseconds=1))
            necesarios = (minutos / tasa * MICROSEGUNDOS_MINUTO).to_integral_value(
                rounding=ROUND_CEILING
            )
            if necesarios <= disponibles:
                return inicio + timedelta(microseconds=int(necesarios))
            minutos -= disponibles * tasa / MICROSEGUNDOS_MINUTO
            inicio = datetime.combine(inicio.date() + timedelta(days=1), time())
        return inicio

    cola = sorted(
        pedidos,
        key=lambda p: (-p.prioridad, p.fecha or date.max, p.categoria or "Z", p.numero),
    )
    resultados = {}
    for pedido in cola:
        lotes = []
        preparada: set[str] = set()
        limitante = "calendario"
        mayor_espera = timedelta()
        inicio_por_carga = None
        fecha_material = datetime.combine(pedido.material_desde or ahora.date(), time())
        if fecha_material > ahora:
            mayor_espera = fecha_material - ahora
            limitante = f"material:{pedido.material_limitante}"
        for producto, restante in pedido.lineas:
            estaciones = por_producto.get(producto)
            if not estaciones or restante <= 0:
                raise ValueError(f"Faltan cantidades o tiempos válidos para {producto}.")
            maximo = lote_fragua if producto == "C4-F" else configuracion.lote_max
            while restante:
                cantidad = min(restante, maximo)
                restante -= cantidad
                fin = max(ahora, fecha_material)
                primer_recurso = estaciones[0].recurso
                corte = siguiente(max(fin, libres.get(primer_recurso, fin)), primer_recurso)
                if producto == "C4-F":
                    mes = corte.date().replace(day=1)
                    while fragua[mes] + cantidad > configuracion.cupo_fragua:
                        corte = siguiente(
                            datetime.combine(desplazar_mes(mes, 1), time()), primer_recurso
                        )
                        mes = corte.date().replace(day=1)
                        limitante = "tope_fragua"
                    fragua[mes] += cantidad
                for estacion in estaciones:
                    recurso = estacion.recurso
                    libre = libres.get(recurso, fin)
                    desde = max(fin, libre, corte)
                    if libre > fin and limitante != "tope_fragua":
                        inicio_con_carga = siguiente(desde, recurso)
                        espera = inicio_con_carga - siguiente(fin, recurso)
                        if espera > mayor_espera:
                            mayor_espera, limitante = espera, f"capacidad:{recurso}"
                            inicio_por_carga = inicio_con_carga
                    minutos = estacion.minutos_100u * cantidad / 100
                    if recurso not in preparada:
                        minutos += max(
                            preparaciones.get((modelo, recurso), Decimal(0))
                            for modelo, _ in pedido.lineas
                        )
                        preparada.add(recurso)
                    fin = ejecutar(desde, recurso, minutos)
                    libres[recurso] = fin
                    if estacion.estacion.casefold() == "teñido":
                        seco = fin + timedelta(hours=configuracion.secado_horas)
                        if fin.time() > configuracion.corte_secado:
                            dia = capacidad.siguiente_habil(fin.date(), calendario)
                            seco = max(seco, datetime.combine(dia, configuracion.inicio_jornada))
                        if seco - fin > mayor_espera and limitante != "tope_fragua":
                            mayor_espera, limitante = seco - fin, "secado"
                            inicio_por_carga = None
                        fin = seco
                entrega = capacidad.sumar_habiles(fin.date(), parametros.dias_despacho, calendario)
                lotes.append(LotePlan(producto, cantidad, corte, entrega))
        if not lotes:
            raise ValueError("Un pedido sin trabajo pendiente no se puede programar.")
        resultados[pedido.numero] = ResultadoPromesa(
            max(lote.entrega for lote in lotes),
            limitante,
            tuple(lotes),
            inicio_por_carga if limitante.startswith("capacidad:") else None,
        )
    return resultados
