"""Cómo ve el cliente el estado de su pedido (HU-04, D-19).

Los estados internos no se muestran tal cual: "evaluado" es una etapa interna de la empresa y para
el cliente sigue "En revisión"; "aprobado" significa que la empresa le propuso una fecha.
"""

from dataclasses import dataclass
from datetime import date
from typing import Any

from apps.ventas.models import EstadoPedido, OrigenAtencion


@dataclass(frozen=True)
class EstadoCliente:
    """Estado tal como lo ve el cliente: texto, clase CSS de la etiqueta y descripción."""

    texto: str
    clase: str
    descripcion: str


ESTADOS: dict[str, EstadoCliente] = {
    EstadoPedido.PENDIENTE_REVISION: EstadoCliente(
        "En revisión", "estado-info", "La empresa está revisando capacidad y materiales."
    ),
    EstadoPedido.EVALUADO: EstadoCliente(
        "En revisión", "estado-info", "La empresa está revisando capacidad y materiales."
    ),
    EstadoPedido.APROBADO: EstadoCliente(
        "Fecha propuesta",
        "estado-alerta",
        "La empresa te propuso una fecha de entrega y te contactará para confirmarla.",
    ),
    EstadoPedido.PENDIENTE_PAGO: EstadoCliente(
        "Pendiente de pago", "estado-alerta", "Estamos esperando la confirmación de Webpay."
    ),
    EstadoPedido.CONFIRMADO: EstadoCliente(
        "Confirmado", "estado-ok", "El pedido está confirmado y espera su turno en el taller."
    ),
    EstadoPedido.EN_PRODUCCION: EstadoCliente(
        "En producción", "estado-ok", "Tus correas se están fabricando."
    ),
    EstadoPedido.PARCIALMENTE_DESPACHADO: EstadoCliente(
        "Entregado en parte", "estado-ok", "Ya recibiste una parte. Puedes consultar lo pendiente."
    ),
    EstadoPedido.DESPACHADO: EstadoCliente(
        "Despachado", "estado-ok", "El pedido salió del taller hacia tu dirección."
    ),
    EstadoPedido.ENTREGADO: EstadoCliente(
        "Entregado", "estado-neutro", "El pedido fue entregado completo."
    ),
    EstadoPedido.CANCELADO: EstadoCliente("Cancelado", "estado-peligro", "El pedido se canceló."),
    EstadoPedido.RECHAZADO: EstadoCliente(
        "No concretado",
        "estado-peligro",
        "La fecha propuesta no se aceptó y el pedido no se concretó.",
    ),
}
_DESCONOCIDO = EstadoCliente("En revisión", "estado-info", "Consulta a la empresa por este pedido.")

_PROPUESTA = {EstadoPedido.APROBADO}
_COMPROMETIDA = {
    EstadoPedido.CONFIRMADO,
    EstadoPedido.EN_PRODUCCION,
    EstadoPedido.PARCIALMENTE_DESPACHADO,
    EstadoPedido.DESPACHADO,
    EstadoPedido.ENTREGADO,
}
_SIN_FECHA = {EstadoPedido.CANCELADO, EstadoPedido.RECHAZADO}


def fecha_para_cliente(
    estado: str, fecha_comprometida: date | None
) -> tuple[date | None, str | None]:
    """(fecha, rótulo) que ve el cliente. La fecha sugerida interna nunca se muestra."""
    if estado in _SIN_FECHA:
        return None, None
    if estado in _PROPUESTA:
        return fecha_comprometida, "Fecha propuesta"
    if estado in _COMPROMETIDA:
        return fecha_comprometida, "Fecha comprometida"
    return None, "Fecha de entrega por confirmar"


def presentar(pedido: Any) -> Any:
    """Agrega al pedido los atributos que usan las plantillas del portal."""
    pedido.estado_cliente = ESTADOS.get(pedido.estado, _DESCONOCIDO)
    if (
        pedido.estado == EstadoPedido.CONFIRMADO
        and getattr(pedido, "origen_atencion", None) == OrigenAtencion.STOCK_PT
    ):
        pedido.estado_cliente = EstadoCliente(
            "Confirmado",
            "estado-ok",
            "Tu pedido está confirmado y se está preparando en bodega para despacho.",
        )
    elif (
        pedido.estado == EstadoPedido.PARCIALMENTE_DESPACHADO
        and getattr(pedido, "total_entregado", None) == 0
    ):
        pedido.estado_cliente = EstadoCliente(
            "Despacho parcial",
            "estado-ok",
            "Una parte de tu pedido salió y está pendiente de entrega.",
        )
    pedido.fecha_para_cliente, pedido.rotulo_fecha = fecha_para_cliente(
        pedido.estado, pedido.fecha_comprometida
    )
    return pedido
