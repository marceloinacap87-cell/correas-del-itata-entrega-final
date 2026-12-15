"""Consultas, filtros, permisos por objeto y acciones de la lista/ficha de trabajos (HU-112)."""

from dataclasses import dataclass
from datetime import date, datetime, timedelta
from typing import Any

from django.db.models import Exists, Max, OuterRef, Q, QuerySet, Subquery
from django.urls import reverse

from apps.comun.fechas import inicio_dia
from apps.cuentas.models import ROLES_INTERNOS, Rol, Usuario
from apps.facturacion.models import DocumentoTributario, EstadoDocumento, TipoDocumento
from apps.planificacion.models import Estacion
from apps.produccion.models import (
    EstadoProduccion,
    Lote,
    OrdenTrabajo,
    RegistroAvance,
    TipoAvance,
)
from apps.ventas.models import Despacho, EstadoDespacho, EstadoPedido, Pedido

from .etapas import Etapa, EtapaActual
from .tablero import etapas_para_pedidos

TIPOS_FECHA: tuple[tuple[str, str], ...] = (
    ("creacion", "Fecha de creación"),
    ("finalizacion", "Fecha de finalización"),
    ("entrega", "Fecha de entrega confirmada"),
    ("emision", "Fecha de emisión"),
)

ESTADOS_CON_OT_OPERARIO: tuple[str, ...] = (
    EstadoPedido.EN_PRODUCCION,
    EstadoPedido.PARCIALMENTE_DESPACHADO,
    EstadoPedido.DESPACHADO,
    EstadoPedido.ENTREGADO,
)


@dataclass(frozen=True)
class AccionTrabajo:
    """Acción habilitada o próxima acción sobre un pedido en la ficha compartida."""

    etiqueta: str
    url: str
    metodo: str = "GET"  # "GET" (enlace) o "POST" (formulario directo)
    seccion: str = ""
    primaria: bool = False


def _tiene_estacion_activa(usuario: Usuario) -> bool:
    return Estacion.objects.filter(activa=True, responsable_id=usuario.pk).exists()


def pedido_asignado_a_operario(usuario: Any, pedido: Pedido) -> bool:
    """True si el operario tiene lotes asignados en sus estaciones o avances en el pedido."""
    if not getattr(usuario, "is_authenticated", False) or not usuario.is_active:
        return False
    if getattr(usuario, "rol", None) != Rol.OPERARIO:
        return False
    if RegistroAvance.objects.filter(
        lote__orden__pedido_id=pedido.pk, usuario_id=usuario.pk
    ).exists():
        return True
    if not _tiene_estacion_activa(usuario):
        return False
    return (
        pedido.estado in ESTADOS_CON_OT_OPERARIO
        and Lote.objects.filter(orden__pedido_id=pedido.pk).exists()
    )


def trabajos_visibles(usuario: Any) -> QuerySet[Pedido]:
    """Pedidos consultables en la vista compartida de trabajos según rol y asignación (CA-112.4).

    Separado de `Pedido.objects.for_user()` para no ampliar `ventas.consultar_pedidos_internos`
    a Operario ni a Administración.
    """
    if not getattr(usuario, "is_authenticated", False) or not usuario.is_active:
        return Pedido.objects.none()
    rol = getattr(usuario, "rol", None)
    if rol in ROLES_INTERNOS:
        return Pedido.objects.all()
    if rol == Rol.OPERARIO:
        con_avance_propio = Exists(
            RegistroAvance.objects.filter(
                lote__orden__pedido_id=OuterRef("pk"),
                usuario_id=usuario.pk,
            )
        )
        if _tiene_estacion_activa(usuario):
            con_lotes_activos = Exists(Lote.objects.filter(orden__pedido_id=OuterRef("pk")))
            return Pedido.objects.filter(
                con_avance_propio | (Q(estado__in=ESTADOS_CON_OT_OPERARIO) & con_lotes_activos)
            )
        return Pedido.objects.filter(con_avance_propio)
    return Pedido.objects.none()


def _limites_locales(
    desde: date | None, hasta: date | None
) -> tuple[datetime | None, datetime | None]:
    """Convierte fechas locales (America/Santiago) en límites [inicio, fin_exclusivo) aware."""
    inicio = inicio_dia(desde) if desde is not None else None
    fin_exclusivo = inicio_dia(hasta + timedelta(days=1)) if hasta is not None else None
    return inicio, fin_exclusivo


