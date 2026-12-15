"""Consultas agregadas del panel BI y serie mensual reutilizable (HU-101, HU-102, T15.5-T15.6)."""

from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from decimal import Decimal
from typing import Any

from django.db.models import Avg, Count, ExpressionWrapper, F, IntegerField, Q, Sum
from django.utils import timezone

from .models import (
    CargaBI,
    CodigoAreaBI,
    EstadoCargaBI,
    HechoCompra,
    HechoConsumo,
    HechoDespacho,
    HechoDocumento,
    HechoInventario,
    HechoPago,
    HechoProduccion,
    HechoVenta,
)


@dataclass(frozen=True)
class FiltroBI:
    desde: date
    hasta: date
    area: str = CodigoAreaBI.GENERAL
    cliente_id: int | None = None
    producto_id: int | None = None


def carga_que_cubre(desde: date, hasta: date) -> CargaBI | None:
    """Última carga completada que cubre [desde, hasta] y terminó después de cerrar el período.

    Es la condición para que las pantallas de indicadores lean del modelo BI (CA-101.6): si
    la carga terminó antes del fin del período, sus hechos no incluyen lo registrado después,
    así que el llamador debe usar su respaldo transaccional (por ejemplo, el mes en curso).
    """
    cierre = timezone.make_aware(datetime.combine(hasta + timedelta(days=1), time.min))
    return (
        CargaBI.objects.filter(
            estado=EstadoCargaBI.COMPLETADA,
            desde__lte=desde,
            hasta__gte=hasta,
            finalizada_en__gte=cierre,
        )
        .order_by("-finalizada_en", "-pk")
        .first()
    )


def entregas_mensuales(
    *, desde: date, hasta: date, excluir_pedidos: Iterable[int] = ()
) -> dict[str, int] | None:
    """Unidades entregadas por mes («AAAA-MM») desde HechoDespacho (CA-101.6).

    Equivale a sumar las líneas de los despachos entregados por el día local en que se
    resolvieron. Devuelve None si ninguna carga cubre el período (ver `carga_que_cubre`);
    los meses sin despachos no aparecen en el diccionario.
    """
    if carga_que_cubre(desde, hasta) is None:
        return None
    qs = HechoDespacho.objects.filter(fecha_id__gte=desde, fecha_id__lte=hasta)
    excluidos = list(excluir_pedidos)
    if excluidos:
        qs = qs.exclude(pedido_id__in=excluidos)
    return {
        f"{f['fecha__ano']}-{f['fecha__mes']:02d}": int(f["unidades"] or 0)
        for f in qs.values("fecha__ano", "fecha__mes")
        .annotate(unidades=Sum("unidades_enviadas"))
        .order_by("fecha__ano", "fecha__mes")
    }


def unidades_entregadas(*, desde: date, hasta: date) -> int | None:
    """Total de unidades entregadas en [desde, hasta] desde HechoDespacho, o None sin carga."""
    serie = entregas_mensuales(desde=desde, hasta=hasta)
    return None if serie is None else sum(serie.values())


def serie_ventas_mensuales(
    *,
    desde: date,
    hasta: date,
    producto_id: int | None = None,
    cliente_id: int | None = None,
) -> list[dict[str, Any]]:
    """Serie mensual de unidades y neto desde HechoVenta (reutilizable por indicadores y motor)."""
    qs = HechoVenta.objects.filter(fecha_id__gte=desde, fecha_id__lte=hasta)
    if producto_id:
        qs = qs.filter(producto__producto_id=producto_id)
    if cliente_id:
        qs = qs.filter(cliente_id=cliente_id)
    filas = (
        qs.values("fecha__ano", "fecha__mes")
        .annotate(unidades=Sum("unidades"), neto=Sum("neto"))
        .order_by("fecha__ano", "fecha__mes")
    )
    return [
        {
            "periodo": f"{fila['fecha__ano']}-{fila['fecha__mes']:02d}",
            "unidades": int(fila["unidades"] or 0),
            "neto": int(fila["neto"] or 0),
        }
        for fila in filas
    ]


