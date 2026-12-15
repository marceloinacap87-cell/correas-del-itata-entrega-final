"""Etiquetas de plantilla para mostrar faltantes de reserva (M5)."""

from django import template

from apps.inventario.models import Reserva
from apps.inventario.reservas import reservas_con_faltante
from apps.ventas.models import Pedido

register = template.Library()


@register.simple_tag
def faltantes_reserva(pedido: Pedido) -> list[Reserva]:
    """Reservas vigentes del pedido a las que una merma les descontó material."""
    return reservas_con_faltante(pedido)
