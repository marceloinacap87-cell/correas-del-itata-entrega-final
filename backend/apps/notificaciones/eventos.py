"""Adaptación explícita de acciones existentes a eventos HU-81."""

from typing import Any

from django.utils import timezone

from .models import ConfiguracionNotificaciones, Prioridad
from .services import emitir


def desde_bitacora(fila: Any, objeto: Any) -> None:
    accion = fila.accion
    origen = objeto if hasattr(objeto, "_meta") else None
    if origen is None:
        return
    clave = f"bitacora:{fila.pk}"

    def publicar(tipo: str, **kwargs: Any) -> None:
        emitir(clave=clave + ":" + tipo, tipo=tipo, origen=origen, **kwargs)

    if accion in ("registrar_pedido", "solicitar_pedido", "crear_encargo_tienda"):
        publicar("pedido_recibido", pedido=objeto)
        if objeto.estado == "pendiente_revision":
            publicar("pedido_revision", pedido=objeto)
    elif accion == "evaluar_pedido":
        if getattr(objeto, "canal", "") != "tienda":
            publicar("materiales_por_revisar", pedido=objeto)
    elif accion == "dar_visto_bueno_materiales":
        publicar("pedido_revision", pedido=getattr(objeto, "pedido", objeto))
    elif accion == "informar_faltante_materiales":
        publicar("faltante_informado", pedido=getattr(objeto, "pedido", objeto))
    elif accion in ("aprobar_pedido", "confirmar_propuesta", "cambiar_fecha_pedido"):
        publicar("pedido_confirmado", pedido=objeto)
        if accion == "confirmar_propuesta":
            publicar("orden_por_generar", pedido=objeto)
    elif accion == "rechazar_propuesta":
        from apps.facturacion.models import EstadoPago

        publicar("pedido_cancelado", pedido=objeto)
        if objeto.pagos.filter(estado=EstadoPago.AUTORIZADO).exists():
            publicar("abono_propuesta_rechazada", pedido=objeto)
    elif accion in ("cancelar_pedido", "cerrar_propuesta"):
        publicar("pedido_cancelado", pedido=objeto)
    elif accion in ("autorizar_pago_webpay", "registrar_pago_manual"):
        publicar("pago_validado", pedido=objeto.pedido)
    elif accion == "rechazar_pago_webpay":
        publicar("pago_rechazado", pedido=objeto.pedido)
    elif accion == "autorizar_pago_sin_material":
        publicar("pedido_sin_material", pedido=objeto.pedido)
    elif accion in (
        "pago_autorizado_tras_cierre",
        "revisar_pago_webpay",
        "revisar_conciliacion_webpay",
    ):
        publicar("pago_revision", pedido=objeto.pedido)
    elif accion == "aprobar_orden_compra":
        publicar("compra_aprobada", compra=objeto)
    elif accion == "emitir_orden_compra":
        publicar("compra_emitida", compra=objeto)
    elif accion == "recibir_orden_compra":
        publicar("material_recibido", compra=objeto.linea.orden)
        if objeto.rechazada:
            publicar("recepcion_diferencia", compra=objeto.linea.orden)
    elif accion in ("registrar_movimiento", "aprobar_ajuste"):
        if objeto.aplicado_en:
            publicar("material_ingresado", material=objeto.material)
    elif accion == "proponer_ajuste":
        publicar("ajuste_revision", material=objeto.material, grupo=f"ajuste:{objeto.pk}")
    elif accion == "generar_orden_trabajo":
        for lote in objeto.lotes.all():
            emitir(
                clave=f"{clave}:lote:{lote.pk}",
                tipo="lote_asignado",
                lote=lote,
                origen=origen,
            )
    elif accion == "registrar_avance":
        publicar(
            "avance",
            lote=objeto.lote,
            grupo=f"avance:{objeto.lote_id}:{timezone.localdate().isoformat()}",
        )
        if objeto.lote.estado == "terminado":
            publicar("lote_por_recibir", lote=objeto.lote, pedido=objeto.lote.orden.pedido)
    elif accion == "recibir_lote":
        lote = getattr(objeto, "lote", objeto)
        publicar("lote_recibido", lote=lote, pedido=lote.orden.pedido)
    elif accion == "registrar_defecto":
        configuracion = ConfiguracionNotificaciones.objects.first()
        critica = (
            configuracion
            and configuracion.merma_critica_unidades
            and (objeto.cantidad >= configuracion.merma_critica_unidades)
        )
        publicar(
            "merma",
            lote=objeto.lote,
            grupo=f"merma:{objeto.pk}",
            prioridad=Prioridad.CRITICA if critica else Prioridad.ADVERTENCIA,
        )
    elif accion in ("registrar_despacho", "resolver_despacho"):
        publicar("despacho", pedido=objeto.pedido)
        if accion == "resolver_despacho" and getattr(objeto, "estado", "") == "entregado":
            publicar("despacho_por_facturar", pedido=objeto.pedido)
    elif accion == "admitir_solicitud_mayorista":
        publicar("mayorista_revision", cuenta=objeto.usuario)
    elif accion == "solicitar_factura_periodo":
        publicar("factura_periodo", cuenta=fila.usuario, grupo=f"factura-periodo:{objeto.pk}")
    elif accion in ("aprobar_solicitud_mayorista", "rechazar_solicitud_mayorista"):
        publicar("mayorista_resultado", cuenta=objeto.usuario)


def alerta_material(alerta: Any) -> None:
    cerrada = alerta.cerrada_en is not None
    prioridad = (
        Prioridad.CONFIRMACION
        if cerrada
        else (
            Prioridad.CRITICA
            if alerta.fecha_quiebre and alerta.fecha_quiebre <= timezone.localdate()
            else Prioridad.ADVERTENCIA
        )
    )
    emitir(
        clave=f"alerta:{alerta.pk}:{alerta.fecha_quiebre}:{prioridad}",
        grupo=f"material:{alerta.material_id}",
        tipo="material_resuelto" if cerrada else "material_faltante",
        material=alerta.material,
        origen=alerta,
        prioridad=prioridad,
    )
    if not cerrada:
        from apps.inventario.reservas import reservas_con_faltante
        from apps.produccion.models import Lote

        pedidos = [
            r.pedido_id for r in reservas_con_faltante() if r.material_id == alerta.material_id
        ]
        for lote in Lote.objects.filter(orden__pedido_id__in=pedidos).exclude(estado="terminado"):
            emitir(
                clave=f"alerta:{alerta.pk}:lote:{lote.pk}:{prioridad}",
                grupo=f"lote_material:{alerta.material_id}:{lote.pk}",
                tipo="lote_bloqueado",
                lote=lote,
                material=alerta.material,
                origen=alerta,
            )
