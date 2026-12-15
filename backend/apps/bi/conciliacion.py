"""Conciliación entre los hechos del BI y las tablas transaccionales (CA-101.3, T15.3)."""

from collections import defaultdict
from dataclasses import dataclass
from datetime import date
from decimal import Decimal

from django.db.models import ExpressionWrapper, F, IntegerField, Sum

from apps.comun.montos import entero_clp
from apps.facturacion.models import (
    DocumentoTributario,
    EstadoDocumento,
    EstadoPago,
    Pago,
    TipoDocumento,
)
from apps.ventas.models import LineaPedido

from .carga import ESTADOS_PEDIDO_EXCLUIDOS
from .models import HechoDocumento, HechoPago, HechoVenta


@dataclass(frozen=True)
class ResultadoConciliacion:
    conciliado: bool
    diferencias: list[str]
    ventas_netas_bi: int
    ventas_netas_fuente: int
    unidades_bi: int
    unidades_fuente: int
    pagos_bi: int
    pagos_fuente: int


def _entero(valor: Decimal | int | None) -> int:
    """Como `entero_clp`, pero una suma vacía (None) cuenta como 0."""
    return 0 if valor is None else entero_clp(valor)


def conciliar(*, desde: date, hasta: date) -> ResultadoConciliacion:
    """Compara mes a mes ventas netas (documentos), unidades (pedidos) y pagos (tolerancia 0)."""
    diferencias: list[str] = []

    # 1. Ventas netas mensuales (documentos emitidos excluyendo guías, descontando notas de crédito)
    docs_bi_mes: dict[tuple[int, int], int] = defaultdict(int)
    for fila in (
        HechoDocumento.objects.filter(fecha_id__gte=desde, fecha_id__lte=hasta)
        .values("fecha__ano", "fecha__mes")
        .annotate(
            total_neto=Sum(ExpressionWrapper(F("signo") * F("neto"), output_field=IntegerField()))
        )
    ):
        docs_bi_mes[(int(fila["fecha__ano"]), int(fila["fecha__mes"]))] = int(
            fila["total_neto"] or 0
        )

    docs_fuente_mes: dict[tuple[int, int], int] = defaultdict(int)
    for doc in (
        DocumentoTributario.objects.filter(
            estado=EstadoDocumento.EMITIDO,
            fecha_emision__gte=desde,
            fecha_emision__lte=hasta,
        )
        .exclude(tipo=TipoDocumento.GUIA)
        .only("fecha_emision", "tipo", "neto")
    ):
        signo = -1 if doc.tipo == TipoDocumento.CREDITO else 1
        clave = (doc.fecha_emision.year, doc.fecha_emision.month)
        docs_fuente_mes[clave] += signo * int(doc.neto)

    for mes_clave in sorted(set(docs_bi_mes) | set(docs_fuente_mes)):
        v_bi = docs_bi_mes[mes_clave]
        v_src = docs_fuente_mes[mes_clave]
        if v_bi != v_src:
            diferencias.append(
                f"Ventas netas {mes_clave[0]}-{mes_clave[1]:02d}: BI ${v_bi} vs fuente ${v_src}"
            )

    # 2. Unidades vendidas (pedidos no cancelados ni rechazados)
    unidades_bi = int(
        HechoVenta.objects.filter(fecha_id__gte=desde, fecha_id__lte=hasta).aggregate(
            total=Sum("unidades")
        )["total"]
        or 0
    )
    unidades_fuente = int(
        LineaPedido.objects.filter(
            pedido__creado_en__date__gte=desde,
            pedido__creado_en__date__lte=hasta,
        )
        .exclude(pedido__estado__in=ESTADOS_PEDIDO_EXCLUIDOS)
        .aggregate(total=Sum("cantidad"))["total"]
        or 0
    )
    if unidades_bi != unidades_fuente:
        diferencias.append(f"Unidades vendidas: BI {unidades_bi} vs fuente {unidades_fuente}")

    # 3. Pagos autorizados
    pagos_bi = int(
        HechoPago.objects.filter(fecha_id__gte=desde, fecha_id__lte=hasta).aggregate(
            total=Sum("monto")
        )["total"]
        or 0
    )
    pagos_fuente = sum(
        _entero(m)
        for m in Pago.objects.filter(
            estado=EstadoPago.AUTORIZADO,
            pagado_en__date__gte=desde,
            pagado_en__date__lte=hasta,
        ).values_list("monto", flat=True)
    )
    if pagos_bi != pagos_fuente:
        diferencias.append(f"Pagos autorizados: BI ${pagos_bi} vs fuente ${pagos_fuente}")

    return ResultadoConciliacion(
        conciliado=not diferencias,
        diferencias=diferencias,
        ventas_netas_bi=sum(docs_bi_mes.values()),
        ventas_netas_fuente=sum(docs_fuente_mes.values()),
        unidades_bi=unidades_bi,
        unidades_fuente=unidades_fuente,
        pagos_bi=pagos_bi,
        pagos_fuente=pagos_fuente,
    )
