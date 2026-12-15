"""Clientes en el admin de Django."""

from django.contrib import admin

from .models import Cliente


@admin.register(Cliente)
class ClienteAdmin(admin.ModelAdmin):  # type: ignore[type-arg]
    """Admin de clientes, con búsqueda por código, razón social y RUT."""

    list_display = ("codigo", "razon_social", "rut", "ciudad", "tipo", "categoria", "cupo_credito")
    list_filter = ("tipo", "categoria")
    search_fields = ("codigo", "razon_social", "rut")
