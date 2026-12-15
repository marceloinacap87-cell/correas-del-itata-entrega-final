"""Trabajo pendiente de Taller para la pantalla de lotes y las bandejas."""

from django.db.models import Prefetch

from apps.cuentas.models import Usuario
from apps.planificacion.models import Estacion

from .avances import ESTADOS_CON_AVANCE, calcular_saldos, puede_operar_estacion
from .models import Defecto, EstadoProduccion, Lote, RegistroAvance, ResolucionDefecto


def lotes_del_operario(usuario: Usuario) -> list[dict]:
    """Trabajo pendiente en las estaciones accesibles, sin datos de clientes ni precios."""
    estaciones = list(Estacion.objects.filter(activa=True))
    asignadas = {e.pk for e in estaciones if puede_operar_estacion(usuario, e)}
    if not asignadas:
        return []
    lotes = (
        Lote.objects.filter(orden__pedido__estado__in=ESTADOS_CON_AVANCE)
        .exclude(estado=EstadoProduccion.TERMINADO)
        .select_related("orden__pedido", "linea_pedido__variante__producto")
        .prefetch_related(
            Prefetch("avances", queryset=RegistroAvance.objects.all(), to_attr="avances_panel"),
            Prefetch(
                "defectos",
                queryset=Defecto.objects.filter(resolucion=ResolucionDefecto.DESCARTAR),
                to_attr="descartes_panel",
            ),
        )
        .order_by("orden__numero", "posicion")
    )
    salida = []
    for lote in lotes:
        avances: dict[tuple[int, str], int] = {}
        descartes: dict[int, int] = {}
        for avance in lote.avances_panel:
            clave = (avance.estacion_id, avance.tipo)
            avances[clave] = avances.get(clave, 0) + avance.cantidad
        for defecto in lote.descartes_panel:
            descartes[defecto.estacion_id] = (
                descartes.get(defecto.estacion_id, 0) + defecto.cantidad
            )
        saldos = [
            saldo
            for saldo in calcular_saldos(lote.cantidad, estaciones, avances, descartes)
            if saldo.estacion.pk in asignadas and not saldo.completada
        ]
        if saldos:
            salida.append({"lote": lote, "saldos": saldos})
    return salida
