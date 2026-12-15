"""Exposición de crédito calculada con los pedidos y abonos registrados."""

from collections.abc import Iterable
from dataclasses import dataclass
from decimal import Decimal

from apps.catalogo.services import con_iva
from apps.facturacion.models import EstadoPago

from .models import EstadoPedido, Pedido, TipoCliente

ESTADOS_CON_CREDITO = (
    EstadoPedido.APROBADO,
    EstadoPedido.CONFIRMADO,
    EstadoPedido.EN_PRODUCCION,
    EstadoPedido.PARCIALMENTE_DESPACHADO,
    EstadoPedido.DESPACHADO,
    EstadoPedido.ENTREGADO,
)


@dataclass(frozen=True)
class RevisionCredito:
    cupo: Decimal
    comprometido: Decimal
    pedido: Decimal

    @property
    def excede(self) -> bool:
        return self.comprometido + self.pedido > self.cupo


def _saldo_pedido(pedido: Pedido) -> Decimal:
    bruto = con_iva(sum((linea.subtotal for linea in pedido.lineas.all()), Decimal(0)))
    abonos = sum(
        (pago.monto for pago in pedido.pagos.all() if pago.estado == EstadoPago.AUTORIZADO),
        Decimal(0),
    )
    return max(Decimal(0), bruto - abonos)


def revisar_credito(pedido: Pedido) -> RevisionCredito | None:
    cliente = pedido.cliente
    if cliente.tipo != TipoCliente.EMPRESA or not cliente.plazo_pago_dias:
        return None
    anteriores = (
        Pedido.objects.filter(cliente=cliente, estado__in=ESTADOS_CON_CREDITO)
        .exclude(pk=pedido.pk)
        .prefetch_related("lineas", "pagos")
    )
    total = sum((_saldo_pedido(anterior) for anterior in anteriores), Decimal(0))
    return RevisionCredito(cliente.cupo_credito, total, _saldo_pedido(pedido))


def exceden_cupo(pedidos: Iterable[Pedido]) -> set[int]:
    """Devuelve los PK de pedidos evaluados que exceden el cupo de crédito de su cliente.

    Usa una sola carga agrupada de pedidos comprometidos para evitar consultas N+1.
    """
    candidatos = [
        pedido
        for pedido in pedidos
        if pedido.cliente.tipo == TipoCliente.EMPRESA and pedido.cliente.plazo_pago_dias
    ]
    if not candidatos:
        return set()
    cliente_ids = {pedido.cliente_id for pedido in candidatos}
    comprometido_por_cliente: dict[int, Decimal] = {}
    comprometidos = Pedido.objects.filter(
        cliente_id__in=cliente_ids, estado__in=ESTADOS_CON_CREDITO
    ).prefetch_related("lineas", "pagos")
    saldos_comprometidos: dict[int, Decimal] = {}
    for anterior in comprometidos:
        saldo = _saldo_pedido(anterior)
        saldos_comprometidos[anterior.pk] = saldo
        comprometido_por_cliente[anterior.cliente_id] = (
            comprometido_por_cliente.get(anterior.cliente_id, Decimal(0)) + saldo
        )
    excedidos: set[int] = set()
    for pedido in candidatos:
        comprometido = comprometido_por_cliente.get(pedido.cliente_id, Decimal(0))
        if pedido.pk in saldos_comprometidos:
            comprometido -= saldos_comprometidos[pedido.pk]
        if comprometido + _saldo_pedido(pedido) > pedido.cliente.cupo_credito:
            excedidos.add(pedido.pk)
    return excedidos
