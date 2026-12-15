"""Bandeja «Por atender» por sección y derivación al dueño (HU-108)."""

from dataclasses import dataclass
from datetime import datetime
from typing import Any

from django.db.models import Exists, F, OuterRef, Q, Sum
from django.db.models.functions import Coalesce
from django.urls import reverse

from apps.cuentas.models import AsignacionRol, Rol, Usuario
from apps.facturacion.facturable import despachos_facturables
from apps.inventario.revisiones import resumen_por_revisar_bodega
from apps.produccion.models import EstadoProduccion, Lote, OrdenTrabajo, RecepcionLote
from apps.produccion.taller import lotes_del_operario
from apps.ventas.models import Canal, EstadoPedido, OrigenAtencion, Pedido

from .etapas import Etapa

LIMITE_BANDEJA = 50

ROLES_SECCION_FLUJO: tuple[Rol, ...] = (
    Rol.JEFE_COMERCIAL,
    Rol.JEFE_BODEGA,
    Rol.JEFE_PRODUCCION,
    Rol.FINANZAS,
)


@dataclass(frozen=True)
class Tarea:
    """Una entrega validada recibida de la etapa anterior que espera acción."""

    etapa: Etapa
    titulo: str
    referencia: str
    detalle: str
    url: str
    texto_accion: str
    desde: datetime
    rol_seccion: Rol
    delegada_al_dueno: bool = False


def roles_sin_responsable() -> list[Rol]:
    """Roles de sección que hoy no tienen ninguna cuenta activa asignada (CA-108.5)."""
    con_persona = set(
        AsignacionRol.objects.filter(
            rol__in=ROLES_SECCION_FLUJO,
            revocado_en__isnull=True,
            usuario__is_active=True,
        ).values_list("rol", flat=True)
    )
    return [rol for rol in ROLES_SECCION_FLUJO if rol not in con_persona]


def pedidos_sin_visto_bueno():
    """Pedidos evaluados que Bodega aún debe revisar."""
    evaluados = (
        Pedido.objects.filter(estado=EstadoPedido.EVALUADO)
        .exclude(canal=Canal.TIENDA)
        .select_related("cliente")
        .prefetch_related("lineas")
        .order_by("creado_en", "numero")[:LIMITE_BANDEJA]
    )
    return resumen_por_revisar_bodega(evaluados)


def _tareas_bodega(*, delegada: bool = False) -> list[Tarea]:
    tareas: list[Tarea] = []
    url_disponibilidad = reverse("disponibilidad_materiales")
    for pedido, _revision, resumen_materiales in pedidos_sin_visto_bueno():
        tareas.append(
            Tarea(
                etapa=Etapa.MATERIALES,
                titulo=f"Pedido N° {pedido.numero}",
                referencia=pedido.cliente.razon_social,
                detalle=resumen_materiales,
                url=f"{url_disponibilidad}#revision-pedido-{pedido.numero}",
                texto_accion="Revisar materiales",
                desde=pedido.creado_en,
                rol_seccion=Rol.JEFE_BODEGA,
                delegada_al_dueno=delegada,
            )
        )
    # Etapa 6: lotes/órdenes terminados pendientes de recepción en bodega (HU-106, CA-106.1).
    url_recepciones = reverse("recepciones_bodega")
    lotes_terminados = list(
        Lote.objects.filter(
            estado=EstadoProduccion.TERMINADO,
            orden__pedido__estado__in=(
                EstadoPedido.EN_PRODUCCION,
                EstadoPedido.PARCIALMENTE_DESPACHADO,
            ),
        )
        .annotate(
            recibidas=Coalesce(Sum("recepciones_bodega__conformes"), 0),
            diferencias=Coalesce(Sum("recepciones_bodega__diferencia"), 0),
        )
        .filter(cantidad__gt=F("recibidas") + F("diferencias"))
        .select_related("orden__pedido__cliente")
        .order_by("orden__creada_en", "orden__numero", "posicion")[:LIMITE_BANDEJA]
    )
    ordenes_con_lote: set[int] = set()
    for lote in lotes_terminados:
        ordenes_con_lote.add(lote.orden_id)
        pendientes = lote.cantidad - (int(lote.recibidas) + int(lote.diferencias))
        tareas.append(
            Tarea(
                etapa=Etapa.RECEPCION,
                titulo=f"Lote {lote} (Pedido N° {lote.orden.pedido.numero})",
                referencia=lote.orden.pedido.cliente.razon_social,
                detalle=(
                    f"Por recibir en bodega: {pendientes} de {lote.cantidad} correas terminadas"
                ),
                url=f"{url_recepciones}#recibir-lote-{lote.pk}",
                texto_accion="Recibir lote",
                desde=lote.orden.creada_en,
                rol_seccion=Rol.JEFE_BODEGA,
                delegada_al_dueno=delegada,
            )
        )
    tiene_lotes = Exists(Lote.objects.filter(orden_id=OuterRef("pk")))
    ordenes_sin_lotes = (
        OrdenTrabajo.objects.filter(
            estado=EstadoProduccion.TERMINADO,
            pedido__estado=EstadoPedido.EN_PRODUCCION,
        )
        .filter(~tiene_lotes)
        .exclude(pk__in=ordenes_con_lote)
        .select_related("pedido__cliente")
        .order_by("creada_en", "numero")[:LIMITE_BANDEJA]
    )
    for orden in ordenes_sin_lotes:
        tareas.append(
            Tarea(
                etapa=Etapa.RECEPCION,
                titulo=f"Orden N° {orden.numero} (Pedido N° {orden.pedido.numero})",
                referencia=orden.pedido.cliente.razon_social,
                detalle="Lote terminado pendiente de recepción conforme",
                url=url_recepciones,
                texto_accion="Recibir lote",
                desde=orden.creada_en,
                rol_seccion=Rol.JEFE_BODEGA,
                delegada_al_dueno=delegada,
            )
        )
    # Preparación en bodega de pedidos minoristas atendidos desde stock terminado (sin OT).
    por_preparar_stock = (
        Pedido.objects.filter(
            estado__in=(EstadoPedido.CONFIRMADO, EstadoPedido.PARCIALMENTE_DESPACHADO),
            origen_atencion=OrigenAtencion.STOCK_PT,
        )
        .select_related("cliente")
        .annotate(total_correas=Coalesce(Sum("lineas__cantidad"), 0))
        .order_by("fecha_comprometida", "numero")[:LIMITE_BANDEJA]
    )
    for pedido in por_preparar_stock:
        tareas.append(
            Tarea(
                etapa=Etapa.PREPARACION,
                titulo=f"Pedido N° {pedido.numero}",
                referencia=pedido.cliente.razon_social,
                detalle=(
                    f"Recoger y preparar {pedido.total_correas} correas desde bodega de terminados"
                ),
                url=reverse("ventas:despachos", args=[pedido.numero]),
                texto_accion="Preparar y despachar",
                desde=pedido.creado_en,
                rol_seccion=Rol.JEFE_BODEGA,
                delegada_al_dueno=delegada,
            )
        )
    return tareas


