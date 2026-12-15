"""Montos en pesos chilenos: enteros redondeados al peso y texto "$15.588.000"."""

from decimal import ROUND_HALF_UP, Decimal


def entero_clp(valor: Decimal | int) -> int:
    """Monto en CLP sin decimales, redondeado al peso (medio peso hacia arriba)."""
    if isinstance(valor, int):
        return valor
    return int(valor.quantize(Decimal(1), rounding=ROUND_HALF_UP))


def pesos(monto: Decimal | int) -> str:
    """Formato chileno sin decimales ($15.588.000) para textos fuera de las plantillas."""
    return "$" + f"{entero_clp(monto):,}".replace(",", ".")
