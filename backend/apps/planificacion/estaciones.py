"""Guardado de estaciones con la regla de desactivación (M4)."""

from collections import defaultdict

from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction
from django.db.models import Sum

from apps.cuentas.models import Usuario
from apps.cuentas.services import registrar
from apps.produccion.avances import ESTADOS_CON_AVANCE, calcular_saldos
from apps.produccion.models import (
    Defecto,
    EstadoProduccion,
    Lote,
    OrdenTrabajo,
    RegistroAvance,
    ResolucionDefecto,
)

from .models import Estacion

PERMISO = "planificacion.configurar_taller"
MAX_ORDENES_EN_MENSAJE = 10


def ordenes_que_bloquean(estacion: Estacion) -> tuple[list[int], list[int]]:
    """Órdenes de trabajo que impiden desactivar la estación.

    Devuelve dos listas de números de OT: las que la tienen como estación de corte y siguen
    planificadas o en curso, y las que tienen lotes con correas por iniciar o en curso en ella.
    """
    corte = list(
        OrdenTrabajo.objects.filter(estacion_corte=estacion, pedido__estado__in=ESTADOS_CON_AVANCE)
        .exclude(estado=EstadoProduccion.TERMINADO)
        .order_by("numero")
        .values_list("numero", flat=True)
    )
    estaciones = list(Estacion.objects.filter(activa=True))
    lotes = list(
        Lote.objects.filter(orden__pedido__estado__in=ESTADOS_CON_AVANCE)
        .exclude(estado=EstadoProduccion.TERMINADO)
        .select_related("orden")
    )
    ids = [lote.pk for lote in lotes]
    avances: dict[int, dict[tuple[int, str], int]] = defaultdict(dict)
    for fila in (
        RegistroAvance.objects.filter(lote_id__in=ids)
        .values("lote_id", "estacion_id", "tipo")
        .annotate(total=Sum("cantidad"))
    ):
        avances[fila["lote_id"]][fila["estacion_id"], fila["tipo"]] = fila["total"]
    descartes: dict[int, dict[int, int]] = defaultdict(dict)
    for descarte in (
        Defecto.objects.filter(lote_id__in=ids, resolucion=ResolucionDefecto.DESCARTAR)
        .values("lote_id", "estacion_id")
        .annotate(total=Sum("cantidad"))
    ):
        descartes[descarte["lote_id"]][descarte["estacion_id"]] = descarte["total"]
    con_avance: set[int] = set()
    for lote in lotes:
        saldos = calcular_saldos(lote.cantidad, estaciones, avances[lote.pk], descartes[lote.pk])
        saldo = next((s for s in saldos if s.estacion.pk == estacion.pk), None)
        if saldo is not None and (saldo.en_curso or saldo.pendientes_de_inicio):
            con_avance.add(lote.orden.numero)
    return corte, sorted(con_avance)


def _enumerar(numeros: list[int]) -> str:
    visibles = [f"N° {numero}" for numero in numeros[:MAX_ORDENES_EN_MENSAJE]]
    resto = len(numeros) - len(visibles)
    if resto:
        return f"{', '.join(visibles)} y {resto} más"
    if len(visibles) == 1:
        return visibles[0]
    return f"{', '.join(visibles[:-1])} y {visibles[-1]}"


def validar_desactivacion(estacion: Estacion) -> None:
    corte, con_avance = ordenes_que_bloquean(estacion)
    if not corte and not con_avance:
        return
    motivos = []
    if corte:
        motivos.append(f"es la estación de corte de las órdenes de trabajo {_enumerar(corte)}")
    if con_avance:
        motivos.append(
            "tiene correas por iniciar o en curso de las órdenes de trabajo "
            f"{_enumerar(con_avance)}"
        )
    raise ValidationError(
        f"No puedes desactivar {estacion.nombre}: {' y '.join(motivos)}. "
        "Termina o reasigna esas órdenes antes de desactivarla."
    )


@transaction.atomic
def guardar_estacion(*, usuario: Usuario, estacion: Estacion) -> Estacion:
    """Guarda la estación ya validada por el formulario y registra el cambio en la bitácora."""
    if not usuario.has_perm(PERMISO):
        raise PermissionDenied
    if estacion.pk is not None:
        # El bloqueo serializa la desactivación con la generación de órdenes (que bloquea la
        # estación de corte que asigna) y con otros cambios de la misma estación.
        actual = Estacion.objects.select_for_update().get(pk=estacion.pk)
        if actual.activa and not estacion.activa:
            validar_desactivacion(actual)
    estacion.save()
    estado = "activa" if estacion.activa else "inactiva"
    responsable = estacion.responsable_id or "sin asignar"
    registrar(
        usuario,
        "configurar_estacion",
        estacion,
        f"{estacion}. Responsable: {responsable}. Estado: {estado}.",
    )
    return estacion
