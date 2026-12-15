"""Promedio móvil ponderado con estacionalidad mensual (HU-19)."""

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import date
from decimal import Decimal

PESOS = (Decimal("0.5"), Decimal("0.3"), Decimal("0.2"))


@dataclass(frozen=True)
class ProyeccionDemanda:
    mensual: dict[date, Decimal]
    mape: Decimal | None
    meses_con_error: int


def desplazar_mes(periodo: date, meses: int) -> date:
    ano, mes = divmod(periodo.year * 12 + periodo.month - 1 + meses, 12)
    return date(ano, mes + 1, 1)


def _indices(historial: Mapping[date, int], ano: int) -> tuple[Decimal, ...]:
    indices: list[tuple[Decimal, ...]] = []
    for anterior in sorted({mes.year for mes in historial if mes.year < ano}):
        valores = [historial.get(date(anterior, mes, 1)) for mes in range(1, 13)]
        if None in valores:
            continue
        demanda = [Decimal(valor) for valor in valores if valor is not None]
        media = sum(demanda) / Decimal(12)
        if media:
            indices.append(tuple(valor / media for valor in demanda))
    if not indices:
        raise ValueError("Se necesita al menos un año calendario completo con ventas.")
    return tuple(sum(columna, Decimal(0)) / len(indices) for columna in zip(*indices, strict=True))


def _estimar(periodo: date, datos: Mapping[date, Decimal], indices: tuple[Decimal, ...]) -> Decimal:
    base = Decimal(0)
    for distancia, peso in enumerate(PESOS, start=1):
        anterior = desplazar_mes(periodo, -distancia)
        if anterior not in datos:
            raise ValueError("Se necesitan tres meses consecutivos antes del período proyectado.")
        indice = indices[anterior.month - 1]
        if indice == 0:
            raise ValueError("El índice estacional de un mes previo es cero.")
        base += peso * datos[anterior] / indice
    return base * indices[periodo.month - 1]


def proyectar_demanda(historial: Mapping[date, int], *, meses: int = 12) -> ProyeccionDemanda:
    """Proyecta después del último mes real y mide el error sin usar datos futuros."""
    if len(historial) < 24:
        raise ValueError("Carga al menos 24 meses de historial para proyectar la demanda.")
    if meses < 1:
        raise ValueError("El horizonte de proyección debe ser positivo.")
    ultimo = max(historial)
    datos = {periodo: Decimal(valor) for periodo, valor in historial.items()}
    indices_por_ano: dict[int, tuple[Decimal, ...]] = {}

    def estimar(periodo: date) -> Decimal:
        if periodo.year not in indices_por_ano:
            indices_por_ano[periodo.year] = _indices(historial, periodo.year)
        return _estimar(periodo, datos, indices_por_ano[periodo.year])

    errores = []
    for distancia in range(11, -1, -1):
        periodo = desplazar_mes(ultimo, -distancia)
        real = datos.get(periodo)
        if real is None or real == 0:
            continue
        try:
            estimado = estimar(periodo)
        except ValueError:
            continue
        errores.append(abs(real - estimado) / real)

    mensual = {}
    for distancia in range(1, meses + 1):
        periodo = desplazar_mes(ultimo, distancia)
        mensual[periodo] = datos[periodo] = estimar(periodo)
    mape = sum(errores, Decimal(0)) * 100 / len(errores) if errores else None
    return ProyeccionDemanda(mensual, mape, len(errores))
