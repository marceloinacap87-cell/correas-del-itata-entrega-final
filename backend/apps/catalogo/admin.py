"""Catálogo en el admin de Django; los precios se gestionan en su propia pantalla."""

from typing import Any

from django.contrib import admin
from django.http import HttpRequest

from .models import PrecioCliente, Producto, Variante


@admin.register(Producto)
class ProductoAdmin(admin.ModelAdmin):  # type: ignore[type-arg]
    """Admin de productos del catálogo."""

    list_display = ("codigo", "nombre", "ancho_cm", "activo")


@admin.register(Variante)
class VarianteAdmin(admin.ModelAdmin):  # type: ignore[type-arg]
    """Admin de variantes (producto, color y largo)."""

    list_display = ("producto", "color", "largo_cm", "activa")
    list_filter = ("producto", "color", "activa")


@admin.register(PrecioCliente)
class PrecioClienteAdmin(admin.ModelAdmin):  # type: ignore[type-arg]
    """Solo lectura: los precios se registran y anulan en /precios/, con bitácora (HU-06)."""

    list_display = ("producto", "canal", "cliente", "precio_neto", "vigente_desde", "anulado_en")
    list_filter = ("canal", "producto")

    def has_add_permission(self, request: HttpRequest) -> bool:
        return False

    def has_change_permission(self, request: HttpRequest, obj: Any = None) -> bool:
        return False

    def has_delete_permission(self, request: HttpRequest, obj: Any = None) -> bool:
        return False