def _tareas_produccion(usuario: Any, *, delegada: bool = False) -> list[Tarea]:
    tiene_orden = Exists(OrdenTrabajo.objects.filter(pedido_id=OuterRef("pk")))
    confirmados = (
        Pedido.objects.filter(estado=EstadoPedido.CONFIRMADO)
        .exclude(origen_atencion=OrigenAtencion.STOCK_PT)
        .filter(~tiene_orden)
        .select_related("cliente")
        .order_by("fecha_comprometida", "numero")[:LIMITE_BANDEJA]
    )
    puede_generar = bool(usuario.has_perm("produccion.generar_orden"))
    url_bandeja = reverse("produccion:bandeja")
    tareas: list[Tarea] = []
    for pedido in confirmados:
        tareas.append(
            Tarea(
                etapa=Etapa.ORDEN,
                titulo=f"Pedido N° {pedido.numero}",
                referencia=pedido.cliente.razon_social,
                detalle="Pedido confirmado, pendiente de preparar la orden de trabajo",
                url=reverse("produccion:preparar", args=[pedido.numero])
                if puede_generar
                else url_bandeja,
                texto_accion="Preparar orden" if puede_generar else "Ver órdenes",
                desde=pedido.creado_en,
                rol_seccion=Rol.JEFE_PRODUCCION,
                delegada_al_dueno=delegada,
            )
        )
    return tareas


def _tareas_comercial(*, delegada: bool = False) -> list[Tarea]:
    tareas: list[Tarea] = []
    # Etapa 1: pedidos por evaluar.
    por_evaluar = (
        Pedido.objects.filter(estado=EstadoPedido.PENDIENTE_REVISION)
        .select_related("cliente")
        .order_by("creado_en", "numero")[:LIMITE_BANDEJA]
    )
    for pedido in por_evaluar:
        tareas.append(
            Tarea(
                etapa=Etapa.EVALUACION,
                titulo=f"Pedido N° {pedido.numero}",
                referencia=pedido.cliente.razon_social,
                detalle="Pendiente de revisión y evaluación",
                url=reverse("ventas:detalle", args=[pedido.numero]),
                texto_accion="Revisar pedido",
                desde=pedido.creado_en,
                rol_seccion=Rol.JEFE_COMERCIAL,
                delegada_al_dueno=delegada,
            )
        )
    # Etapa 7: pedidos con recepción conforme o despacho en tránsito pendientes de entrega.
    tiene_recepcion_conforme = Exists(
        RecepcionLote.objects.filter(lote__orden__pedido_id=OuterRef("pk"), conformes__gt=0)
    )
    por_despachar = (
        Pedido.objects.filter(
            Q(estado=EstadoPedido.EN_PRODUCCION) & tiene_recepcion_conforme
            | Q(estado__in=(EstadoPedido.PARCIALMENTE_DESPACHADO, EstadoPedido.DESPACHADO))
        )
        .select_related("cliente")
        .order_by("fecha_comprometida", "numero")[:LIMITE_BANDEJA]
    )
    for pedido in por_despachar:
        tareas.append(
            Tarea(
                etapa=Etapa.ENTREGA,
                titulo=f"Pedido N° {pedido.numero}",
                referencia=pedido.cliente.razon_social,
                detalle="Despacho o confirmación de entrega pendiente",
                url=reverse("ventas:despachos", args=[pedido.numero]),
                texto_accion="Gestionar despacho",
                desde=pedido.creado_en,
                rol_seccion=Rol.JEFE_COMERCIAL,
                delegada_al_dueno=delegada,
            )
        )
    return tareas


