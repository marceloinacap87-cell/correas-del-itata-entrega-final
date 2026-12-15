"""Formato de montos en pesos chilenos para las plantillas."""

from decimal import ROUND_HALF_UP, Decimal, InvalidOperation

from django import template
from django.template.defaultfilters import floatformat

register = template.Library()


@register.filter
def clp(valor: object, decimales: int = 0) -> object:
    """Monto en CLP con el signo antes del peso: `-$12.345`, no `$-12.345`.

    Usa el separador de miles de la configuración regional (es-CL). Redondea a la mitad
    alejándose de cero, como `floatformat`; un valor que redondea a cero no lleva signo.
    `None` y los textos que no son números se devuelven sin cambios, para poder encadenar
    `default_if_none` o `default`.
    """
    if valor is None or isinstance(valor, bool):
        return valor
    try:
        monto = Decimal(str(valor))
    except (InvalidOperation, ValueError):
        return valor
    if not monto.is_finite():
        return valor
    cifras = int(decimales)
    redondeado = monto.quantize(Decimal(1).scaleb(-cifras), rounding=ROUND_HALF_UP)
    signo = "-" if redondeado < 0 else ""
    return f"{signo}${floatformat(abs(redondeado), f'{cifras}g')}"
