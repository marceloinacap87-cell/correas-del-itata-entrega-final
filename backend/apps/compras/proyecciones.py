"""Traducción de la proyección mensual a carga y necesidades de material."""

from collections import defaultdict
from collections.abc import Mapping
from dataclasses import replace
from datetime import date, timedelta
from decimal import Decimal

from django.utils import timezone

from apps.catalogo.models import Variante
from apps.catalogo.services import recetas_activas
from apps.planificacion.services import (
    calendario_desde,
    parametros_vigentes,
    tiempos_completos,
    tiempos_vigentes,
)
from motores.capacidad import minutos_disponibles
from motores.materiales import necesidades
from motores.proyeccion import desplazar_mes

MEZCLA_CASO = {"C3-L": 260, "C4-L": 525, "C4-D": 265, "C4-F": 150}
MEZCLA_LARGOS = {90: 15, 100: 35, 110: 30, 120: 20}
PESO_TOTAL = sum(MEZCLA_CASO.values())


def capacidad_excedida(
    mensual: Mapping[date, Decimal], mezcla: Mapping[str, int]
) -> dict[date, bool] | None:
    tiempos = tiempos_vigentes(timezone.localdate())
    if not tiempos_completos(tiempos, mezcla):
        return None
    carga_por_correa: dict[str, Decimal] = defaultdict(Decimal)
    for tiempo in tiempos:
        carga_por_correa[tiempo.recurso] += (
            tiempo.minutos_100u * mezcla.get(tiempo.producto, 0) / (100 * Decimal(PESO_TOTAL))
        )
    # La serie proyecta todos los canales. No se vuelve a descontar el cupo de consumidores.
    parametros = replace(
        parametros_vigentes(), cupo_consumidores_semana=0, cupo_consumidores_peak=0
    )
    calendario = calendario_desde(min(mensual))
    salida = {}
    for periodo, cantidad in mensual.items():
        dias = (desplazar_mes(periodo, 1) - periodo).days
        salida[periodo] = any(
            carga * cantidad
            > sum(
                minutos_disponibles(
                    periodo + timedelta(days=dia), recurso, tiempos, parametros, calendario
                )
                for dia in range(dias)
            )
            for recurso, carga in carga_por_correa.items()
        )
    return salida


def materiales_por_correa(mezcla: Mapping[str, int], color: str) -> dict[str, Decimal]:
    """Escenario explícito de un color, con la mezcla de largos del caso."""
    variantes = {
        (producto, largo): clave
        for producto, largo, clave in Variante.objects.filter(
            activa=True, producto__activo=True, producto__codigo__in=mezcla, color=color
        ).values_list("producto__codigo", "largo_cm", "pk")
    }
    lineas = []
    for producto, peso in mezcla.items():
        for largo, porcentaje in MEZCLA_LARGOS.items():
            clave = variantes.get((producto, largo))
            if clave is None:
                raise ValueError(f"Falta la variante de {producto} de {largo} cm para este color.")
            lineas.append((clave, Decimal(peso * porcentaje) / (100 * PESO_TOTAL)))
    materiales, sin_receta = necesidades(lineas, recetas_activas(clave for clave, _ in lineas))
    if sin_receta:
        raise ValueError("Faltan listas de materiales vigentes para el color seleccionado.")
    return materiales
