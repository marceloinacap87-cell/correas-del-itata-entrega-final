"""Tablero de pedidos por etapa y detección de pedidos detenidos (HU-110, T16.12)."""

from collections import defaultdict
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal
from typing import Any

from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction
from django.db.models import Max, Q, Sum
from django.urls import reverse
from django.utils import timezone

from apps.catalogo.models import Material
from apps.cuentas.models import Bitacora, Rol, Usuario
from apps.cuentas.services import registrar
from apps.facturacion.models import DocumentoDespacho, EstadoDocumento
from apps.inventario.disponible import disponibles_reales, para_mostrar
from apps.inventario.models import ResultadoRevision, RevisionMateriales
from apps.produccion.models import (
    EstadoProduccion,
    Lote,
    OrdenTrabajo,
    RecepcionLote,
    RegistroAvance,
    TipoAvance,
)
from apps.ventas.models import Despacho, EstadoDespacho, EstadoPedido, Pedido

from .etapas import SECCION_DE_ETAPA, Etapa, EtapaActual
from .models import TiempoReferencia

ETAPAS_POR_ROL: dict[str, tuple[Etapa, ...]] = {
    Rol.DUENO: tuple(Etapa),
    Rol.JEFE_COMERCIAL: (Etapa.EVALUACION, Etapa.ENTREGA),
    Rol.JEFE_BODEGA: (Etapa.MATERIALES, Etapa.PREPARACION, Etapa.RECEPCION),
    Rol.JEFE_PRODUCCION: (Etapa.ORDEN, Etapa.FABRICACION),
    Rol.FINANZAS: (Etapa.FACTURACION,),
    Rol.OPERARIO: (Etapa.FABRICACION,),
}


@dataclass(frozen=True)
class ConteoEtapa:
    """Resumen de una etapa visible para el perfil actual (CA-110.1 a CA-110.4)."""

    etapa: Etapa
    seccion: str
    cantidad: int
    detenidos: int
    horas_referencia: int


@dataclass(frozen=True)
class PedidoDetenido:
    """Pedido cuya permanencia en la etapa actual supera el tiempo de referencia."""

    pedido: Pedido
    etapa: Etapa
    seccion: str
    desde: datetime
    antiguedad_horas: int
    horas_referencia: int
    url: str


def etapas_visibles(usuario: Any) -> tuple[Etapa, ...]:
    """Etapas que el rol activo puede supervisar (CA-110.4)."""
    if not getattr(usuario, "is_authenticated", False) or not usuario.is_active:
        return ()
    return ETAPAS_POR_ROL.get(getattr(usuario, "rol", ""), ())


def _revision_sigue_vigente(
    revision: RevisionMateriales | None,
    por_codigo: dict[str, Material],
    reales: dict[int, Decimal],
) -> bool:
    if (
        revision is None
        or revision.invalidada_en is not None
        or revision.resultado != ResultadoRevision.VISTO_BUENO
        or not revision.detalle
    ):
        return False
    for fila in revision.detalle:
        codigo = str(fila.get("codigo", ""))
        material = por_codigo.get(codigo)
        if material is None:
            return False
        necesario = Decimal(str(fila.get("necesario", "0")))
        disponible = para_mostrar(reales.get(material.pk, Decimal(0)))
        if disponible < necesario:
            return False
    return True


