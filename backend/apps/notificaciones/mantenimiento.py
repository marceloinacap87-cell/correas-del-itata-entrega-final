"""Tareas periódicas: reconciliar avisos resueltos en su módulo y escalar pendientes."""

from datetime import timedelta

from django.utils import timezone

from .atencion import _origen
from .catalogo import TIPOS
from .models import Aviso, ConfiguracionNotificaciones, EstadoAtencion, Prioridad
from .resolucion import _puede_resolver


def reconciliar_resueltas() -> int:
    """Solo estados comprobables; las revisiones humanas no se cierran solas."""
    tipos = (
        "material_faltante",
        "lote_bloqueado",
        "pedido_revision",
        "pago_revision",
        "ajuste_revision",
        "mayorista_revision",
        "pedido_sin_material",
        "materiales_por_revisar",
        "faltante_informado",
        "orden_por_generar",
        "lote_por_recibir",
        "lote_recibido",
        "despacho_por_facturar",
    )
    from .services import emitir  # local: services re-exporta este módulo

    total = 0
    for aviso in (
        Aviso.objects.filter(tipo__in=tipos, requiere_atencion=True)
        .exclude(estado=EstadoAtencion.RESUELTO)
        .order_by("pk")[:100]
    ):
        if not _puede_resolver(aviso):
            continue
        emitir(
            clave=f"resolucion:{aviso.pk}:{aviso.episodio}",
            tipo=aviso.tipo,
            grupo=aviso.grupo,
            pedido=aviso.pedido,
            lote=aviso.lote,
            material=aviso.material,
            compra=aviso.compra,
            cuenta=aviso.cuenta,
            origen=_origen(aviso),
            resuelto=True,
            despertar=False,
        )
        total += 1
    return total


def escalar_pendientes() -> int:
    """Una vez por episodio. Solo si el dueño configuró un plazo explícito."""
    configuracion = ConfiguracionNotificaciones.objects.first()
    if not configuracion or not configuracion.escalamiento_horas:
        return 0
    from .services import emitir  # local: services re-exporta este módulo

    limite = timezone.now() - timedelta(hours=configuracion.escalamiento_horas)
    total = 0
    for aviso in Aviso.objects.filter(
        requiere_atencion=True, episodio_iniciado_en__lte=limite
    ).exclude(estado=EstadoAtencion.RESUELTO):
        if aviso.tipo not in TIPOS or not aviso.solo_interno:
            continue
        emitir(
            clave=f"escalar:{aviso.pk}:{aviso.episodio}",
            tipo=aviso.tipo,
            grupo=aviso.grupo,
            pedido=aviso.pedido,
            lote=aviso.lote,
            material=aviso.material,
            compra=aviso.compra,
            cuenta=aviso.cuenta,
            prioridad=Prioridad.CRITICA,
            origen=_origen(aviso),
            despertar=False,
        )
        total += 1
    return total