def filtrar_trabajos(
    queryset: QuerySet[Pedido],
    *,
    buscar: str = "",
    tipo_fecha: str = "creacion",
    desde: date | None = None,
    hasta: date | None = None,
) -> QuerySet[Pedido]:
    """Aplica búsqueda y filtro inclusivo de fechas sin duplicar filas (CA-112.2)."""
    texto = buscar.strip()
    if texto:
        condicion = Q(cliente__razon_social__icontains=texto) | Q(cliente__codigo__icontains=texto)
        if texto.isdigit():
            condicion |= Q(numero=int(texto))
        queryset = queryset.filter(condicion)

    if desde is None and hasta is None:
        return queryset

    inicio, fin_exclusivo = _limites_locales(desde, hasta)

    if tipo_fecha == "creacion":
        if inicio is not None:
            queryset = queryset.filter(creado_en__gte=inicio)
        if fin_exclusivo is not None:
            queryset = queryset.filter(creado_en__lt=fin_exclusivo)
        return queryset

    if tipo_fecha == "finalizacion":
        sub_cierre = (
            RegistroAvance.objects.filter(
                lote__orden__pedido_id=OuterRef("pk"),
                lote__orden__estado=EstadoProduccion.TERMINADO,
                tipo=TipoAvance.TERMINO,
            )
            .values("lote__orden__pedido_id")
            .annotate(cierre=Max("ocurrido_en"))
            .values("cierre")[:1]
        )
        queryset = queryset.annotate(fecha_cierre_produccion=Subquery(sub_cierre))
        if inicio is not None:
            queryset = queryset.filter(fecha_cierre_produccion__gte=inicio)
        if fin_exclusivo is not None:
            queryset = queryset.filter(fecha_cierre_produccion__lt=fin_exclusivo)
        return queryset

    if tipo_fecha == "entrega":
        entregas = Despacho.objects.filter(
            pedido_id=OuterRef("pk"),
            estado=EstadoDespacho.ENTREGADO,
            resuelto_en__isnull=False,
        )
        if inicio is not None:
            entregas = entregas.filter(resuelto_en__gte=inicio)
        if fin_exclusivo is not None:
            entregas = entregas.filter(resuelto_en__lt=fin_exclusivo)
        return queryset.filter(Exists(entregas))

    if tipo_fecha == "emision":
        docs = DocumentoTributario.objects.filter(
            Q(despacho__pedido_id=OuterRef("pk"))
            | Q(despachos_facturados__despacho__pedido_id=OuterRef("pk")),
            tipo__in=(TipoDocumento.FACTURA, TipoDocumento.BOLETA),
            estado=EstadoDocumento.EMITIDO,
        )
        if desde is not None:
            docs = docs.filter(fecha_emision__gte=desde)
        if hasta is not None:
            docs = docs.filter(fecha_emision__lte=hasta)
        return queryset.filter(Exists(docs))

    return queryset


def filtrar_por_etapa(
    pedidos: list[Pedido], etapa_codigo: str
) -> tuple[list[Pedido], dict[int, EtapaActual]]:
    """Calcula etapas en lote y, si corresponde, filtra por etapa sin consultas N+1."""
    mapa = etapas_para_pedidos(pedidos)
    if not etapa_codigo:
        return pedidos, mapa
    filtrados = [
        p
        for p in pedidos
        if (actual := mapa.get(p.pk)) is not None and actual.etapa == etapa_codigo
    ]
    return filtrados, mapa


def documentos_tributarios_del_pedido(pedido: Pedido) -> list[DocumentoTributario]:
    """Documentos tributarios vinculados al pedido (directos o por factura agrupada)."""
    despacho_ids = list(pedido.despachos.values_list("pk", flat=True))
    if not despacho_ids:
        return []
    return list(
        DocumentoTributario.objects.filter(
            Q(despacho_id__in=despacho_ids) | Q(despachos_facturados__despacho_id__in=despacho_ids)
        )
        .distinct()
        .order_by("fecha_emision", "pk")
    )


