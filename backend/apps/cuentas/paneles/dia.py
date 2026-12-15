"""Panel del día de administración y del dueño (HU-76)."""

from datetime import date
from decimal import Decimal
from typing import Any

from django.db.models import Count, Q
from django.urls import reverse
from django.utils import timezone

from apps.catalogo.services import pesos
from apps.compras.models import AlertaAbastecimiento, EstadoCompra, OrdenCompra
from apps.cuentas.models import Rol
from apps.facturacion.models import DocumentoTributario, EstadoDocumento
from apps.flujo.bandejas import pedidos_sin_visto_bueno, por_atender
from apps.tienda.conciliacion import pedidos_por_conciliar, pedidos_sin_material, puede_conciliar
from apps.ventas.cobranza import cobranza_vencida
from apps.ventas.despachos import ESTADOS_DESPACHABLES
from apps.ventas.models import Canal, Despacho, EstadoDespacho, EstadoPedido, Pedido

from .base import MAX_FILAS, Fila, Tarjeta, _filas_pedidos, _plural, _puede, _tarea
from .indicadores import _tarjeta_flujo


def _pedidos_por_revisar() -> Tarjeta:
    """Pedidos de todos los canales en revisión; el detalle separa los del portal."""
    base = Pedido.objects.filter(estado=EstadoPedido.PENDIENTE_REVISION)
    conteo = base.aggregate(total=Count("pk"), portal=Count("pk", filter=Q(canal=Canal.PORTAL)))
    numeros = list(
        base.order_by("creado_en", "numero").values_list("numero", flat=True)[:MAX_FILAS]
    )
    portal = conteo["portal"]
    return _tarea(
        "por_revisar",
        "Pedidos por revisar",
        conteo["total"],
        f"{reverse('ventas:bandeja')}?estado={EstadoPedido.PENDIENTE_REVISION}",
        "Ver pedidos por revisar",
        detalle=f"{_plural(portal, 'solicitud', 'solicitudes')} del portal" if portal else "",
        filas=_filas_pedidos(numeros, "ventas:detalle"),
    )


def _despachos_de_hoy(hoy: date) -> Tarjeta:
    """Pedidos listos para despachar con fecha comprometida hoy o ya vencida."""
    base = Pedido.objects.filter(estado__in=ESTADOS_DESPACHABLES, fecha_comprometida__lte=hoy)
    conteo = base.aggregate(
        total=Count("pk"), atrasados=Count("pk", filter=Q(fecha_comprometida__lt=hoy))
    )
    numeros = list(
        base.order_by("fecha_comprometida", "numero").values_list("numero", flat=True)[:MAX_FILAS]
    )
    atrasados = conteo["atrasados"]
    return _tarea(
        "despachos",
        "Despachos para hoy",
        conteo["total"],
        f"{reverse('ventas:bandeja')}?estado={EstadoPedido.EN_PRODUCCION}",
        "Ver pedidos en producción",
        detalle=f"{_plural(atrasados, 'atrasado', 'atrasados')}" if atrasados else "",
        filas=_filas_pedidos(numeros, "ventas:despachos"),
        urgente=bool(atrasados),
    )


def _entregas_en_camino(hoy: date) -> Tarjeta:
    """Despachos en tránsito que salieron hasta hoy: falta registrar si se entregaron."""
    base = Despacho.objects.filter(estado=EstadoDespacho.EN_TRANSITO, fecha__lte=hoy)
    conteo = base.aggregate(total=Count("pk"), hoy=Count("pk", filter=Q(fecha=hoy)))
    numeros = list(
        base.order_by("fecha", "pk").values_list("pedido__numero", flat=True)[:MAX_FILAS]
    )
    anteriores = conteo["total"] - conteo["hoy"]
    return _tarea(
        "entregas",
        "Entregas por confirmar",
        conteo["total"],
        f"{reverse('ventas:bandeja')}?estado={EstadoPedido.PARCIALMENTE_DESPACHADO}",
        "Ver pedidos despachados",
        detalle=(
            f"{_plural(conteo['hoy'], 'salió', 'salieron')} hoy"
            + (
                f", {_plural(anteriores, 'de días anteriores', 'de días anteriores')}"
                if anteriores
                else ""
            )
        ),
        filas=tuple(dict.fromkeys(_filas_pedidos(numeros, "ventas:despachos"))),
    )


def _documentos_por_resolver(destino: str) -> Tarjeta:
    """Boletas, facturas, guías y notas en cola, rechazadas o por conciliar con OpenFactura."""
    base = DocumentoTributario.objects.filter(
        estado__in=(EstadoDocumento.PENDIENTE, EstadoDocumento.RECHAZADO, EstadoDocumento.CONCILIAR)
    )
    conteo = base.aggregate(
        total=Count("pk"),
        problemas=Count("pk", filter=~Q(estado=EstadoDocumento.PENDIENTE)),
    )
    numeros = list(
        base.filter(despacho__isnull=False)
        .order_by("despacho__pedido__numero")
        .values_list("despacho__pedido__numero", flat=True)
        .distinct()[:MAX_FILAS]
    )
    problemas = conteo["problemas"]
    return _tarea(
        "documentos",
        "Documentos tributarios",
        conteo["total"],
        reverse("ventas:documentos", args=[numeros[0]]) if numeros else destino,
        "Revisar documentos",
        detalle=(
            f"{_plural(problemas, 'rechazado o por conciliar', 'rechazados o por conciliar')}"
            if problemas
            else "En cola de envío"
        ),
        filas=_filas_pedidos(numeros, "ventas:documentos"),
        urgente=bool(problemas),
        texto_urgente="Requiere atención",
    )


