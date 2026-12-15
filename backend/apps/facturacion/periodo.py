"""Facturación de varios despachos de un cliente por mes o rango de fechas (HU-92 y HU-114)."""

from collections import defaultdict
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date, timedelta
from decimal import Decimal
from uuid import UUID, uuid4

from django.conf import settings
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import IntegrityError, transaction
from django.db.models import Prefetch, QuerySet
from django.utils import timezone

from apps.comun.fechas import limites_dias
from apps.cuentas.models import Usuario
from apps.cuentas.services import registrar
from apps.ventas.models import Cliente, Despacho, EstadoDespacho, LineaDespacho, TipoCliente
from motores.proyeccion import desplazar_mes

from .documentos import Montos, _preparar_payload, _programar, lineas_entrega, montos_entrega
from .facturable import despachos_facturables as filtrar_facturables
from .models import DocumentoDespacho, DocumentoTributario, EstadoDocumento, TipoDocumento

PERMISO = "facturacion.emitir_periodo"
MAX_REFERENCIAS = 40
MAX_LINEAS = 60


@dataclass(frozen=True)
class Previsualizacion:
    montos: Montos
    lineas: list[tuple[str, int, Decimal]]
    guias: list[DocumentoTributario]
    sin_guia: list[int]


@dataclass(frozen=True)
class GrupoMensualPrevia:
    """Agrupación por mes calendario dentro de una consulta por rango (HU-114, D-68)."""

    periodo: date
    despachos: list[Despacho]
    despacho_ids: list[int]
    previa: Previsualizacion
    fecha_plazo: date
    fuera_plazo: bool
    clave: UUID


def _despachos_del_mes(cliente: Cliente, periodo: date) -> QuerySet[Despacho]:
    if cliente.tipo != TipoCliente.EMPRESA or periodo.day != 1:
        raise ValidationError("Elige un cliente empresa y un mes válido.")
    if periodo > timezone.localdate():
        raise ValidationError("El período no puede ser futuro.")
    return Despacho.objects.filter(
        pedido__cliente=cliente,
        estado=EstadoDespacho.ENTREGADO,
        resuelto_en__date__gte=periodo,
        resuelto_en__date__lt=desplazar_mes(periodo, 1),
    )


def despachos_facturables_mes(cliente: Cliente, periodo: date) -> QuerySet[Despacho]:
    return filtrar_facturables(_despachos_del_mes(cliente, periodo))


# Alias de compatibilidad: el nombre corto choca con `facturable.despachos_facturables()`.
despachos_facturables = despachos_facturables_mes


def _despachos_del_rango(cliente: Cliente, desde: date, hasta: date) -> QuerySet[Despacho]:
    """Despachos entregados del cliente cuyo `resuelto_en` cae en [desde, hasta] local (HU-114)."""
    if cliente.tipo != TipoCliente.EMPRESA:
        raise ValidationError("Elige un cliente empresa válido.")
    if desde > hasta:
        raise ValidationError("La fecha Desde no puede ser posterior a Hasta.")
    if hasta > timezone.localdate():
        raise ValidationError("La fecha Hasta no puede ser futura.")
    inicio, fin_exclusivo = limites_dias(desde, hasta)
    return Despacho.objects.filter(
        pedido__cliente=cliente,
        estado=EstadoDespacho.ENTREGADO,
        resuelto_en__gte=inicio,
        resuelto_en__lt=fin_exclusivo,
    )


def despachos_facturables_rango(cliente: Cliente, desde: date, hasta: date) -> QuerySet[Despacho]:
    """Despachos facturables (HU-107) por cliente y rango inclusivo de entrega confirmada."""
    return filtrar_facturables(_despachos_del_rango(cliente, desde, hasta))


def plazo_emision(periodo: date) -> date:
    return desplazar_mes(periodo, 1).replace(day=10)


def previsualizar(cliente: Cliente, despachos: Iterable[Despacho]) -> Previsualizacion:
    lineas_agrupadas: dict[tuple[str, Decimal], int] = {}
    ids = []
    for despacho in despachos:
        ids.append(despacho.pk)
        for nombre, cantidad, precio in lineas_entrega(despacho):
            llave = nombre, precio
            lineas_agrupadas[llave] = lineas_agrupadas.get(llave, 0) + cantidad
    lineas = [(nombre, cantidad, precio) for (nombre, precio), cantidad in lineas_agrupadas.items()]
    guias = list(
        DocumentoTributario.objects.filter(
            despacho_id__in=ids,
            tipo=TipoDocumento.GUIA,
            estado=EstadoDocumento.EMITIDO,
            folio__gt=0,
            ambiente=settings.OPENFACTURA_MODO,
        ).order_by("despacho_id")
    )
    cubiertos = {guia.despacho_id for guia in guias}
    return Previsualizacion(
        montos_entrega(cliente, lineas), lineas, guias, [pk for pk in ids if pk not in cubiertos]
    )


def _con_lineas(despachos: QuerySet[Despacho]) -> QuerySet[Despacho]:
    return despachos.prefetch_related(
        Prefetch(
            "lineas",
            queryset=LineaDespacho.objects.select_related(
                "lote__linea_pedido__variante__producto"
            ).order_by("pk"),
            to_attr="lineas_para_dte",
        )
    )


def previsualizar_seleccion(
    cliente: Cliente, periodo: date, seleccion: Iterable[int]
) -> Previsualizacion:
    ids = sorted(set(seleccion))
    despachos = list(_con_lineas(despachos_facturables_mes(cliente, periodo).filter(pk__in=ids)))
    if not ids or len(despachos) != len(ids):
        raise ValidationError("Selecciona despachos sin facturar de este cliente y período.")
    return previsualizar(cliente, despachos)


