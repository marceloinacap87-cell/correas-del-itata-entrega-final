"""Actualización diaria de alertas de abastecimiento (HU-14)."""

import logging
from collections import defaultdict
from decimal import Decimal

from celery import shared_task
from django.db import transaction
from django.utils import timezone

from apps.catalogo.models import Material
from apps.inventario.reservas import faltantes_vigentes
from motores.proyeccion import proyectar_demanda
from motores.reorden import Reorden

from .abastecimiento import simular_reordenes
from .alertas import alertar_faltante_reserva
from .models import AlertaAbastecimiento, DemandaHistorica, MezclaColores
from .proyecciones import MEZCLA_CASO, materiales_por_correa

logger = logging.getLogger(__name__)


@shared_task
def actualizar_alertas() -> int:
    """Simula sin bloqueos y luego aplica las alertas en una transacción corta.

    Los materiales se bloquean por pk, el mismo orden que usan reservas, consumo y mermas,
    para no provocar bloqueos mutuos. Un material con faltante sin conciliar (M5) mantiene
    su alerta abierta y su punto de reorden nunca queda bajo lo reservado más el faltante.
    """
    resultados, coeficientes = _simular()
    with transaction.atomic():
        return _aplicar(resultados, coeficientes)


def _simular() -> tuple[dict[int, Reorden], set[str] | None]:
    """Resultado de la primera simulación por material, o (vacío, None) si no hay proyección."""
    mezcla = MezclaColores.objects.filter(pk=1).first()
    if mezcla is None:
        return {}, None
    historial = dict(DemandaHistorica.objects.values_list("periodo", "correas"))
    coeficientes: dict[str, Decimal] = defaultdict(Decimal)
    try:
        mensual = proyectar_demanda(historial).mensual
        for color in ("negro", "cafe", "miel"):
            porcentaje = getattr(mezcla, color)
            if porcentaje:
                for codigo, cantidad in materiales_por_correa(MEZCLA_CASO, color).items():
                    coeficientes[codigo] += cantidad * porcentaje / 100
    except ValueError as error:
        logger.info("No se actualizaron las alertas de abastecimiento: %s", error)
        return {}, None
    resultados: dict[int, Reorden] = {}
    for simulacion in simular_reordenes(
        timezone.localdate(), mensual, coeficientes, incluir_sin_riesgo=True
    ):
        resultados.setdefault(simulacion.material.pk, simulacion.resultado)
    return resultados, set(coeficientes)


def _aplicar(resultados: dict[int, Reorden], coeficientes: set[str] | None) -> int:
    con_faltante = set(faltantes_vigentes())
    abiertas_ids = set(
        AlertaAbastecimiento.objects.filter(cerrada_en__isnull=True).values_list(
            "material_id", flat=True
        )
    )
    ids = con_faltante | set(resultados) | abiertas_ids
    materiales = list(Material.objects.select_for_update().filter(pk__in=ids).order_by("pk"))
    # Con los bloqueos tomados, el faltante vigente es el definitivo.
    con_faltante = set(faltantes_vigentes())
    ahora = timezone.now()
    abiertas = 0
    for material in materiales:
        vigentes = AlertaAbastecimiento.objects.filter(material=material, cerrada_en__isnull=True)
        resultado = resultados.get(material.pk)
        if resultado is not None and resultado.requiere_alerta:
            vigentes.update_or_create(
                material=material,
                cerrada_en=None,
                defaults={
                    "punto_reorden": resultado.punto_reorden,
                    "fecha_quiebre": resultado.fecha_quiebre,
                },
            )
            abiertas += 1
        if material.pk in con_faltante:
            # Después de la proyección: toma el máximo de ambos puntos y quiebre hoy.
            alertar_faltante_reserva(material)
            continue
        if coeficientes is None:
            continue  # Sin proyección no se sabe si la alerta sigue haciendo falta.
        if resultado is not None:
            if not resultado.requiere_alerta:
                vigentes.update(cerrada_en=ahora)
        elif material.codigo not in coeficientes:
            vigentes.update(cerrada_en=ahora)
    from apps.notificaciones.eventos import alerta_material

    for alerta in AlertaAbastecimiento.objects.filter(material_id__in=ids).select_related(
        "material"
    ):
        # Las claves son estables por episodio/estado; una tarea repetida no inunda la bandeja.
        alerta_material(alerta)
    return abiertas
