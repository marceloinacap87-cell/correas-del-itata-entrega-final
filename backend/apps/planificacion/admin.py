"""Solo lectura: los parámetros se editan en sus pantallas con bitácora (HU-21 y HU-22, en I3)."""

from typing import Any

from django.contrib import admin
from django.http import HttpRequest

from .models import Calendario, Estacion, ParametrosPlanificacion, TiempoEstandar


class SoloLectura(admin.ModelAdmin):  # type: ignore[type-arg]
    """Base de solo lectura: el admin permite consultar, pero no agregar, cambiar ni borrar."""

    def has_add_permission(self, request: HttpRequest) -> bool:
        return False

    def has_change_permission(self, request: HttpRequest, obj: Any = None) -> bool:
        return False

    def has_delete_permission(self, request: HttpRequest, obj: Any = None) -> bool:
        return False


@admin.register(Estacion)
class EstacionAdmin(SoloLectura):
    """Consulta de estaciones y responsables."""

    list_display = ("orden", "nombre", "responsable", "activa")


@admin.register(TiempoEstandar)
class TiempoEstandarAdmin(SoloLectura):
    """Consulta de tiempos estándar por estación y producto."""

    list_display = ("estacion", "producto", "minutos_100u", "preparacion_min", "vigente_desde")
    list_filter = ("producto", "estacion")


@admin.register(Calendario)
class CalendarioAdmin(SoloLectura):
    """Consulta de las excepciones de calendario."""

    list_display = ("fecha", "estacion", "minutos_disponibles", "motivo")


@admin.register(ParametrosPlanificacion)
class ParametrosAdmin(SoloLectura):
    """Consulta de la fila única de ParametrosPlanificacion."""

    list_display = (
        "jornada_minutos",
        "eficiencia",
        "dias_despacho",
        "inicio_jornada",
        "lote_max",
        "secado_horas",
        "corte_secado",
        "cupo_consumidores_semana",
        "cupo_consumidores_peak",
        "meses_peak",
    )