def _ventas_documentos_mensuales(filtro: FiltroBI) -> list[dict[str, Any]]:
    qs = HechoDocumento.objects.filter(fecha_id__gte=filtro.desde, fecha_id__lte=filtro.hasta)
    if filtro.cliente_id:
        qs = qs.filter(cliente_id=filtro.cliente_id)
    filas = (
        qs.values("fecha__ano", "fecha__mes")
        .annotate(
            neto=Sum(ExpressionWrapper(F("signo") * F("neto"), output_field=IntegerField())),
            iva=Sum(ExpressionWrapper(F("signo") * F("iva"), output_field=IntegerField())),
            total=Sum(ExpressionWrapper(F("signo") * F("total"), output_field=IntegerField())),
        )
        .order_by("fecha__ano", "fecha__mes")
    )
    return [
        {
            "periodo": f"{f['fecha__ano']}-{f['fecha__mes']:02d}",
            "neto": int(f["neto"] or 0),
            "iva": int(f["iva"] or 0),
            "total": int(f["total"] or 0),
        }
        for f in filas
    ]


def _despachos_mensuales(filtro: FiltroBI) -> list[dict[str, Any]]:
    qs = HechoDespacho.objects.filter(fecha_id__gte=filtro.desde, fecha_id__lte=filtro.hasta)
    if filtro.cliente_id:
        qs = qs.filter(cliente_id=filtro.cliente_id)
    filas = (
        qs.values("fecha__ano", "fecha__mes")
        .annotate(
            despachos=Count("id"),
            otif_ok=Count("id", filter=Q(otif=True)),
            enviadas=Sum("unidades_enviadas"),
            recibidas_bodega=Sum("unidades_recibidas_bodega"),
            horas_prom=Avg("horas_flujo"),
        )
        .order_by("fecha__ano", "fecha__mes")
    )
    salida = []
    for f in filas:
        total = int(f["despachos"] or 0)
        ok = int(f["otif_ok"] or 0)
        salida.append(
            {
                "periodo": f"{f['fecha__ano']}-{f['fecha__mes']:02d}",
                "despachos": total,
                "otif_pct": round(ok * 100 / total, 1) if total else 0,
                "enviadas": int(f["enviadas"] or 0),
                "recibidas_bodega": int(f["recibidas_bodega"] or 0),
                "horas_flujo": round(float(f["horas_prom"] or 0), 1),
            }
        )
    return salida


def _produccion_mensual(filtro: FiltroBI) -> list[dict[str, Any]]:
    qs = HechoProduccion.objects.filter(fecha_id__gte=filtro.desde, fecha_id__lte=filtro.hasta)
    if filtro.producto_id:
        qs = qs.filter(producto__producto_id=filtro.producto_id)
    filas = (
        qs.values("fecha__ano", "fecha__mes")
        .annotate(
            plan=Sum("unidades_plan"),
            terminadas=Sum("unidades_terminadas"),
            recibidas_bodega=Sum("unidades_recibidas_bodega"),
            diferencias_bodega=Sum("unidades_diferencia_bodega"),
            eficiencia=Avg("eficiencia_pct"),
        )
        .order_by("fecha__ano", "fecha__mes")
    )
    return [
        {
            "periodo": f"{f['fecha__ano']}-{f['fecha__mes']:02d}",
            "plan": int(f["plan"] or 0),
            "terminadas": int(f["terminadas"] or 0),
            "recibidas_bodega": int(f["recibidas_bodega"] or 0),
            "diferencias_bodega": int(f["diferencias_bodega"] or 0),
            "eficiencia": round(float(f["eficiencia"] or 0), 1),
        }
        for f in filas
    ]


def _pagos_mensuales(filtro: FiltroBI) -> list[dict[str, Any]]:
    qs = HechoPago.objects.filter(fecha_id__gte=filtro.desde, fecha_id__lte=filtro.hasta)
    if filtro.cliente_id:
        qs = qs.filter(cliente_id=filtro.cliente_id)
    filas = (
        qs.values("fecha__ano", "fecha__mes")
        .annotate(monto=Sum("monto"), dias_prom=Avg("dias_cobro"))
        .order_by("fecha__ano", "fecha__mes")
    )
    return [
        {
            "periodo": f"{f['fecha__ano']}-{f['fecha__mes']:02d}",
            "monto": int(f["monto"] or 0),
            "dias_cobro": round(float(f["dias_prom"] or 0), 1),
        }
        for f in filas
    ]