def _cobranza(hoy: date, destino: str) -> Tarjeta:
    vencidos = sorted(cobranza_vencida(hoy), key=lambda fila: (fila[2], fila[0].numero))
    total = sum((saldo for _, saldo, _ in vencidos), Decimal(0))
    numeros = [pedido.numero for pedido, _, _ in vencidos[:MAX_FILAS]]
    tarjeta = _tarea(
        "cobranza",
        "Cobranza vencida",
        len(vencidos),
        reverse("ventas:cobranza", args=[numeros[0]]) if numeros else destino,
        "Revisar cobranza",
        detalle=f"Saldo vencido {pesos(total)}",
        filas=_filas_pedidos(numeros, "ventas:cobranza"),
        urgente=True,
        texto_urgente="Vencida",
    )
    return tarjeta


def _recepciones(hoy: date) -> Tarjeta:
    """Órdenes emitidas o con recepción parcial que debían llegar hasta hoy."""
    base = OrdenCompra.objects.filter(
        estado__in=(EstadoCompra.EMITIDA, EstadoCompra.PARCIAL), fecha_estimada__lte=hoy
    )
    conteo = base.aggregate(
        total=Count("pk"), atrasadas=Count("pk", filter=Q(fecha_estimada__lt=hoy))
    )
    ordenes = list(
        base.order_by("fecha_estimada", "pk").values_list("pk", "proveedor__nombre")[:MAX_FILAS]
    )
    atrasadas = conteo["atrasadas"]
    url = reverse("ordenes_compra")
    return _tarea(
        "recepciones",
        "Recepciones de compra",
        conteo["total"],
        url,
        "Ir a órdenes de compra",
        detalle=_plural(atrasadas, "atrasada", "atrasadas") if atrasadas else "Esperadas hoy",
        filas=tuple(Fila(f"Orden N° {pk} · {proveedor}", url) for pk, proveedor in ordenes),
        urgente=bool(atrasadas),
    )


def _alertas_material() -> Tarjeta:
    base = AlertaAbastecimiento.objects.filter(cerrada_en__isnull=True)
    materiales = list(
        base.order_by("fecha_quiebre", "material__codigo").values_list(
            "material__nombre", flat=True
        )[:MAX_FILAS]
    )
    url = reverse("ordenes_compra")
    return _tarea(
        "alertas",
        "Alertas de material",
        base.count(),
        url,
        "Ver alertas de abastecimiento",
        filas=tuple(Fila(nombre, url) for nombre in materiales),
    )


def _webpay(destino: str) -> Tarjeta:
    numero = pedidos_por_conciliar(Pedido.objects.all()).count()
    return _tarea(
        "webpay",
        "Pagos de Webpay por conciliar",
        numero,
        f"{destino}?conciliar=1",
        "Conciliar pagos",
    )


def _sin_material() -> Tarjeta:
    numero = pedidos_sin_material(Pedido.objects.all()).count()
    return _tarea(
        "sin_material",
        "Pedidos de tienda pagados sin material",
        numero,
        f"{reverse('ventas:bandeja')}?sin_material=1",
        "Ver pedidos sin material",
        urgente=True,
        texto_urgente="Requiere atención",
    )


def tarjetas_del_dia(usuario: Any, *, sin_material: bool = True) -> list[Tarjeta]:
    """Tareas del día de administración; el dueño las ve en una sección aparte."""
    hoy = timezone.localdate()
    tarjetas = []
    destino_finanzas = reverse(
        "ventas:bandeja" if _puede(usuario, "ventas.ver_bandeja") else "finanzas"
    )
    if _puede(usuario, "ventas.ver_bandeja"):
        tarjetas.append(_pedidos_por_revisar())
    if _puede(usuario, "inventario.revisar_materiales"):
        pendientes = pedidos_sin_visto_bueno()
        tarjetas.append(
            _tarea(
                "visto_bueno_materiales",
                "Pedidos pendientes de visto bueno de materiales",
                len(pendientes),
                reverse("disponibilidad_materiales"),
                "Revisar materiales",
                filas=_filas_pedidos(
                    [pedido.numero for pedido, _, _ in pendientes[:MAX_FILAS]],
                    "ventas:detalle",
                ),
            )
        )
    if usuario.rol == Rol.JEFE_PRODUCCION:
        pendientes_orden = por_atender(usuario)
        tarjetas.append(
            _tarea(
                "ordenes_por_preparar",
                "Pedidos confirmados por producir",
                len(pendientes_orden),
                reverse("flujo:por_atender"),
                "Ver todos los pedidos pendientes",
                filas=tuple(
                    Fila(tarea.titulo, tarea.url) for tarea in pendientes_orden[:MAX_FILAS]
                ),
            )
        )
    if _puede(usuario, "ventas.registrar_despacho"):
        tarjetas += [_despachos_de_hoy(hoy), _entregas_en_camino(hoy)]
    if _puede(usuario, "facturacion.gestionar_documentos"):
        tarjetas.append(_documentos_por_resolver(destino_finanzas))
    if _puede(usuario, "ventas.gestionar_cobranza"):
        tarjetas.append(_cobranza(hoy, destino_finanzas))
    if _puede(usuario, "compras.tramitar_orden"):
        tarjetas += [_recepciones(hoy), _alertas_material()]
    if puede_conciliar(usuario):
        tarjetas.append(_webpay(destino_finanzas))
    if sin_material and _puede(usuario, "ventas.ver_bandeja"):
        tarjetas.append(_sin_material())
    if _puede(usuario, "flujo.ver_tablero") and not _puede(usuario, "cuentas.ver_bitacora"):
        tarjetas.append(_tarjeta_flujo(usuario, indicador=False))
    return tarjetas