def proxima_accion(
    pedido: Pedido, etapa: EtapaActual | None, usuario: Any
) -> tuple[str, str, AccionTrabajo | None]:
    """Devuelve (descripcion_proxima_accion, seccion_responsable, accion_ejecutable_si_puede)."""
    if etapa is None:
        return ("Trabajo cerrado", "", None)
    seccion = str(etapa.rol_responsable.label)
    if etapa.etapa == Etapa.EVALUACION:
        accion = (
            AccionTrabajo(
                "Evaluar pedido",
                reverse("ventas:evaluar", args=[pedido.numero]),
                metodo="POST",
                seccion=seccion,
                primaria=True,
            )
            if usuario.has_perm("ventas.evaluar_pedido")
            else None
        )
        return ("Evaluar fecha y factibilidad comercial", seccion, accion)
    if etapa.etapa == Etapa.MATERIALES:
        accion = (
            AccionTrabajo(
                "Revisar materiales en bodega",
                reverse("disponibilidad_materiales"),
                seccion=seccion,
                primaria=True,
            )
            if usuario.has_perm("inventario.registrar_movimiento")
            else None
        )
        return ("Dar visto bueno de materiales en bodega", seccion, accion)
    if etapa.etapa == Etapa.APROBACION:
        accion = (
            AccionTrabajo(
                "Aprobar o confirmar propuesta",
                reverse("ventas:detalle", args=[pedido.numero]),
                seccion=seccion,
                primaria=True,
            )
            if usuario.has_perm("ventas.aprobar_pedido")
            else None
        )
        return ("Aprobar y confirmar fecha comprometida", seccion, accion)
    if etapa.etapa == Etapa.ORDEN:
        accion = (
            AccionTrabajo(
                "Preparar orden de trabajo",
                reverse("produccion:preparar", args=[pedido.numero]),
                seccion=seccion,
                primaria=True,
            )
            if usuario.has_perm("produccion.generar_orden")
            else None
        )
        return ("Generar orden de trabajo y lotes", seccion, accion)
    if etapa.etapa == Etapa.FABRICACION:
        accion = (
            AccionTrabajo(
                "Registrar avance en taller",
                reverse("produccion:escanear"),
                seccion=seccion,
                primaria=True,
            )
            if usuario.has_perm("produccion.registrar_avance")
            else None
        )
        return ("Completar fabricación en taller", seccion, accion)
    if etapa.etapa == Etapa.RECEPCION:
        accion = (
            AccionTrabajo(
                "Recibir lotes terminados",
                reverse("recepciones_bodega"),
                seccion=seccion,
                primaria=True,
            )
            if usuario.has_perm("produccion.recibir_lote")
            else None
        )
        return ("Contar y recibir producto terminado en bodega", seccion, accion)
    if etapa.etapa == Etapa.ENTREGA:
        accion = (
            AccionTrabajo(
                "Gestionar despachos y entrega",
                reverse("ventas:despachos", args=[pedido.numero]),
                seccion=seccion,
                primaria=True,
            )
            if usuario.has_perm("ventas.registrar_despacho")
            else None
        )
        return ("Despachar y confirmar entrega al cliente", seccion, accion)
    if etapa.etapa == Etapa.FACTURACION:
        accion = (
            AccionTrabajo(
                "Emitir documento tributario",
                reverse("ventas:documentos", args=[pedido.numero]),
                seccion=seccion,
                primaria=True,
            )
            if usuario.has_perm("facturacion.gestionar_documentos")
            else None
        )
        return ("Emitir boleta o factura de entregas confirmadas", seccion, accion)
    return ("Sin acción pendiente", seccion, None)


def acciones_habilitadas(
    pedido: Pedido, orden: OrdenTrabajo | None, usuario: Any
) -> list[AccionTrabajo]:
    """Lista de controles/enlaces autorizados para el rol activo sobre este pedido (CA-112.3)."""
    if getattr(usuario, "rol", None) == Rol.ADMINISTRACION:
        return []
    acciones: list[AccionTrabajo] = []
    if usuario.has_perm("ventas.ver_bandeja"):
        acciones.append(
            AccionTrabajo("Ficha comercial", reverse("ventas:detalle", args=[pedido.numero]))
        )
    if pedido.estado in (
        EstadoPedido.PENDIENTE_REVISION,
        EstadoPedido.EVALUADO,
    ) and usuario.has_perm("ventas.evaluar_pedido"):
        acciones.append(
            AccionTrabajo(
                "Evaluar pedido",
                reverse("ventas:evaluar", args=[pedido.numero]),
                metodo="POST",
            )
        )
    if pedido.estado == EstadoPedido.CONFIRMADO and usuario.has_perm("produccion.generar_orden"):
        acciones.append(
            AccionTrabajo(
                "Generar orden de trabajo",
                reverse("produccion:preparar", args=[pedido.numero]),
            )
        )
    if orden is not None and usuario.has_perm("produccion.ver_ordenes"):
        acciones.append(
            AccionTrabajo(
                f"Ver OT N° {orden.numero}",
                reverse("produccion:detalle", args=[orden.numero]),
            )
        )
    if usuario.has_perm("produccion.recibir_lote") and orden is not None:
        acciones.append(AccionTrabajo("Recepciones de bodega", reverse("recepciones_bodega")))
    if usuario.has_perm("ventas.registrar_despacho") and pedido.estado in (
        EstadoPedido.EN_PRODUCCION,
        EstadoPedido.PARCIALMENTE_DESPACHADO,
        EstadoPedido.DESPACHADO,
        EstadoPedido.ENTREGADO,
    ):
        acciones.append(
            AccionTrabajo("Despachos", reverse("ventas:despachos", args=[pedido.numero]))
        )
    if usuario.has_perm("facturacion.gestionar_documentos"):
        acciones.append(
            AccionTrabajo(
                "Documentos tributarios", reverse("ventas:documentos", args=[pedido.numero])
            )
        )
    if usuario.has_perm("facturacion.emitir_periodo"):
        acciones.append(AccionTrabajo("Facturación agrupada", reverse("factura_periodo")))
    if usuario.has_perm("ventas.aprobar_pedido"):
        acciones.append(
            AccionTrabajo("Cambios del pedido", reverse("ventas:cambios", args=[pedido.numero]))
        )
    return acciones
