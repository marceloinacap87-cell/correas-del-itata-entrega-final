"""Panel del dueño: lo que espera su decisión (HU-77)."""

from datetime import timedelta
from typing import Any

from django.db.models import Exists, OuterRef
from django.urls import reverse
from django.utils import timezone

from apps.compras.models import AlertaAbastecimiento, EstadoCompra, LineaCompra
from apps.inventario.models import MovimientoInventario
from apps.produccion.models import Conflicto
from apps.ventas.credito import exceden_cupo
from apps.ventas.models import EstadoPedido, Pedido

from ..mayoristas import solicitudes_pendientes
from .base import DIAS_CONFLICTOS, MAX_FILAS, Fila, Tarjeta, _filas_pedidos, _puede, _tarea
from .dia import _sin_material


def _propuestas() -> Tarjeta:
    base = Pedido.objects.filter(estado=EstadoPedido.EVALUADO)
    numeros = list(
        base.order_by("creado_en", "numero").values_list("numero", flat=True)[:MAX_FILAS]
    )
    return _tarea(
        "propuestas",
        "Propuestas de fecha por aprobar",
        base.count(),
        f"{reverse('ventas:bandeja')}?estado={EstadoPedido.EVALUADO}",
        "Ver pedidos evaluados",
        filas=_filas_pedidos(numeros, "ventas:detalle"),
    )


def _urgentes_o_fuera_de_cupo() -> Tarjeta:
    """Pedidos evaluados cuya fecha solicitada es más corta que la sugerida o exceden cupo."""
    evaluados = list(
        Pedido.objects.filter(estado=EstadoPedido.EVALUADO)
        .select_related("cliente")
        .prefetch_related("lineas", "pagos")
        .order_by("creado_en", "numero")
    )
    fuera_cupo = exceden_cupo(evaluados)
    urgentes_fecha = {
        pedido.pk
        for pedido in evaluados
        if pedido.fecha_solicitada is not None
        and pedido.fecha_sugerida is not None
        and pedido.fecha_solicitada < pedido.fecha_sugerida
    }
    encontrados = [
        pedido for pedido in evaluados if pedido.pk in urgentes_fecha or pedido.pk in fuera_cupo
    ]
    partes = []
    if urgentes_fecha:
        partes.append(f"{len(urgentes_fecha)} por fecha solicitada")
    if fuera_cupo:
        partes.append(f"{len(fuera_cupo)} por cupo de crédito")
    return _tarea(
        "urgentes_cupo",
        "Urgentes o fuera de cupo",
        len(encontrados),
        f"{reverse('ventas:bandeja')}?estado={EstadoPedido.EVALUADO}",
        "Revisar pedidos evaluados",
        detalle=" · ".join(partes),
        filas=_filas_pedidos([p.numero for p in encontrados[:MAX_FILAS]], "ventas:detalle"),
        urgente=bool(encontrados),
        texto_urgente="Requiere decisión",
    )


def _mayoristas() -> Tarjeta:
    pendientes = solicitudes_pendientes()
    primeras = list(pendientes.values_list("pk", "razon_social")[:MAX_FILAS])
    return _tarea(
        "mayoristas",
        "Cuentas mayoristas por decidir",
        pendientes.count(),
        reverse("solicitudes_mayoristas"),
        "Revisar solicitudes",
        filas=tuple(
            Fila(razon, reverse("solicitud_mayorista_detalle", args=[pk])) for pk, razon in primeras
        ),
    )


def _ajustes() -> Tarjeta:
    numero = MovimientoInventario.objects.filter(aplicado_en__isnull=True).count()
    return _tarea(
        "ajustes",
        "Ajustes de inventario por aprobar",
        numero,
        reverse("inventario"),
        "Revisar ajustes",
    )


def _compras_por_aprobar() -> Tarjeta:
    """Alertas abiertas cuyo material no tiene una orden en trámite: piden aprobar una compra."""
    en_tramite = LineaCompra.objects.filter(material=OuterRef("material")).exclude(
        orden__estado=EstadoCompra.RECIBIDA
    )
    base = AlertaAbastecimiento.objects.filter(cerrada_en__isnull=True).filter(~Exists(en_tramite))
    materiales = list(
        base.order_by("fecha_quiebre", "material__codigo").values_list(
            "material__nombre", flat=True
        )[:MAX_FILAS]
    )
    url = reverse("ordenes_compra")
    return _tarea(
        "compras",
        "Compras por aprobar",
        base.count(),
        url,
        "Ir a órdenes de compra",
        detalle="Alertas de material sin orden en trámite",
        filas=tuple(Fila(nombre, url) for nombre in materiales),
    )


def _conflictos() -> Tarjeta:
    desde = timezone.now() - timedelta(days=DIAS_CONFLICTOS)
    numero = Conflicto.objects.filter(evento__recibido_en__gte=desde).count()
    return _tarea(
        "conflictos",
        "Conflictos del taller",
        numero,
        reverse("produccion:conflictos"),
        "Revisar conflictos",
        detalle=f"Últimos {DIAS_CONFLICTOS} días",
    )


def tarjetas_por_decidir(usuario: Any) -> list[Tarjeta]:
    """Lo que espera la decisión del dueño; cada tarjeta exige el permiso de decidirlo."""
    tarjetas = []
    if _puede(usuario, "ventas.aprobar_pedido", "ventas.ver_bandeja"):
        tarjetas.append(_propuestas())
        tarjetas.append(_urgentes_o_fuera_de_cupo())
    if _puede(usuario, "cuentas.decidir_solicitud_mayorista"):
        tarjetas.append(_mayoristas())
    if _puede(usuario, "inventario.aprobar_ajuste", "inventario.registrar_movimiento"):
        tarjetas.append(_ajustes())
    if _puede(usuario, "compras.aprobar_orden", "compras.tramitar_orden"):
        tarjetas.append(_compras_por_aprobar())
    if _puede(usuario, "produccion.generar_orden"):
        tarjetas.append(_conflictos())
    if _puede(usuario, "ventas.aprobar_pedido", "ventas.ver_bandeja"):
        tarjetas.append(_sin_material())
    return tarjetas