def previsualizar_seleccion_rango(
    cliente: Cliente, desde: date, hasta: date, seleccion: Iterable[int]
) -> list[GrupoMensualPrevia]:
    """Agrupa despachos seleccionados en [desde, hasta] por mes calendario (HU-114, D-68)."""
    ids = sorted(set(seleccion))
    if not ids:
        raise ValidationError("Selecciona al menos un despacho sin facturar de este cliente.")
    despachos = list(
        _con_lineas(despachos_facturables_rango(cliente, desde, hasta).filter(pk__in=ids))
        .select_related("pedido")
        .order_by("resuelto_en", "pk")
    )
    if len(despachos) != len(ids):
        raise ValidationError("Selecciona despachos sin facturar de este cliente y rango.")
    por_mes: dict[date, list[Despacho]] = defaultdict(list)
    for despacho in despachos:
        if despacho.resuelto_en is None:
            raise ValidationError(
                "Todos los despachos seleccionados deben tener entrega confirmada."
            )
        mes = timezone.localdate(despacho.resuelto_en).replace(day=1)
        por_mes[mes].append(despacho)
    hoy = timezone.localdate()
    grupos: list[GrupoMensualPrevia] = []
    for mes in sorted(por_mes):
        grupo = por_mes[mes]
        if len(grupo) > MAX_REFERENCIAS:
            raise ValidationError(
                f"El mes {mes:%m-%Y} supera el máximo de {MAX_REFERENCIAS} despachos por factura."
            )
        plazo = plazo_emision(mes)
        grupos.append(
            GrupoMensualPrevia(
                periodo=mes,
                despachos=grupo,
                despacho_ids=[d.pk for d in grupo],
                previa=previsualizar(cliente, grupo),
                fecha_plazo=plazo,
                fuera_plazo=hoy > plazo,
                clave=uuid4(),
            )
        )
    return grupos


def _reintento(
    clave: UUID, cliente: Cliente, periodo: date, ids: list[int]
) -> DocumentoTributario | None:
    documento = DocumentoTributario.objects.filter(clave=clave).first()
    if documento is not None and (
        documento.cliente_id != cliente.pk
        or documento.periodo != periodo
        or list(
            documento.despachos_facturados.order_by("despacho_id").values_list(
                "despacho_id", flat=True
            )
        )
        != ids
    ):
        raise ValidationError("La clave ya se usó para otra factura.")
    return documento


@transaction.atomic
def emitir_factura_periodo(
    actor: Usuario, cliente: Cliente, periodo: date, despacho_ids: Iterable[int], clave: UUID
) -> DocumentoTributario:
    if not actor.has_perm(PERMISO):
        raise PermissionDenied
    ids = sorted(set(despacho_ids))
    if not 1 <= len(ids) <= MAX_REFERENCIAS:
        raise ValidationError(f"Selecciona entre 1 y {MAX_REFERENCIAS} despachos.")
    existente = _reintento(clave, cliente, periodo, ids)
    if existente is not None:
        return existente
    despachos = list(
        _con_lineas(
            _despachos_del_mes(cliente, periodo)
            .select_for_update(of=("self",))
            .filter(pk__in=ids, validacion__isnull=False)
            .order_by("pk")
        )
    )
    existente = _reintento(clave, cliente, periodo, ids)
    if existente is not None:
        return existente
    if (
        len(despachos) != len(ids)
        or DocumentoDespacho.objects.filter(despacho_id__in=ids, es_base=True).exists()
    ):
        raise ValidationError("Uno o más despachos no pertenecen al período o ya están facturados.")
    previa = previsualizar(cliente, despachos)
    if previa.sin_guia:
        raise ValidationError(
            "Todos los despachos seleccionados deben tener una guía emitida en este ambiente."
        )
    if len(previa.lineas) > MAX_LINEAS:
        raise ValidationError(f"Reduce la selección a una factura con hasta {MAX_LINEAS} líneas.")
    ahora = timezone.now()
    documento = DocumentoTributario(
        cliente=cliente,
        periodo=periodo,
        tipo=TipoDocumento.FACTURA,
        clave=clave,
        ambiente=settings.OPENFACTURA_MODO,
        fecha_emision=min(timezone.localdate(ahora), desplazar_mes(periodo, 1) - timedelta(days=1)),
        siguiente_envio=ahora,
    )
    _preparar_payload(documento, previa.lineas)
    documento.detalle["dte"]["Referencia"] = [
        {
            "NroLinRef": indice,
            "TpoDocRef": str(TipoDocumento.GUIA.value),
            "FolioRef": str(guia.folio),
            "FchRef": guia.fecha_emision.isoformat(),
        }
        for indice, guia in enumerate(previa.guias, start=1)
    ]
    try:
        with transaction.atomic():
            documento.save()
            DocumentoDespacho.objects.bulk_create(
                [
                    DocumentoDespacho(documento=documento, despacho=despacho, es_base=True)
                    for despacho in despachos
                ]
            )
    except IntegrityError:
        existente = _reintento(clave, cliente, periodo, ids)
        if existente is not None:
            return existente
        raise
    registrar(
        actor, "solicitar_factura_periodo", documento, f"{periodo:%Y-%m} · {len(ids)} despachos"
    )
    _programar(documento.pk)
    return documento