def _etapas_en_lote(pedidos_base: list[Pedido] | None = None) -> list[tuple[Pedido, EtapaActual]]:
    """Deriva la etapa actual de un lote de pedidos en un número constante de consultas."""
    if pedidos_base is None:
        pedidos = list(
            Pedido.objects.exclude(
                estado__in=(
                    EstadoPedido.CANCELADO,
                    EstadoPedido.RECHAZADO,
                    EstadoPedido.PENDIENTE_PAGO,
                )
            )
            .select_related("cliente")
            .order_by("creado_en", "numero")
        )
    else:
        pedidos = [
            p
            for p in pedidos_base
            if p.estado
            not in (
                EstadoPedido.CANCELADO,
                EstadoPedido.RECHAZADO,
                EstadoPedido.PENDIENTE_PAGO,
            )
        ]
    if not pedidos:
        return []
    pedido_ids = [p.pk for p in pedidos]
    revisiones = {
        rev.pedido_id: rev
        for rev in RevisionMateriales.objects.filter(
            pedido_id__in=pedido_ids,
            invalidada_en__isnull=True,
            resultado=ResultadoRevision.VISTO_BUENO,
        )
    }
    materiales = list(Material.objects.order_by("codigo"))
    por_codigo = {m.codigo: m for m in materiales}
    reales = disponibles_reales(materiales)

    ordenes = {
        orden.pedido_id: orden for orden in OrdenTrabajo.objects.filter(pedido_id__in=pedido_ids)
    }
    orden_ids = [orden.pk for orden in ordenes.values()]
    lotes_por_orden: dict[int, list[tuple[int, int]]] = defaultdict(list)
    if orden_ids:
        for orden_id, lote_id, cantidad in Lote.objects.filter(orden_id__in=orden_ids).values_list(
            "orden_id", "pk", "cantidad"
        ):
            lotes_por_orden[orden_id].append((lote_id, int(cantidad)))
    recepciones_por_lote: dict[int, tuple[int, datetime | None]] = (
        {
            int(fila["lote_id"]): (
                int(fila["conf"] or 0) + int(fila["dif"] or 0),
                fila["ultima"],
            )
            for fila in RecepcionLote.objects.filter(lote__orden_id__in=orden_ids)
            .values("lote_id")
            .annotate(
                conf=Sum("conformes", default=0),
                dif=Sum("diferencia", default=0),
                ultima=Max("creada_en"),
            )
        }
        if orden_ids
        else {}
    )
    ultimos_terminos: dict[int, datetime] = (
        {
            int(fila["lote__orden_id"]): fila["ultimo"]
            for fila in RegistroAvance.objects.filter(
                lote__orden_id__in=orden_ids, tipo=TipoAvance.TERMINO
            )
            .values("lote__orden_id")
            .annotate(ultimo=Max("ocurrido_en"))
            if fila["ultimo"] is not None
        }
        if orden_ids
        else {}
    )
    despachos_por_pedido: dict[int, list[Despacho]] = defaultdict(list)
    despacho_ids: list[int] = []
    for despacho in Despacho.objects.filter(pedido_id__in=pedido_ids).order_by("resuelto_en", "pk"):
        despachos_por_pedido[despacho.pedido_id].append(despacho)
        despacho_ids.append(despacho.pk)
    emitidos = (
        set(
            DocumentoDespacho.objects.filter(
                despacho_id__in=despacho_ids,
                es_base=True,
                documento__estado=EstadoDocumento.EMITIDO,
            ).values_list("despacho_id", flat=True)
        )
        if despacho_ids
        else set()
    )

    bitacora_pedido: dict[tuple[int, str], datetime] = {}
    bitacora_despacho: dict[int, datetime] = {}
    # Solo los registros de estos pedidos y despachos: el filtro por (entidad, entidad_id) usa el
    # índice de la bitácora y evita recorrer toda su historia en cada carga del tablero.
    filtro_entidades = Q(entidad="ventas.pedido", entidad_id__in=pedido_ids)
    if despacho_ids:
        filtro_entidades |= Q(entidad="ventas.despacho", entidad_id__in=despacho_ids)
    for entidad, entidad_id, accion, creado_en in (
        Bitacora.objects.filter(
            filtro_entidades,
            accion__in=(
                "evaluar_pedido",
                "aprobar_pedido",
                "aprobar_sin_visto_bueno",
                "confirmar_propuesta",
                "registrar_despacho",
            ),
        )
        .order_by("creado_en", "pk")
        .values_list("entidad", "entidad_id", "accion", "creado_en")
    ):
        if entidad == "ventas.pedido":
            bitacora_pedido.setdefault((int(entidad_id), accion), creado_en)
        elif entidad == "ventas.despacho" and accion == "registrar_despacho":
            bitacora_despacho.setdefault(int(entidad_id), creado_en)

    resultados: list[tuple[Pedido, EtapaActual]] = []
    for pedido in pedidos:
        estado = pedido.estado
        actual: EtapaActual | None = None
        if estado == EstadoPedido.PENDIENTE_REVISION:
            actual = EtapaActual(
                Etapa.EVALUACION, SECCION_DE_ETAPA[Etapa.EVALUACION], pedido.creado_en
            )
        elif estado == EstadoPedido.EVALUADO:
            rev = revisiones.get(pedido.pk)
            if _revision_sigue_vigente(rev, por_codigo, reales) and rev is not None:
                actual = EtapaActual(
                    Etapa.APROBACION, SECCION_DE_ETAPA[Etapa.APROBACION], rev.creada_en
                )
            else:
                desde = bitacora_pedido.get((pedido.pk, "evaluar_pedido"), pedido.creado_en)
                actual = EtapaActual(Etapa.MATERIALES, SECCION_DE_ETAPA[Etapa.MATERIALES], desde)
        elif estado == EstadoPedido.APROBADO:
            desde = (
                bitacora_pedido.get((pedido.pk, "aprobar_pedido"))
                or bitacora_pedido.get((pedido.pk, "aprobar_sin_visto_bueno"))
                or pedido.creado_en
            )
            actual = EtapaActual(Etapa.APROBACION, SECCION_DE_ETAPA[Etapa.APROBACION], desde)
        elif estado == EstadoPedido.CONFIRMADO:
            desde = bitacora_pedido.get((pedido.pk, "confirmar_propuesta"), pedido.creado_en)
            actual = EtapaActual(Etapa.ORDEN, SECCION_DE_ETAPA[Etapa.ORDEN], desde)
        elif estado == EstadoPedido.EN_PRODUCCION:
            orden = ordenes.get(pedido.pk)
            if orden is not None and orden.estado == EstadoProduccion.TERMINADO:
                lotes_orden = lotes_por_orden.get(orden.pk, ())
                if lotes_orden and all(
                    recepciones_por_lote.get(lote_id, (0, None))[0] >= cantidad
                    for lote_id, cantidad in lotes_orden
                ):
                    fechas_rec: list[datetime] = []
                    for lote_id, _ in lotes_orden:
                        _, fecha_rec = recepciones_por_lote.get(lote_id, (0, None))
                        if fecha_rec is not None:
                            fechas_rec.append(fecha_rec)
                    desde = max(fechas_rec) if fechas_rec else orden.creada_en
                    actual = EtapaActual(Etapa.ENTREGA, SECCION_DE_ETAPA[Etapa.ENTREGA], desde)
                else:
                    desde = ultimos_terminos.get(orden.pk, orden.creada_en)
                    actual = EtapaActual(Etapa.RECEPCION, SECCION_DE_ETAPA[Etapa.RECEPCION], desde)
            else:
                desde = orden.creada_en if orden is not None else pedido.creado_en
                actual = EtapaActual(Etapa.FABRICACION, SECCION_DE_ETAPA[Etapa.FABRICACION], desde)
        elif estado in (EstadoPedido.PARCIALMENTE_DESPACHADO, EstadoPedido.DESPACHADO):
            fechas_desp = [
                bitacora_despacho[d.pk]
                for d in despachos_por_pedido.get(pedido.pk, ())
                if d.pk in bitacora_despacho
            ]
            desde = min(fechas_desp) if fechas_desp else pedido.creado_en
            actual = EtapaActual(Etapa.ENTREGA, SECCION_DE_ETAPA[Etapa.ENTREGA], desde)
        else:
            pendiente = next(
                (
                    d
                    for d in despachos_por_pedido.get(pedido.pk, ())
                    if d.estado == EstadoDespacho.ENTREGADO and d.pk not in emitidos
                ),
                None,
            )
            if pendiente is not None:
                actual = EtapaActual(
                    Etapa.FACTURACION,
                    SECCION_DE_ETAPA[Etapa.FACTURACION],
                    pendiente.resuelto_en or pedido.creado_en,
                )
        if actual is not None:
            resultados.append((pedido, actual))
    return resultados


