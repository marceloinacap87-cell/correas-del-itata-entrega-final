"""Porcentajes y niveles de umbral de los indicadores (tablero y panel del dueño)."""

from decimal import Decimal


def porcentaje(numerador: int, denominador: int) -> Decimal | None:
    """Porcentaje con dos decimales, o None si no hay denominador."""
    return round(Decimal(numerador) * 100 / denominador, 2) if denominador else None


def umbral(
    valor: Decimal | int | None,
    meta: Decimal | int,
    critico: Decimal | int,
    *,
    aumenta: bool = True,
) -> str:
    """Nivel del valor frente a la meta y al límite crítico («Normal», «En alerta»...)."""
    if valor is None:
        return "Sin datos"
    if aumenta:
        return "Crítico" if valor < critico else "En alerta" if valor < meta else "Normal"
    return "Crítico" if valor > critico else "En alerta" if valor > meta else "Normal"
