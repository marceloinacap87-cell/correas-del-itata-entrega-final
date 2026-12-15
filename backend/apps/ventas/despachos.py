"""Despachos trazables por lote y confirmación separada de la entrega."""

from collections import defaultdict
from dataclasses import dataclass
from uuid import UUID

from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction
from django.db.models import Sum
from django.utils import timezone

from apps.cuentas.models import Usuario
from apps.cuentas.services import registrar
from apps.inventario.productos_terminados import (
    descontar_pt_por_despacho,
    revertir_pt_por_despacho_fallido,
    saldos_pt_por_pedido,
)
from apps.produccion.models import Lote
from apps.produccion.recepciones import recibidas_por_lote, terminadas_por_lote

from .models import (
    Despacho,
    EstadoDespacho,
    EstadoPedido,
    LineaDespacho,
    LineaPedido,
    MedioDespacho,
    OrigenAtencion,
    Pedido,
    ValidacionDespacho,
)

ESTADOS_DESPACHABLES = (EstadoPedido.EN_PRODUCCION, EstadoPedido.PARCIALMENTE_DESPACHADO)
ESTADOS_DESPACHABLES_STOCK_PT = (EstadoPedido.CONFIRMADO, EstadoPedido.PARCIALMENTE_DESPACHADO)


def estados_despachables(pedido: Pedido) -> tuple[str, ...]:
    if pedido.origen_atencion == OrigenAtencion.STOCK_PT:
        return ESTADOS_DESPACHABLES_STOCK_PT
    return ESTADOS_DESPACHABLES


@dataclass(frozen=True)
class SaldoDespacho:
    lote: Lote | None
    terminadas: int
    enviadas: int
    disponibles: int
    recibidas: int = 0
    linea_pedido: LineaPedido | None = None

    @property
    def item_id(self) -> int:
        if self.lote is not None:
            return self.lote.pk
        assert self.linea_pedido is not None
        return self.linea_pedido.pk


def saldos_despacho(pedido: Pedido) -> list[SaldoDespacho]:
    if pedido.origen_atencion == OrigenAtencion.STOCK_PT:
        lineas = list(pedido.lineas.select_related("variante__producto").order_by("pk"))
        reservadas = saldos_pt_por_pedido(pedido)
        enviadas_pt = {
            fila["linea_pedido_id"]: fila["total"]
            for fila in LineaDespacho.objects.filter(
                despacho__pedido=pedido, linea_pedido__isnull=False
            )
            .exclude(despacho__estado=EstadoDespacho.FALLIDO)
            .values("linea_pedido_id")
            .annotate(total=Sum("cantidad"))
        }
        return [
            SaldoDespacho(
                lote=None,
                linea_pedido=linea,
                terminadas=linea.cantidad,
                recibidas=linea.cantidad,
                enviadas=enviadas_pt.get(linea.pk, 0),
                disponibles=reservadas.get(linea.pk, 0),
            )
            for linea in lineas
        ]
    lotes = list(
        Lote.objects.filter(orden__pedido=pedido).select_related("linea_pedido__variante__producto")
    )
    terminadas = terminadas_por_lote(lotes)
    recibidas = recibidas_por_lote(lotes)
    enviadas = {
        fila["lote_id"]: fila["total"]
        for fila in LineaDespacho.objects.filter(despacho__pedido=pedido, lote__isnull=False)
        .exclude(despacho__estado=EstadoDespacho.FALLIDO)
        .values("lote_id")
        .annotate(total=Sum("cantidad"))
    }
    saldos = []
    for lote in lotes:
        terminadas_lote = terminadas.get(lote.pk, 0)
        recibidas_lote = recibidas.get(lote.pk, 0)
        enviadas_lote = enviadas.get(lote.pk, 0)
        saldos.append(
            SaldoDespacho(
                lote=lote,
                terminadas=terminadas_lote,
                enviadas=enviadas_lote,
                disponibles=max(0, recibidas_lote - enviadas_lote),
                recibidas=recibidas_lote,
            )
        )
    return saldos


