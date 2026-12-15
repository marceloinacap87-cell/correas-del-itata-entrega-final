"""Reproducción anual con el mismo taller y dos políticas de abastecimiento y promesa."""

from collections import defaultdict
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from decimal import ROUND_CEILING, ROUND_FLOOR, Decimal

from .capacidad import Calendario, Parametros, Tiempo
from .promesa import ConfiguracionPromesa, PedidoPlan, programar
from .proyeccion import desplazar_mes
from .reorden import CondicionCompra, calcular_reorden

CERO = Decimal(0)


@dataclass(frozen=True)
class Encargo:
    numero: int
    ingreso: date
    solicitada: date
    producto: str
    cantidad: int
    materiales: Mapping[str, Decimal]


@dataclass(frozen=True)
class Insumo:
    disponible: Decimal
    proveedor: str
    plazo: int
    plazo_peak: int
    lote: Decimal
    precio: Decimal
    tope: Decimal | None = None


@dataclass(frozen=True)
class Medicion:
    numero: int
    solicitada: date
    prometida: date | None
    entrega: date | None
    falta_material: bool


def _abastecer(
    pedidos: Sequence[Encargo],
    insumos: Mapping[str, Insumo],
    meses_peak: frozenset[int],
    *,
    anticipar: bool,
    retraso: int,
) -> dict[int, tuple[date | None, bool]]:
    saldos = {codigo: insumo.disponible for codigo, insumo in insumos.items()}
    transito: dict[str, dict[date, Decimal]] = defaultdict(lambda: defaultdict(Decimal))
    consumos: dict[str, dict[date, Decimal]] = defaultdict(lambda: defaultdict(Decimal))
    compras: dict[tuple[str, date], Decimal] = defaultdict(Decimal)
    resultados = {}
    for pedido in pedidos:
        hoy = pedido.ingreso
        preparado: date | None = hoy
        falta = False
        for codigo, cantidad in pedido.materiales.items():
            insumo = insumos[codigo]
            llegadas = transito[codigo]
            for dia in sorted(dia for dia in llegadas if dia <= hoy):
                saldos[codigo] += llegadas.pop(dia)
            historial = consumos[codigo]
            for dia in tuple(historial):
                if dia < hoy - timedelta(days=30):
                    del historial[dia]
            demanda = sum((valor for dia, valor in historial.items() if dia < hoy), CERO) / 30
            historial[hoy] += cantidad
            falta |= cantidad > saldos[codigo]
            if insumo.lote <= 0:
                if cantidad > saldos[codigo]:
                    preparado = None
                else:
                    saldos[codigo] -= cantidad
                continue
            plazo = (
                insumo.plazo_peak
                if (hoy + timedelta(days=insumo.plazo)).month in meses_peak
                else insumo.plazo
            )
            necesidad = max(CERO, cantidad - saldos[codigo] - sum(llegadas.values(), CERO))
            if anticipar and demanda:
                estimado = {hoy + timedelta(days=i): demanda for i in range(1, plazo + 31)}
                estimado[hoy] = cantidad
                condicion = CondicionCompra(insumo.proveedor, plazo, insumo.lote, insumo.precio)
                reorden = calcular_reorden(
                    hoy=hoy,
                    disponible=saldos[codigo],
                    consumo_diario=demanda,
                    consumo_por_dia=estimado,
                    llegadas=llegadas,
                    condicion=condicion,
                )
                if reorden.requiere_alerta:
                    necesidad = max(necesidad, reorden.cantidad_posible)
            inicio_compra = hoy
            while necesidad > 0:
                mes = inicio_compra.replace(day=1)
                solicitar = (necesidad / insumo.lote).to_integral_value(
                    rounding=ROUND_CEILING
                ) * insumo.lote
                if insumo.tope is not None:
                    libre = max(CERO, insumo.tope - compras[codigo, mes])
                    solicitar = min(
                        solicitar,
                        (libre / insumo.lote).to_integral_value(rounding=ROUND_FLOOR) * insumo.lote,
                    )
                if solicitar:
                    compras[codigo, mes] += solicitar
                    llegada = inicio_compra + timedelta(days=plazo + retraso)
                    llegadas[llegada] += solicitar
                    necesidad -= solicitar
                if insumo.tope is not None and insumo.lote > insumo.tope:
                    break
                inicio_compra = desplazar_mes(mes, 1)
                if inicio_compra > hoy + timedelta(days=365):
                    break
            pendiente = cantidad
            inmediato = min(pendiente, saldos[codigo])
            pendiente -= inmediato
            saldos[codigo] -= inmediato
            for llegada in sorted(llegadas):
                if not pendiente:
                    break
                usado = min(pendiente, llegadas[llegada])
                llegadas[llegada] -= usado
                pendiente -= usado
                if usado and preparado is not None:
                    preparado = max(preparado, llegada)
            if pendiente:
                preparado = None
        resultados[pedido.numero] = preparado, falta
    return resultados


