"""Registro operativo; nunca se habilita a clientes ni operarios."""

from django.contrib import admin

from apps.cuentas.models import Rol
from apps.cuentas.services import registrar

from .models import Incidente, Proveedor, Tratamiento


class GestionPrivacidadAdmin(admin.ModelAdmin):
    def has_module_permission(self, request):
        return request.user.is_active and request.user.rol == Rol.DUENO

    def has_view_permission(self, request, obj=None):
        return self.has_module_permission(request)

    def has_add_permission(self, request):
        return self.has_module_permission(request)

    def has_change_permission(self, request, obj=None):
        return self.has_module_permission(request)

    def has_delete_permission(self, request, obj=None):
        return False

    def save_model(self, request, obj, form, change):
        super().save_model(request, obj, form, change)
        registrar(
            request.user, "actualizar_gobierno_datos", obj, "Registro operativo de privacidad"
        )


admin.site.register([Proveedor, Tratamiento, Incidente], GestionPrivacidadAdmin)