def etapas_para_pedidos(pedidos: list[Pedido]) -> dict[int, EtapaActual]:
    """Mapa pedido_id → EtapaActual en consultas constantes, sin N+1 (HU-112)."""
    return {pedido.pk: actual for pedido, actual in _etapas_en_lote(pedidos)}


def calcular_tablero(
    usuario: Any, *, ahora: datetime | None = None
) -> tuple[list[ConteoEtapa], list[PedidoDetenido]]:
    visibles = etapas_visibles(usuario)
    if not visibles:
        return [], []
    instante = ahora or timezone.now()
    tiempos = {Etapa(fila.etapa): int(fila.horas) for fila in TiempoReferencia.objects.all()}
    pares = _etapas_en_lote()
    puede_trazabilidad = bool(usuario.has_perm("flujo.ver_trazabilidad"))
    puede_detalle = bool(usuario.has_perm("ventas.ver_bandeja"))
    url_bandeja = reverse("flujo:por_atender")

    conteos: dict[Etapa, int] = dict.fromkeys(visibles, 0)
    detenidos_por_etapa: dict[Etapa, int] = dict.fromkeys(visibles, 0)
    lista_detenidos: list[PedidoDetenido] = []
    conjunto_visibles = set(visibles)

    for pedido, actual in pares:
        if actual.etapa not in conjunto_visibles:
            continue
        conteos[actual.etapa] += 1
        umbral_horas = tiempos.get(actual.etapa)
        if umbral_horas is None:
            continue
        transcurrido_seg = max(0.0, (instante - actual.desde).total_seconds())
        if transcurrido_seg > umbral_horas * 3600:
            detenidos_por_etapa[actual.etapa] += 1
            if puede_trazabilidad:
                url = reverse("ventas:trazabilidad", args=[pedido.numero])
            elif puede_detalle:
                url = reverse("ventas:detalle", args=[pedido.numero])
            else:
                url = url_bandeja
            lista_detenidos.append(
                PedidoDetenido(
                    pedido=pedido,
                    etapa=actual.etapa,
                    seccion=str(actual.rol_responsable.label),
                    desde=actual.desde,
                    antiguedad_horas=int(transcurrido_seg // 3600),
                    horas_referencia=umbral_horas,
                    url=url,
                )
            )

    lista_detenidos.sort(key=lambda item: (-item.antiguedad_horas, item.pedido.numero))
    resumen = [
        ConteoEtapa(
            etapa=etapa,
            seccion=str(SECCION_DE_ETAPA[etapa].label),
            cantidad=conteos[etapa],
            detenidos=detenidos_por_etapa[etapa],
            horas_referencia=tiempos.get(etapa, 0),
        )
        for etapa in visibles
    ]
    return resumen, lista_detenidos


def pedidos_por_etapa(usuario: Any, *, ahora: datetime | None = None) -> list[ConteoEtapa]:
    """Devuelve el conteo de pedidos por etapa visible para el usuario (CA-110.1 y CA-110.4)."""
    resumen, _ = calcular_tablero(usuario, ahora=ahora)
    return resumen


def detenidos(usuario: Any, *, ahora: datetime | None = None) -> list[PedidoDetenido]:
    """Devuelve los pedidos que superan el tiempo de referencia en etapas visibles."""
    _, lista_detenidos = calcular_tablero(usuario, ahora=ahora)
    return lista_detenidos


@transaction.atomic
def actualizar_tiempo_referencia(*, usuario: Usuario, etapa: str, horas: int) -> TiempoReferencia:
    """Actualiza el tiempo de referencia en horas de una etapa y lo audita (CA-110.2)."""
    if not getattr(usuario, "is_active", False) or not usuario.has_perm("flujo.configurar_tiempos"):
        raise PermissionDenied(
            "Solo el dueño puede configurar los tiempos de referencia del flujo."
        )
    if etapa not in Etapa.values:
        raise ValidationError("Selecciona una etapa válida del flujo.")
    if horas < 1:
        raise ValidationError("El tiempo de referencia debe ser de al menos 1 hora.")

    tiempo = TiempoReferencia.objects.select_for_update().filter(etapa=etapa).first()
    if tiempo is None:
        tiempo = TiempoReferencia.objects.create(etapa=etapa, horas=horas)
        anterior = 0
    else:
        anterior = tiempo.horas
        if anterior != horas:
            tiempo.horas = horas
            tiempo.save(update_fields=["horas"])
    registrar(
        usuario,
        "configurar_tiempo_referencia",
        tiempo,
        motivo=f"{tiempo.get_etapa_display()}: {anterior} h a {horas} h",
    )
    return tiempo