def comparar(
    pedidos: Sequence[Encargo],
    insumos: Mapping[str, Insumo],
    tiempos: Sequence[Tiempo],
    parametros: Parametros,
    calendario: Calendario,
    configuracion: ConfiguracionPromesa,
    *,
    retraso_proveedor: int = 0,
) -> dict[str, list[Medicion]]:
    if retraso_proveedor < 0:
        raise ValueError("El atraso del proveedor no puede ser negativo.")
    ordenados = sorted(pedidos, key=lambda pedido: (pedido.ingreso, pedido.numero))
    if not ordenados:
        return {"sin_sistema": [], "con_sistema": []}
    inicio = datetime.combine(ordenados[0].ingreso, configuracion.inicio_jornada)

    def prioridad_del_dia(pedido: Encargo, anticipar: bool) -> str:
        urgencia = "0" if (pedido.solicitada - pedido.ingreso).days <= 10 else "1"
        return urgencia + pedido.solicitada.isoformat() if anticipar else urgencia

    def programar_escenario(anticipar: bool, retraso: int):
        materiales = _abastecer(
            ordenados, insumos, parametros.meses_peak, anticipar=anticipar, retraso=retraso
        )
        planes = [
            PedidoPlan(
                p.numero,
                ((p.producto, p.cantidad),),
                p.ingreso,
                categoria=prioridad_del_dia(p, anticipar),
                material_desde=materiales[p.numero][0],
            )
            for p in ordenados
            if materiales[p.numero][0] is not None
        ]
        return materiales, programar(planes, tiempos, parametros, calendario, configuracion, inicio)

    escenarios = {}
    materiales_con, entregas_con = programar_escenario(True, retraso_proveedor)
    promesas = programar_escenario(True, 0)[1] if retraso_proveedor else entregas_con
    materiales_sin, entregas_sin = programar_escenario(False, retraso_proveedor)
    for nombre, materiales, produccion in (
        ("sin_sistema", materiales_sin, entregas_sin),
        ("con_sistema", materiales_con, entregas_con),
    ):
        mediciones = []
        for pedido in ordenados:
            resultado = produccion.get(pedido.numero)
            entrega = resultado.fecha_entrega if resultado else None
            promesa = promesas.get(pedido.numero)
            prometida = (
                pedido.solicitada
                if nombre == "sin_sistema"
                else (promesa.fecha_entrega if promesa else None)
            )
            mediciones.append(
                Medicion(
                    pedido.numero,
                    pedido.solicitada,
                    prometida,
                    entrega,
                    materiales[pedido.numero][1],
                )
            )
        escenarios[nombre] = mediciones
    return escenarios


def resumen(filas: Sequence[Medicion]) -> dict[str, int | float | None]:
    errores = [
        abs((fila.entrega - fila.prometida).days)
        for fila in filas
        if fila.entrega is not None and fila.prometida is not None
    ]
    total = len(filas)
    puntuales = sum(fila.entrega is not None and fila.entrega <= fila.solicitada for fila in filas)
    cumple_promesa = sum(
        fila.entrega is not None and fila.prometida is not None and fila.entrega <= fila.prometida
        for fila in filas
    )
    return {
        "pedidos": total,
        "entregados": sum(fila.entrega is not None for fila in filas),
        "otif_solicitado": round(100 * puntuales / total, 2) if total else None,
        "otif_prometido": round(100 * cumple_promesa / total, 2) if total else None,
        "error_medio_dias": round(sum(errores) / len(errores), 2) if errores else None,
        "fechas_acertadas": sum(error <= 1 for error in errores),
        "faltas_material": sum(fila.falta_material for fila in filas),
    }