def datos_panel(filtro: FiltroBI) -> dict[str, Any]:
    """Construye los KPIs y series del área solicitada en un número constante de consultas."""
    ultima_carga = CargaBI.objects.filter(estado=EstadoCargaBI.COMPLETADA).first()
    area = filtro.area

    ventas_mes = serie_ventas_mensuales(
        desde=filtro.desde,
        hasta=filtro.hasta,
        producto_id=filtro.producto_id,
        cliente_id=filtro.cliente_id,
    )
    docs_mes = _ventas_documentos_mensuales(filtro)
    desp_mes = _despachos_mensuales(filtro)
    prod_mes = _produccion_mensual(filtro)
    pagos_mes = _pagos_mensuales(filtro)

    top_clientes: list[dict[str, Any]] = []
    if area in (CodigoAreaBI.GENERAL, CodigoAreaBI.COMERCIAL):
        qs_cli = HechoVenta.objects.filter(fecha_id__gte=filtro.desde, fecha_id__lte=filtro.hasta)
        if filtro.producto_id:
            qs_cli = qs_cli.filter(producto__producto_id=filtro.producto_id)
        if filtro.cliente_id:
            qs_cli = qs_cli.filter(cliente_id=filtro.cliente_id)
        top_clientes = [
            {
                "cliente": f["cliente__razon_social"],
                "unidades": int(f["unidades"] or 0),
                "neto": int(f["neto"] or 0),
            }
            for f in qs_cli.values("cliente__razon_social")
            .annotate(unidades=Sum("unidades"), neto=Sum("neto"))
            .order_by("-neto")[:10]
        ]

    inventario_actual: list[dict[str, Any]] = []
    consumos_mat: list[dict[str, Any]] = []
    compras_prov: list[dict[str, Any]] = []
    if area in (CodigoAreaBI.GENERAL, CodigoAreaBI.BODEGA):
        ultima_fecha_inv = (
            HechoInventario.objects.filter(fecha_id__lte=filtro.hasta)
            .order_by("-fecha_id")
            .values_list("fecha_id", flat=True)
            .first()
        )
        if ultima_fecha_inv is not None:
            inventario_actual = [
                {
                    "codigo": f.material.codigo,
                    "nombre": f.material.nombre,
                    "unidad": f.material.unidad,
                    "fisico": str(f.fisico),
                    "reservado": str(f.reservado),
                    "disponible": str(f.disponible),
                }
                for f in HechoInventario.objects.filter(fecha_id=ultima_fecha_inv)
                .select_related("material")
                .order_by("material__codigo")
            ]
        consumos_mat = [
            {
                "codigo": f["material__codigo"],
                "nombre": f["material__nombre"],
                "unidad": f["material__unidad"],
                "consumo": str(f["consumo"] or Decimal(0)),
                "merma": str(f["merma"] or Decimal(0)),
            }
            for f in HechoConsumo.objects.filter(
                fecha_id__gte=filtro.desde, fecha_id__lte=filtro.hasta
            )
            .values("material__codigo", "material__nombre", "material__unidad")
            .annotate(
                consumo=Sum("cantidad", filter=Q(es_merma=False)),
                merma=Sum("cantidad", filter=Q(es_merma=True)),
            )
            .order_by("material__codigo")
        ]
        compras_prov = [
            {
                "proveedor": f["proveedor_nombre"],
                "material": f["material__codigo"],
                "aceptada": str(f["aceptada"] or Decimal(0)),
                "plazo_comprometido": round(float(f["plazo_comp"] or 0), 1),
                "plazo_real": round(float(f["plazo_real"] or 0), 1),
            }
            for f in HechoCompra.objects.filter(
                fecha_id__gte=filtro.desde, fecha_id__lte=filtro.hasta
            )
            .values("proveedor_nombre", "material__codigo")
            .annotate(
                aceptada=Sum("cantidad_aceptada"),
                plazo_comp=Avg("plazo_comprometido_dias"),
                plazo_real=Avg("plazo_real_dias"),
            )
            .order_by("proveedor_nombre", "material__codigo")
        ]

    return {
        "ultima_carga": ultima_carga,
        "kpis": {
            "unidades_vendidas": sum(v["unidades"] for v in ventas_mes),
            "ventas_netas_pedidos": sum(v["neto"] for v in ventas_mes),
            "facturado_neto": sum(d["neto"] for d in docs_mes),
            "cobrado_total": sum(p["monto"] for p in pagos_mes),
            "despachos_entregados": sum(d["despachos"] for d in desp_mes),
            "recibidas_bodega": sum(p["recibidas_bodega"] for p in prod_mes),
        },
        "ventas_mes": ventas_mes,
        "docs_mes": docs_mes,
        "desp_mes": desp_mes,
        "prod_mes": prod_mes,
        "pagos_mes": pagos_mes,
        "top_clientes": top_clientes,
        "inventario": inventario_actual,
        "consumos": consumos_mat,
        "compras": compras_prov,
    }