def _tareas_finanzas(*, delegada: bool = False) -> list[Tarea]:
    despachos = (
        despachos_facturables()
        .select_related("pedido__cliente")
        .order_by("resuelto_en", "pk")[:LIMITE_BANDEJA]
    )
    tareas: list[Tarea] = []
    for despacho in despachos:
        tareas.append(
            Tarea(
                etapa=Etapa.FACTURACION,
                titulo=f"Despacho #{despacho.pk} (Pedido N° {despacho.pedido.numero})",
                referencia=despacho.pedido.cliente.razon_social,
                detalle="Entrega confirmada pendiente de documento tributario",
                url=reverse("ventas:documentos", args=[despacho.pedido.numero]),
                texto_accion="Emitir documento",
                desde=despacho.resuelto_en or despacho.pedido.creado_en,
                rol_seccion=Rol.FINANZAS,
                delegada_al_dueno=delegada,
            )
        )
    return tareas


def _tareas_operario(usuario: Usuario) -> list[Tarea]:
    tareas: list[Tarea] = []
    for fila in lotes_del_operario(usuario)[:LIMITE_BANDEJA]:
        lote = fila["lote"]
        estaciones = [saldo.estacion.nombre for saldo in fila["saldos"]]
        tareas.append(
            Tarea(
                etapa=Etapa.FABRICACION,
                titulo=f"Lote {lote}",
                referencia=", ".join(estaciones),
                detalle=f"Lote de {lote.cantidad} correas con trabajo pendiente",
                url=reverse("produccion:taller_lote", args=[lote.codigo_qr]),
                texto_accion="Registrar avance",
                desde=lote.orden.creada_en,
                rol_seccion=Rol.OPERARIO,
            )
        )
    return tareas


def _tareas_dueno(usuario: Any) -> list[Tarea]:
    tareas: list[Tarea] = []
    # Etapa 3: pedidos evaluados que esperan aprobación del dueño.
    evaluados = (
        Pedido.objects.filter(estado__in=(EstadoPedido.EVALUADO, EstadoPedido.APROBADO))
        .select_related("cliente")
        .order_by("creado_en", "numero")[:LIMITE_BANDEJA]
    )
    for pedido in evaluados:
        por_confirmar = pedido.estado == EstadoPedido.APROBADO
        tareas.append(
            Tarea(
                etapa=Etapa.APROBACION,
                titulo=f"Pedido N° {pedido.numero}",
                referencia=pedido.cliente.razon_social,
                detalle=(
                    "Reserva realizada, pendiente de confirmar aceptación"
                    if por_confirmar
                    else "Propuesta evaluada esperando aprobación del dueño"
                ),
                url=reverse("ventas:detalle", args=[pedido.numero]),
                texto_accion="Confirmar aceptación" if por_confirmar else "Revisar y aprobar",
                desde=pedido.creado_en,
                rol_seccion=Rol.DUENO,
            )
        )
    # CA-108.5: tareas de secciones sin ninguna cuenta activa asignada derivan al dueño.
    vacios = set(roles_sin_responsable())
    if Rol.JEFE_COMERCIAL in vacios:
        tareas.extend(_tareas_comercial(delegada=True))
    if Rol.JEFE_BODEGA in vacios:
        tareas.extend(_tareas_bodega(delegada=True))
    if Rol.JEFE_PRODUCCION in vacios:
        tareas.extend(_tareas_produccion(usuario, delegada=True))
    if Rol.FINANZAS in vacios:
        tareas.extend(_tareas_finanzas(delegada=True))
    return tareas


def por_atender(usuario: Any) -> list[Tarea]:
    """Devuelve las tareas de traspaso pendientes según el rol activo del usuario."""
    if not getattr(usuario, "is_authenticated", False) or not usuario.is_active:
        return []
    rol = getattr(usuario, "rol", None)
    if rol == Rol.JEFE_BODEGA:
        return _tareas_bodega()
    if rol == Rol.JEFE_PRODUCCION:
        return _tareas_produccion(usuario)
    if rol == Rol.JEFE_COMERCIAL:
        return _tareas_comercial()
    if rol == Rol.FINANZAS:
        return _tareas_finanzas()
    if rol == Rol.OPERARIO:
        return _tareas_operario(usuario)
    if rol == Rol.DUENO:
        return _tareas_dueno(usuario)
    return []
