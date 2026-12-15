"""Edición de los parámetros de la tienda pública (fila única)."""

from typing import Any

from django.contrib import admin
from django.http import HttpRequest

from apps.cuentas.services import registrar

from .models import ParametrosTienda


@admin.register(ParametrosTienda)
class ParametrosTiendaAdmin(admin.ModelAdmin):  # type: ignore[type-arg]
    """Topes del checkout público: se editan, pero la fila no se agrega ni se borra."""

    list_display = ("max_correas_encargo", "porcentaje_pendientes")

    def has_add_permission(self, request: HttpRequest) -> bool:
        return False

    def has_delete_permission(self, request: HttpRequest, obj: Any = None) -> bool:
        return False

    def save_model(self, request: HttpRequest, obj: Any, form: Any, change: bool) -> None:
        super().save_model(request, obj, form, change)
        registrar(
            request.user,  # type: ignore[arg-type]
            "cambiar_parametros_tienda",
            obj,
            f"Tope por encargo {obj.max_correas_encargo} correas; pendientes de pago hasta "
            f"{obj.porcentaje_pendientes} % del cupo semanal",
        )
