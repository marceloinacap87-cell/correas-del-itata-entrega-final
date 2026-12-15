"""Contextos de lectura para los documentos operativos imprimibles (HU-113)."""

from collections import defaultdict
from decimal import Decimal
from pathlib import Path
from typing import Any

from django.conf import settings
from django.core.exceptions import ValidationError

from apps.facturacion.documentos import Montos, montos_entrega
from apps.planificacion.models import Estacion
from apps.produccion.models import OrdenTrabajo, PlanCorte, RegistroAvance
from apps.ventas.models import Despacho, EstadoDespacho, EstadoPedido, MedioDespacho, Pedido

ESTATICOS_FLUJO = Path(__file__).resolve().parents[2] / "static" / "flujo"
ESTILOS_OPERATIVO = ESTATICOS_FLUJO / "documento_operativo.css"
ESTILOS_TRAZABILIDAD = ESTATICOS_FLUJO / "trazabilidad.css"

LEYENDA_NO_TRIBUTARIA = "Documento operativo interno — Sin validez tributaria"

ESTADOS_CON_FICHA_OPERATIVA: frozenset[str] = frozenset(
    {
        EstadoPedido.CONFIRMADO,
        EstadoPedido.EN_PRODUCCION,
        EstadoPedido.PARCIALMENTE_DESPACHADO,
        EstadoPedido.DESPACHADO,
        EstadoPedido.ENTREGADO,
    }
)


def ficha_operativa_disponible(pedido: Pedido) -> bool:
    """La ficha de trabajo está disponible desde la confirmación del pedido (CA-113.1)."""
    return pedido.estado in ESTADOS_CON_FICHA_OPERATIVA


def boleta_operativa_disponible(pedido: Pedido) -> bool:
    """La boleta operativa está disponible desde la primera entrega confirmada (CA-113.2)."""
    return pedido.despachos.filter(estado=EstadoDespacho.ENTREGADO).exists()


def _base_documento(pedido: Pedido) -> dict[str, Any]:
    return {
        "pedido": pedido,
        "nombre_sitio": settings.NOMBRE_SITIO,
        "razon_social": settings.RAZON_SOCIAL,
        "dominio_sitio": settings.DOMINIO_SITIO,
        "leyenda_no_tributaria": LEYENDA_NO_TRIBUTARIA,
    }


def contexto_ficha_operativa(pedido: Pedido) -> dict[str, Any]:
    """Prepara los datos de la ficha de trabajo sin importes ni datos de envío (CA-113.1)."""
    if not ficha_operativa_disponible(pedido):
        raise ValidationError(
            "La ficha de trabajo está disponible a partir de la confirmación del pedido."
        )
    lineas = list(pedido.lineas.select_related("variante__producto").order_by("id"))
    orden = (
        OrdenTrabajo.objects.filter(pedido_id=pedido.pk)
        .select_related("estacion_corte")
        .prefetch_related("lotes__linea_pedido__variante__producto")
        .first()
    )
    lotes = list(orden.lotes.all()) if orden is not None else []
    estaciones = list(Estacion.objects.filter(activa=True).order_by("orden", "id"))
    avances_por_estacion: dict[int, int] = defaultdict(int)
    if lotes:
        for est_id, cant in RegistroAvance.objects.filter(
            lote_id__in=[lote.pk for lote in lotes], tipo="termino"
        ).values_list("estacion_id", "cantidad"):
            avances_por_estacion[int(est_id)] += int(cant)
    fases = [
        {
            "nombre": estacion.nombre,
            "orden": estacion.orden,
            "terminadas": avances_por_estacion.get(estacion.pk, 0),
        }
        for estacion in estaciones
    ]
    plan_corte = (
        PlanCorte.objects.filter(orden=orden)
        .prefetch_related("grupos")
        .order_by("-publicado_en")
        .first()
        if orden is not None
        else None
    )
    return {
        **_base_documento(pedido),
        "titulo_documento": f"Ficha de trabajo · Pedido N° {pedido.numero}",
        "cliente_nombre": pedido.cliente.razon_social,
        "lineas": lineas,
        "total_correas": sum(linea.cantidad for linea in lineas),
        "orden": orden,
        "lotes": lotes,
        "fases": fases,
        "plan_corte": plan_corte,
    }


