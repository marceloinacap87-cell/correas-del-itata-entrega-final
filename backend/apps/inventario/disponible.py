"""Disponible real de los materiales: un único cálculo para evaluar, reservar y comprar.

`Material.disponible` es el saldo de RN-02 (físico − reservado). Lo cortado sin reserva ni
stock libre (`Reserva.sin_cubrir`) no descontó el físico, así que ese saldo muestra material
que ya no está en bodega. El disponible real lo resta mientras no se concilie:

    disponible real = físico − reservado − cortado sin existencia sin conciliar

Puede quedar negativo: las validaciones (reservar al aprobar o en el checkout) usan el valor
real y las pantallas muestran `para_mostrar()`, que nunca baja de cero. El físico y el CHECK
reservado ≤ físico no cambian.
"""

from collections.abc import Iterable
from decimal import Decimal

from django.db.models import F, Sum

from apps.catalogo.models import Material

from .models import Reserva

CERO = Decimal(0)


def cortado_sin_existencia(material_ids: Iterable[int] | None = None) -> dict[int, Decimal]:
    """Cortado sin reserva ni stock libre y aún sin conciliar, por material, en una consulta.

    El CHECK `reserva_conciliacion_coherente` asegura que cada fila aporta un valor ≥ 0.
    """
    reservas = Reserva.objects.filter(sin_cubrir__gt=0, conciliada_en__isnull=True)
    if material_ids is not None:
        reservas = reservas.filter(material_id__in=list(material_ids))
    filas = (
        reservas.order_by()
        .values("material_id")
        .annotate(
            total=Sum(F("sin_cubrir") - F("conciliada_cantidad") + F("repuesta"), default=CERO)
        )
    )
    return {fila["material_id"]: fila["total"] for fila in filas if fila["total"] > 0}


def disponibles_reales(materiales: Iterable[Material]) -> dict[int, Decimal]:
    """Disponible real de varios materiales por pk, sin una consulta por material."""
    lista = list(materiales)
    huecos = cortado_sin_existencia(m.pk for m in lista)
    return {m.pk: m.stock_fisico - m.stock_reservado - huecos.get(m.pk, CERO) for m in lista}


def disponible_real(material: Material) -> Decimal:
    """Disponible real de un material. Usa los saldos que trae el objeto (ya bloqueado o no)."""
    return disponibles_reales([material])[material.pk]


def para_mostrar(valor: Decimal) -> Decimal:
    """El disponible que ve una persona nunca es negativo."""
    return max(CERO, valor)