def _actualizar_pedido(pedido: Pedido) -> None:
    totales = pedido.lineas.aggregate(
        pedidas=Sum("cantidad", default=0), entregadas=Sum("cantidad_entregada", default=0)
    )
    transito = LineaDespacho.objects.filter(
        despacho__pedido=pedido, despacho__estado=EstadoDespacho.EN_TRANSITO
    ).aggregate(total=Sum("cantidad", default=0))["total"]
    if totales["entregadas"] >= totales["pedidas"]:
        estado = EstadoPedido.ENTREGADO
    elif totales["entregadas"] + transito >= totales["pedidas"]:
        estado = EstadoPedido.DESPACHADO
    elif totales["entregadas"] or transito:
        estado = EstadoPedido.PARCIALMENTE_DESPACHADO
    elif pedido.origen_atencion == OrigenAtencion.STOCK_PT:
        estado = EstadoPedido.CONFIRMADO
    else:
        estado = EstadoPedido.EN_PRODUCCION
    if pedido.estado != estado:
        pedido.estado = estado
        pedido.save(update_fields=["estado"])


def _comprobar_reintento(
    despacho: Despacho,
    pedido: Pedido,
    usuario: Usuario,
    cantidades: dict[int, int],
    medio: str,
    bultos: int,
    guia: str,
    seguimiento: str,
) -> Despacho:
    campo_id = "linea_pedido_id" if pedido.origen_atencion == OrigenAtencion.STOCK_PT else "lote_id"
    if (
        despacho.pedido_id,
        despacho.creado_por_id,
        despacho.medio,
        despacho.bultos,
        despacho.guia,
        despacho.seguimiento,
    ) != (pedido.pk, usuario.pk, medio, bultos, guia, seguimiento) or dict(
        despacho.lineas.values_list(campo_id, "cantidad")
    ) != cantidades:
        raise ValidationError("La clave ya corresponde a otro despacho.")
    return despacho


@transaction.atomic
def registrar_despacho(
    *,
    usuario: Usuario,
    numero: int,
    cantidades: dict[int, int],
    medio: str,
    bultos: int,
    guia: str,
    seguimiento: str,
    clave: UUID,
) -> Despacho:
    if not usuario.has_perm("ventas.registrar_despacho"):
        raise PermissionDenied
    pedido = Pedido.objects.for_user(usuario).select_for_update().get(numero=numero)
    guia, seguimiento = guia.strip(), seguimiento.strip()
    existente = Despacho.objects.filter(clave_operacion=clave).first()
    if existente is not None:
        return _comprobar_reintento(
            existente, pedido, usuario, cantidades, medio, bultos, guia, seguimiento
        )
    if pedido.estado not in estados_despachables(pedido):
        raise ValidationError("El pedido no admite nuevos despachos en su estado actual.")
    if (
        medio not in MedioDespacho.values
        or not 1 <= bultos <= 32767
        or max(len(guia), len(seguimiento)) > 60
    ):
        raise ValidationError("Revisa el medio de entrega, los bultos y las referencias.")
    if not cantidades or any(c <= 0 for c in cantidades.values()):
        raise ValidationError("Indica al menos una línea y una cantidad positiva.")
    es_stock_pt = pedido.origen_atencion == OrigenAtencion.STOCK_PT
    if es_stock_pt:
        saldos = {saldo.item_id: saldo for saldo in saldos_despacho(pedido)}
        por_linea: dict[int, int] = defaultdict(int)
        for linea_id, cantidad in cantidades.items():
            saldo = saldos.get(linea_id)
            if saldo is None:
                raise ValidationError("La línea no pertenece a este pedido.")
            if cantidad > saldo.disponibles:
                raise ValidationError(
                    f"La línea tiene solo {saldo.disponibles} correas reservadas disponibles "
                    "en bodega de terminados."
                )
            por_linea[linea_id] += cantidad
        en_transito = {
            fila["linea_pedido_id"]: fila["total"]
            for fila in LineaDespacho.objects.filter(
                despacho__pedido=pedido,
                despacho__estado=EstadoDespacho.EN_TRANSITO,
                linea_pedido__isnull=False,
            )
            .values("linea_pedido_id")
            .annotate(total=Sum("cantidad"))
        }
    else:
        list(Lote.objects.select_for_update().filter(orden__pedido=pedido).order_by("pk"))
        saldos = {saldo.item_id: saldo for saldo in saldos_despacho(pedido)}
        por_linea = defaultdict(int)
        for lote_id, cantidad in cantidades.items():
            saldo = saldos.get(lote_id)
            if saldo is None or saldo.lote is None:
                raise ValidationError("El lote no pertenece a este pedido.")
            if cantidad > saldo.disponibles:
                raise ValidationError(
                    f"El lote {saldo.lote.posicion} tiene solo {saldo.disponibles} "
                    "correas recibidas conformes disponibles."
                )
            por_linea[saldo.lote.linea_pedido_id] += cantidad
        en_transito = {
            fila["lote__linea_pedido_id"]: fila["total"]
            for fila in LineaDespacho.objects.filter(
                despacho__pedido=pedido,
                despacho__estado=EstadoDespacho.EN_TRANSITO,
                lote__isnull=False,
            )
            .values("lote__linea_pedido_id")
            .annotate(total=Sum("cantidad"))
        }
    for linea in pedido.lineas.filter(pk__in=por_linea):
        pendiente = linea.cantidad - linea.cantidad_entregada - en_transito.get(linea.pk, 0)
        if por_linea[linea.pk] > pendiente:
            raise ValidationError("El despacho supera la cantidad pendiente de la línea.")
    despacho, creado = Despacho.objects.get_or_create(
        clave_operacion=clave,
        defaults={
            "pedido": pedido,
            "fecha": timezone.localdate(),
            "medio": medio,
            "bultos": bultos,
            "guia": guia,
            "seguimiento": seguimiento,
            "creado_por": usuario,
            "validacion": ValidacionDespacho.STOCK_PT
            if es_stock_pt
            else ValidacionDespacho.RECEPCION,
        },
    )
    if not creado:
        return _comprobar_reintento(
            despacho, pedido, usuario, cantidades, medio, bultos, guia, seguimiento
        )
    if es_stock_pt:
        LineaDespacho.objects.bulk_create(
            LineaDespacho(despacho=despacho, linea_pedido_id=linea_id, cantidad=cantidad)
            for linea_id, cantidad in cantidades.items()
        )
        descontar_pt_por_despacho(
            pedido=pedido,
            cantidades_por_linea=dict(por_linea),
            usuario=usuario,
            referencia=guia or f"Despacho {despacho.pk}",
            clave_despacho=clave,
        )
    else:
        LineaDespacho.objects.bulk_create(
            LineaDespacho(despacho=despacho, lote_id=lote_id, cantidad=cantidad)
            for lote_id, cantidad in cantidades.items()
        )
    _actualizar_pedido(pedido)
    registrar(
        usuario,
        "registrar_despacho",
        despacho,
        f"{sum(cantidades.values())} correas · {bultos} bultos",
    )
    return despacho


