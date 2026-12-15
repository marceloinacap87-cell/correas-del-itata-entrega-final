"""Administración de usuarios y consulta de la bitácora en el admin de Django."""

from typing import Any

from allauth.account.models import EmailAddress
from allauth.mfa.models import Authenticator
from django.contrib import admin
from django.contrib.auth.admin import UserAdmin
from django.contrib.auth.models import Group
from django.http import HttpRequest

from .models import Bitacora, Usuario


@admin.register(Usuario)
class UsuarioAdmin(UserAdmin):  # type: ignore[type-arg]
    """Usuarios en solo lectura: se administran en /usuarios/, con bitácora (HU-54, D-22)."""

    ordering = ("correo",)
    list_display = ("correo", "nombre", "rol", "cliente", "is_active")
    list_filter = ("rol", "is_active")
    search_fields = ("correo", "nombre")
    fieldsets = (
        (None, {"fields": ("correo", "password")}),
        ("Datos", {"fields": ("nombre", "rol", "cliente")}),
        ("Acceso", {"fields": ("is_active", "is_staff", "is_superuser", "groups")}),
        ("Fechas", {"fields": ("last_login", "date_joined")}),
    )
    add_fieldsets = (
        (
            None,
            {
                "classes": ("wide",),
                "fields": ("correo", "nombre", "rol", "cliente", "password1", "password2"),
            },
        ),
    )

    readonly_fields = ("correo", "nombre", "rol", "cliente", "is_active", "last_login")

    def has_add_permission(self, request: HttpRequest) -> bool:
        return False

    def has_change_permission(self, request: HttpRequest, obj: Any = None) -> bool:
        return False

    def has_delete_permission(self, request: HttpRequest, obj: Any = None) -> bool:
        return False


@admin.register(Bitacora)
class BitacoraAdmin(admin.ModelAdmin):  # type: ignore[type-arg]
    """Bitácora de solo lectura: solo se inserta desde los servicios (RNF-10)."""

    list_display = ("creado_en", "usuario", "accion", "entidad", "entidad_id", "motivo")
    list_filter = ("accion", "entidad")
    search_fields = ("motivo", "entidad")

    def has_add_permission(self, request: HttpRequest) -> bool:
        return False

    def has_change_permission(self, request: HttpRequest, obj: Any = None) -> bool:
        return False

    def has_delete_permission(self, request: HttpRequest, obj: Any = None) -> bool:
        return False


# Correos, autenticadores y grupos salen del admin: con ellos el dueño podía redirigir el
# restablecimiento de clave de otro usuario o quitarle el segundo factor sin dejar rastro en la
# bitácora (D-22). Los permisos del sistema salen del rol (rules), no de grupos.
for _modelo in (EmailAddress, Authenticator, Group):
    if admin.site.is_registered(_modelo):
        admin.site.unregister(_modelo)
