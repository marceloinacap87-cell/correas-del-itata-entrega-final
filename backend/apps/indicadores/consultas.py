"""Consultas compartidas por el tablero de indicadores y el panel del dueño."""

from datetime import date, timedelta
from typing import Any

from django.db.models import Max, Q
from django.utils import timezone

from apps.comun.fechas import limites_dias
from apps.ventas.models import EstadoDespacho, EstadoPedido, Pedido


def entregados_del_mes(inicio: date, fin: date) -> list[Any]:
    """Pedidos entregados en [inicio, fin), con `fecha_real` anotada y sus líneas.

    La fecha real es la del último despacho entregado; sin ella cuenta la fecha comprometida.
    """
    desde, hasta = limites_dias(inicio, fin - timedelta(days=1))
    return list(
        Pedido.objects.filter(estado=EstadoPedido.ENTREGADO)
        .annotate(
            fecha_real=Max(
                "despachos__resuelto_en", filter=Q(despachos__estado=EstadoDespacho.ENTREGADO)
            )
        )
        .filter(
            Q(fecha_real__gte=desde, fecha_real__lt=hasta)
            | Q(fecha_real__isnull=True, fecha_comprometida__gte=inicio, fecha_comprometida__lt=fin)
        )
        .prefetch_related("lineas")
    )


def otif(entregados: list[Any]) -> int:
    """Pedidos entregados a tiempo (hasta la fecha comprometida) y completos."""
    a_tiempo = 0
    for pedido in entregados:
        if pedido.fecha_real is None or pedido.fecha_comprometida is None:
            continue
        dias = (timezone.localdate(pedido.fecha_real) - pedido.fecha_comprometida).days
        a_tiempo += dias <= 0 and all(
            linea.cantidad_entregada >= linea.cantidad for linea in pedido.lineas.all()
        )
    return a_tiempo
