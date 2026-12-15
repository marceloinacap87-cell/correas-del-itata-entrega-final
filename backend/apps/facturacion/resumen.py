"""Resumen mensual de facturación por cliente (HU-93, T13.6)."""

from collections import defaultdict
from dataclasses import dataclass
from datetime import date

from django.db.models import Prefetch
from django.utils import timezone

from apps.comun.montos import entero_clp
from apps.ventas.cobranza import cobranza_vencida
from apps.ventas.models import Cliente, LineaDespacho
from motores.proyeccion import desplazar_mes

from .documentos import lineas_entrega, montos_entrega
from .facturable import despachos_facturables
from .models import DocumentoTributario, EstadoDocumento, EstadoPago, Pago, TipoDocumento


@dataclass(frozen=True)
class FilaResumenCliente:
    """Totales del período para un cliente, en pesos chilenos enteros."""

    cliente: Cliente
    facturado: int
    pendiente_facturar: int
    cobrado: int
    vencido: int


@dataclass(frozen=True)
class ResumenFacturacion:
    """Resumen mensual por cliente con totales que cuadran con documentos y pagos (CA-93.2)."""

    periodo: date
    filas: list[FilaResumenCliente]
    total_facturado: int
    total_pendiente: int
    total_cobrado: int
    total_vencido: int


def resumen_mensual(periodo: date, *, hoy: date | None = None) -> ResumenFacturacion:
    """Calcula facturado, pendiente de facturar, cobrado y vencido por cliente sin N+1."""
    inicio = periodo.replace(day=1)
    fin = desplazar_mes(inicio, 1)
    fecha_corte = hoy or timezone.localdate()

    facturado_por_cliente: dict[int, int] = defaultdict(int)
    documentos = (
        DocumentoTributario.objects.filter(
            fecha_emision__gte=inicio,
            fecha_emision__lt=fin,
            estado=EstadoDocumento.EMITIDO,
        )
        .exclude(tipo=TipoDocumento.GUIA)
        .select_related("despacho__pedido")
        .only("tipo", "total", "cliente_id", "despacho__pedido__cliente_id")
    )
    for doc in documentos:
        cliente_id = doc.cliente_id or (
            doc.despacho.pedido.cliente_id if doc.despacho_id and doc.despacho else None
        )
        if cliente_id is None:
            continue
        signo = -1 if doc.tipo == TipoDocumento.CREDITO else 1
        facturado_por_cliente[cliente_id] += signo * int(doc.total)

    pendiente_por_cliente: dict[int, int] = defaultdict(int)
    pendientes_qs = (
        despachos_facturables()
        .filter(resuelto_en__date__gte=inicio, resuelto_en__date__lt=fin)
        .select_related("pedido__cliente")
        .prefetch_related(
            Prefetch(
                "lineas",
                queryset=LineaDespacho.objects.select_related(
                    "lote__linea_pedido__variante__producto"
                ).order_by("pk"),
                to_attr="lineas_para_dte",
            )
        )
    )
    for despacho in pendientes_qs:
        lineas = lineas_entrega(despacho)
        if not lineas:
            continue
        montos = montos_entrega(despacho.pedido.cliente, lineas)
        pendiente_por_cliente[despacho.pedido.cliente_id] += int(montos.total)

    cobrado_por_cliente: dict[int, int] = defaultdict(int)
    pagos = Pago.objects.filter(
        estado=EstadoPago.AUTORIZADO,
        pagado_en__date__gte=inicio,
        pagado_en__date__lt=fin,
    ).values_list("pedido__cliente_id", "monto")
    for cliente_id, monto in pagos:
        cobrado_por_cliente[int(cliente_id)] += entero_clp(monto)

    vencido_por_cliente: dict[int, int] = defaultdict(int)
    for pedido, saldo, _ in cobranza_vencida(fecha_corte):
        vencido_por_cliente[pedido.cliente_id] += entero_clp(saldo)

    cliente_ids = (
        set(facturado_por_cliente)
        | set(pendiente_por_cliente)
        | set(cobrado_por_cliente)
        | set(vencido_por_cliente)
    )
    clientes = {
        c.pk: c for c in Cliente.objects.filter(pk__in=cliente_ids).order_by("razon_social", "pk")
    }
    filas: list[FilaResumenCliente] = []
    for cliente_id, cliente in clientes.items():
        fila = FilaResumenCliente(
            cliente=cliente,
            facturado=facturado_por_cliente.get(cliente_id, 0),
            pendiente_facturar=pendiente_por_cliente.get(cliente_id, 0),
            cobrado=cobrado_por_cliente.get(cliente_id, 0),
            vencido=vencido_por_cliente.get(cliente_id, 0),
        )
        if any((fila.facturado, fila.pendiente_facturar, fila.cobrado, fila.vencido)):
            filas.append(fila)

    return ResumenFacturacion(
        periodo=inicio,
        filas=filas,
        total_facturado=sum(f.facturado for f in filas),
        total_pendiente=sum(f.pendiente_facturar for f in filas),
        total_cobrado=sum(f.cobrado for f in filas),
        total_vencido=sum(f.vencido for f in filas),
    )
