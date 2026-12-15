"""Cálculos de quiebre y reorden para abastecimiento (HU-14 y HU-15)."""

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import date, timedelta
from decimal import ROUND_CEILING, ROUND_FLOOR, Decimal

CERO = Decimal(0)


@dataclass(frozen=True)
class CondicionCompra:
    proveedor: str
    plazo_dias: int
    lote_minimo: Decimal
    precio_neto: Decimal
    tope_unidades: Decimal | None = None
    credito_disponible: Decimal | None = None


@dataclass(frozen=True)
class Reorden:
    proveedor: str
    punto_reorden: Decimal
    fecha_quiebre: date | None
    requiere_alerta: bool
    cantidad_objetivo: Decimal
    cantidad_posible: Decimal
    costo_neto: Decimal
    restricciones: tuple[str, ...]


def calcular_reorden(
    *,
    hoy: date,
    disponible: Decimal,
    consumo_diario: Decimal,
    consumo_por_dia: Mapping[date, Decimal],
    llegadas: Mapping[date, Decimal],
    condicion: CondicionCompra,
    dias_seguridad: int = 3,
    cobertura_dias: int = 30,
    espacio_disponible: Decimal | None = None,
) -> Reorden:
    """Simula el saldo diario y acota el pedido a lotes completos que sí caben."""
    if (
        condicion.lote_minimo <= 0
        or condicion.precio_neto <= 0
        or min(condicion.plazo_dias, dias_seguridad, cobertura_dias) < 0
        or min(disponible, consumo_diario) < 0
        or any(valor < 0 for valor in consumo_por_dia.values())
        or any(valor < 0 for valor in llegadas.values())
    ):
        raise ValueError("Los saldos, plazos, lotes y precios de reorden no son válidos.")

    fecha_llegada = hoy + timedelta(days=condicion.plazo_dias)
    hasta = fecha_llegada + timedelta(days=cobertura_dias)
    punto = consumo_diario * (condicion.plazo_dias + dias_seguridad)
    transito_hasta_llegada = sum(
        (cantidad for dia, cantidad in llegadas.items() if hoy <= dia <= fecha_llegada), CERO
    )
    saldo = disponible
    quiebre = None
    saldo_cobertura = disponible
    for dia in sorted(consumo_por_dia.keys() | llegadas.keys()):
        if dia < hoy:
            continue
        cambio = llegadas.get(dia, CERO) - consumo_por_dia.get(dia, CERO)
        saldo += cambio
        if dia <= hasta:
            saldo_cobertura += cambio
        if saldo < 0 and quiebre is None:
            quiebre = dia
    alerta = disponible + transito_hasta_llegada <= punto or (
        quiebre is not None and quiebre < fecha_llegada
    )
    lote = condicion.lote_minimo
    objetivo = (max(CERO, -saldo_cobertura) / lote).to_integral_value(rounding=ROUND_CEILING) * lote
    limites = {
        "espacio de bodega": espacio_disponible,
        "tope mensual del proveedor": condicion.tope_unidades,
        "cupo de crédito": (
            condicion.credito_disponible / condicion.precio_neto
            if condicion.credito_disponible is not None
            else None
        ),
    }
    restricciones = tuple(
        nombre for nombre, limite in limites.items() if limite is not None and objetivo > limite
    )
    tope = min(
        [objetivo, *(max(CERO, limite) for limite in limites.values() if limite is not None)]
    )
    posible = (tope / lote).to_integral_value(rounding=ROUND_FLOOR) * lote
    return Reorden(
        condicion.proveedor,
        punto,
        quiebre,
        alerta,
        objetivo,
        posible,
        posible * condicion.precio_neto,
        restricciones,
    )
