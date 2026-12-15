"""Alertas de abastecimiento abiertas por un faltante de reserva (M5)."""

from decimal import Decimal

from django.db import transaction
from django.utils import timezone

from apps.catalogo.models import Material
from apps.inventario.reservas import faltantes_vigentes

from .models import AlertaAbastecimiento


@transaction.atomic
def alertar_faltante_reserva(material: Material) -> AlertaAbastecimiento | None:
    """Abre o actualiza la alerta del material mientras tenga faltantes sin conciliar.

    El llamador mantiene la transacción y el bloqueo del material. El punto de reorden es lo
    que hoy exigen las reservas vigentes más el faltante sin conciliar (nunca baja el de una
    alerta abierta), y el quiebre es hoy: ese material ya falta para un pedido en curso o ya
    se cortó sin existencia registrada.
    """
    faltante = faltantes_vigentes(material.pk).get(material.pk, Decimal(0))
    if faltante <= 0:
        return None
    hoy = timezone.localdate()
    punto = material.stock_reservado + faltante
    alerta = (
        AlertaAbastecimiento.objects.select_for_update()
        .filter(material=material, cerrada_en__isnull=True)
        .first()
    )
    if alerta is None:
        alerta = AlertaAbastecimiento.objects.create(
            material=material, punto_reorden=punto, fecha_quiebre=hoy
        )
    else:
        alerta.punto_reorden = max(alerta.punto_reorden, punto)
        alerta.fecha_quiebre = hoy
        alerta.save(update_fields=["punto_reorden", "fecha_quiebre"])
    from apps.notificaciones.eventos import alerta_material

    alerta_material(alerta)
    return alerta