@transaction.atomic
def resolver_despacho(
    *, usuario: Usuario, numero: int, despacho_id: int, estado: str, motivo: str
) -> None:
    if not usuario.has_perm("ventas.registrar_despacho"):
        raise PermissionDenied
    pedido = Pedido.objects.for_user(usuario).select_for_update().get(numero=numero)
    despacho = pedido.despachos.get(pk=despacho_id)
    motivo = motivo.strip()
    if estado not in (EstadoDespacho.ENTREGADO, EstadoDespacho.FALLIDO):
        raise ValidationError("El resultado del despacho no es válido.")
    if despacho.estado == estado:
        return
    if despacho.estado != EstadoDespacho.EN_TRANSITO:
        raise ValidationError("El despacho ya fue resuelto.")
    if estado == EstadoDespacho.FALLIDO and not 1 <= len(motivo) <= 200:
        raise ValidationError("Indica el motivo de la entrega fallida.")
    cantidades: dict[int, int] = defaultdict(int)
    for linea_desp in despacho.lineas.select_related("lote__linea_pedido", "linea_pedido"):
        cantidades[linea_desp.linea_origen.pk] += linea_desp.cantidad
    if estado == EstadoDespacho.ENTREGADO:
        for linea in pedido.lineas.filter(pk__in=cantidades):
            linea.cantidad_entregada += cantidades[linea.pk]
            if linea.cantidad_entregada > linea.cantidad:
                raise ValidationError("La entrega supera lo solicitado en una línea del pedido.")
            linea.save(update_fields=["cantidad_entregada"])
    elif pedido.origen_atencion == OrigenAtencion.STOCK_PT:
        revertir_pt_por_despacho_fallido(
            pedido=pedido,
            cantidades_por_linea=dict(cantidades),
            usuario=usuario,
            referencia=despacho.guia or f"Despacho {despacho.pk}",
            clave_despacho=despacho.clave_operacion,
            motivo=motivo,
        )
    despacho.estado = estado
    despacho.resuelto_en = timezone.now()
    despacho.motivo_falla = motivo if estado == EstadoDespacho.FALLIDO else ""
    despacho.save(update_fields=["estado", "resuelto_en", "motivo_falla"])
    _actualizar_pedido(pedido)
    registrar(
        usuario, "resolver_despacho", despacho, despacho.motivo_falla or "Entrega confirmada."
    )