def contexto_boleta_operativa(pedido: Pedido, *, ver_importes: bool) -> dict[str, Any]:
    """Boleta operativa única por pedido, derivada de entregas confirmadas, sin DTE (CA-113.2)."""
    entregas = list(
        pedido.despachos.filter(estado=EstadoDespacho.ENTREGADO)
        .prefetch_related("lineas__lote__linea_pedido__variante__producto")
        .order_by("resuelto_en", "pk")
    )
    if not entregas:
        raise ValidationError(
            "La boleta operativa está disponible desde la primera entrega confirmada."
        )
    lineas_pedido = list(pedido.lineas.select_related("variante__producto").order_by("id"))
    entregado_por_linea: dict[int, int] = defaultdict(int)
    entregas_detalle: list[dict[str, Any]] = []
    lineas_para_montos: list[tuple[str, int, Decimal]] = []

    for entrega in entregas:
        filas_entrega = []
        for linea_desp in entrega.lineas.all():
            lp = linea_desp.linea_origen
            entregado_por_linea[lp.pk] += linea_desp.cantidad
            if ver_importes:
                lineas_para_montos.append((str(lp.variante), linea_desp.cantidad, lp.precio_neto))
            filas_entrega.append(
                {
                    "variante": str(lp.variante),
                    "cantidad": linea_desp.cantidad,
                    "precio_neto": lp.precio_neto if ver_importes else None,
                    "subtotal": (lp.precio_neto * linea_desp.cantidad) if ver_importes else None,
                }
            )
        entregas_detalle.append(
            {
                "despacho": entrega,
                "lineas": filas_entrega,
                "total_unidades": sum(f["cantidad"] for f in filas_entrega),
            }
        )

    resumen_saldos = []
    total_pedido = 0
    total_entregado = 0
    for lp in lineas_pedido:
        entregado = entregado_por_linea.get(lp.pk, 0)
        pendiente = max(0, lp.cantidad - entregado)
        total_pedido += lp.cantidad
        total_entregado += entregado
        resumen_saldos.append(
            {
                "variante": str(lp.variante),
                "pedido": lp.cantidad,
                "entregado": entregado,
                "pendiente": pendiente,
            }
        )

    montos: Montos | None = (
        montos_entrega(pedido.cliente, lineas_para_montos)
        if ver_importes and lineas_para_montos
        else None
    )
    return {
        **_base_documento(pedido),
        "titulo_documento": f"Boleta operativa · Pedido N° {pedido.numero}",
        "cliente_nombre": pedido.cliente.razon_social,
        "entregas": entregas_detalle,
        "resumen_saldos": resumen_saldos,
        "total_pedido": total_pedido,
        "total_entregado": total_entregado,
        "total_pendiente": max(0, total_pedido - total_entregado),
        "ver_importes": ver_importes,
        "montos": montos,
    }


def contexto_datos_envio(pedido: Pedido, despacho: Despacho) -> dict[str, Any]:
    """Datos de envío por despacho desde la cuenta del cliente o punto de retiro (CA-113.3)."""
    if despacho.pedido_id != pedido.pk:
        raise ValidationError("El despacho no pertenece a este pedido.")
    cliente = pedido.cliente
    es_retiro = despacho.medio == MedioDespacho.RETIRO
    if es_retiro:
        destino_etiqueta = "Punto de retiro"
        destino_texto = f"Retiro en taller — {settings.NOMBRE_SITIO} ({settings.RAZON_SOCIAL})"
    else:
        destino_etiqueta = "Dirección de entrega"
        partes = [p for p in (cliente.direccion, cliente.ciudad) if p]
        destino_texto = (
            ", ".join(partes) if partes else "Dirección pendiente de completar en ficha del cliente"
        )
    lineas = list(
        despacho.lineas.select_related("lote__linea_pedido__variante__producto").order_by("pk")
    )
    return {
        **_base_documento(pedido),
        "titulo_documento": f"Datos de envío · Pedido N° {pedido.numero} · Despacho #{despacho.pk}",
        "despacho": despacho,
        "destinatario": cliente.razon_social,
        "telefono_destinatario": cliente.telefono,
        "es_retiro": es_retiro,
        "destino_etiqueta": destino_etiqueta,
        "destino_texto": destino_texto,
        "lineas": lineas,
        "total_unidades": sum(linea.cantidad for linea in lineas),
    }
