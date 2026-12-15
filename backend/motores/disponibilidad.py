"""HU-82: reparto orientativo y necesidad neta; sin persistencia ni Django."""

from decimal import ROUND_CEILING, Decimal

CERO = Decimal(0)


def consolidar(
    disponible: Decimal, necesidades: list[Decimal], compras: Decimal
) -> tuple[list[tuple[Decimal, Decimal]], Decimal, Decimal]:
    """El disponible ya excluye reservas y huecos físicos. Compras no cubren hoy."""
    if (
        not disponible.is_finite()
        or not compras.is_finite()
        or compras < 0
        or any(not n.is_finite() or n < 0 for n in necesidades)
    ):
        raise ValueError("Los saldos deben ser finitos y las necesidades no negativas.")
    libre = max(disponible, CERO)
    filas = []
    for necesidad in necesidades:
        cubierta = min(libre, necesidad)
        libre -= cubierta
        filas.append((cubierta, necesidad - cubierta))
    faltante = max(CERO, sum(necesidades, CERO) - disponible)
    return filas, faltante, max(CERO, faltante - compras)


def multiplo_compra(cantidad: Decimal, lote: Decimal) -> Decimal:
    if not cantidad.is_finite() or not lote.is_finite() or cantidad < 0 or lote <= 0:
        raise ValueError("Cantidad no negativa y lote positivo, ambos finitos.")
    return (cantidad / lote).to_integral_value(rounding=ROUND_CEILING) * lote
