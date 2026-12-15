"""Montos del catálogo: IVA, neto y precio con IVA para consumidores (HU-06, D-38)."""

from collections.abc import Iterable
from decimal import ROUND_HALF_UP, Decimal

from django.core.exceptions import ValidationError

IVA = Decimal("1.19")
CENTAVOS = Decimal("0.01")
FACTOR_MAYORISTA = Decimal("0.90")


class TipoMonto:
    """Cómo se ingresó el monto en el formulario; en la base siempre se guarda el neto."""

    NETO = "neto"
    CON_IVA = "con_iva"


def neto_desde(monto: Decimal, tipo_monto: str) -> Decimal:
    """Precio neto a partir del monto ingresado, redondeado a centavos.

    El neto se guarda con dos decimales para que, al volver a sumar el IVA, se recupere el
    monto con IVA que escribió la persona sin perder un peso por redondeo.
    """
    if tipo_monto == TipoMonto.CON_IVA:
        return (monto / IVA).quantize(CENTAVOS, rounding=ROUND_HALF_UP)
    if tipo_monto == TipoMonto.NETO:
        return monto.quantize(CENTAVOS, rounding=ROUND_HALF_UP)
    raise ValidationError("Indica si el monto es neto o con IVA.")


def con_iva(neto: Decimal) -> Decimal:
    """Precio con IVA en pesos enteros, que es como se muestra y se cobra al consumidor."""
    return (neto * IVA).quantize(Decimal("1"), rounding=ROUND_HALF_UP)


def total_consumidor(lineas: Iterable[tuple[int, Decimal]]) -> Decimal:
    """Total que paga un consumidor: precio con IVA por correa × cantidad (D-38).

    Se suma por correa y no sobre el neto total, para que el cobro de Webpay, el abono, la
    cobranza y las boletas de entregas parciales cuadren al peso con el precio publicado.
    """
    return sum((cantidad * con_iva(precio) for cantidad, precio in lineas), Decimal(0))


def neto_desde_total(total: Decimal) -> Decimal:
    """Neto contenido en un total con IVA, redondeado al peso; el IVA es total − neto."""
    return (total / IVA).quantize(Decimal("1"), rounding=ROUND_HALF_UP)
