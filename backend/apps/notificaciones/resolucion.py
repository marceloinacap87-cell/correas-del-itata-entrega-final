"""Comprobación por tipo de que el problema de un aviso ya se resolvió en su módulo.

Los modelos de otras apps se importan dentro de cada resolutor: cuentas.services.registrar
llega a notificaciones.eventos y de ahí a services, por lo que importarlos aquí cerraría el ciclo.
"""

from collections.abc import Callable

from django.db import models

from .models import Aviso

# Mermas/diferencias/conflictos admiten una revisión humana fundamentada, sin alterar el hecho.
REVISION_HUMANA = ("merma", "recepcion_diferencia", "conflicto", "abono_propuesta_rechazada")


def _material_sin_faltante(aviso: Aviso) -> bool:
    from apps.compras.models import AlertaAbastecimiento
    from apps.inventario.reservas import faltantes_vigentes

    if aviso.material_id is None:
        return False
    return not (
        AlertaAbastecimiento.objects.filter(material_id=aviso.material_id, cerrada_en=None).exists()
        or faltantes_vigentes(aviso.material_id)
    )


def _pedido_revisado(aviso: Aviso) -> bool:
    from apps.ventas.models import EstadoPedido, Pedido

    if aviso.pedido_id is None:
        return False
    return not Pedido.objects.filter(
        pk=aviso.pedido_id, estado__in=[EstadoPedido.PENDIENTE_REVISION, EstadoPedido.EVALUADO]
    ).exists()


def _pedido_con_material(aviso: Aviso) -> bool:
    from apps.inventario.reservas import reservas_con_faltante
    from apps.tienda.models import EncargoTienda
    from apps.ventas.models import Pedido

    if not aviso.pedido_id:
        return False
    pedido = Pedido.objects.get(pk=aviso.pedido_id)
    return not (
        reservas_con_faltante(pedido)
        or EncargoTienda.objects.filter(pago__pedido=pedido, sin_material=True).exists()
    )


def _pago_conciliado(aviso: Aviso) -> bool:
    from apps.tienda.models import EncargoTienda

    if aviso.pedido_id is None:
        return False
    return not EncargoTienda.objects.filter(
        pago__pedido_id=aviso.pedido_id, requiere_revision=True, conciliado_en=None
    ).exists()


def _ajuste_aplicado(aviso: Aviso) -> bool:
    from apps.inventario.models import MovimientoInventario

    if aviso.origen_id is None:
        return False
    return not MovimientoInventario.objects.filter(pk=aviso.origen_id, aplicado_en=None).exists()


def _mayorista_revisado(aviso: Aviso) -> bool:
    from apps.cuentas.models import SolicitudMayorista

    if aviso.origen_id is None:
        return False
    return not SolicitudMayorista.objects.filter(pk=aviso.origen_id, estado="pendiente").exists()


def _materiales_revisados(aviso: Aviso) -> bool:
    from apps.inventario.revisiones import revision_vigente, sigue_vigente
    from apps.ventas.models import EstadoPedido, Pedido

    if aviso.pedido_id is None:
        return False
    pedido_rev = Pedido.objects.filter(pk=aviso.pedido_id).first()
    if pedido_rev is None or pedido_rev.estado != EstadoPedido.EVALUADO:
        return True
    return sigue_vigente(revision_vigente(pedido_rev))


def _orden_generada(aviso: Aviso) -> bool:
    from apps.produccion.models import OrdenTrabajo
    from apps.ventas.models import EstadoPedido, Pedido

    if aviso.pedido_id is None:
        return False
    return (
        OrdenTrabajo.objects.filter(pedido_id=aviso.pedido_id).exists()
        or not Pedido.objects.filter(pk=aviso.pedido_id, estado=EstadoPedido.CONFIRMADO).exists()
    )


def _lote_recibido_completo(aviso: Aviso) -> bool:
    from apps.produccion.models import Lote, RecepcionLote
    from apps.produccion.recepciones import terminadas_lote

    if aviso.lote_id is None:
        return False
    lote = Lote.objects.filter(pk=aviso.lote_id).first()
    if lote is None:
        return True
    resumen = RecepcionLote.objects.filter(lote=lote).aggregate(
        conf=models.Sum("conformes", default=0), dif=models.Sum("diferencia", default=0)
    )
    return (int(resumen["conf"] or 0) + int(resumen["dif"] or 0)) >= terminadas_lote(lote)


def _pedido_fuera_de_produccion(aviso: Aviso) -> bool:
    from apps.ventas.models import EstadoPedido, Pedido

    if aviso.pedido_id is None:
        return False
    return not Pedido.objects.filter(
        pk=aviso.pedido_id,
        estado__in=(EstadoPedido.EN_PRODUCCION, EstadoPedido.PARCIALMENTE_DESPACHADO),
    ).exists()


def _despacho_facturado(aviso: Aviso) -> bool:
    from apps.facturacion.facturable import es_facturable
    from apps.ventas.models import Despacho

    if aviso.origen_id is None:
        return False
    despacho = Despacho.objects.filter(pk=aviso.origen_id).first()
    return despacho is None or not es_facturable(despacho)


RESOLUTORES: dict[str, Callable[[Aviso], bool]] = {
    "material_faltante": _material_sin_faltante,
    "lote_bloqueado": _material_sin_faltante,
    "pedido_revision": _pedido_revisado,
    "pedido_sin_material": _pedido_con_material,
    "pago_revision": _pago_conciliado,
    "ajuste_revision": _ajuste_aplicado,
    "mayorista_revision": _mayorista_revisado,
    "materiales_por_revisar": _materiales_revisados,
    "faltante_informado": _materiales_revisados,
    "orden_por_generar": _orden_generada,
    "lote_por_recibir": _lote_recibido_completo,
    "lote_recibido": _pedido_fuera_de_produccion,
    "despacho_por_facturar": _despacho_facturado,
}


def _puede_resolver(aviso: Aviso) -> bool:
    resolutor = RESOLUTORES.get(aviso.tipo)
    if resolutor is None:
        return aviso.tipo in REVISION_HUMANA
    return resolutor(aviso)
