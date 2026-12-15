"""Formulario de ingreso: verificación de correo según el rol y sesión del operario."""

from typing import Any

from allauth.account import app_settings as allauth_settings
from allauth.account.forms import LoginForm
from django.conf import settings
from django.http import HttpRequest, HttpResponse

from .models import ROLES_CLIENTES, Rol


class FormularioIngreso(LoginForm):  # type: ignore[misc]
    """Ingreso por correo y clave en los dos accesos (HU-72).

    El adaptador (`AdaptadorCuentas.authenticate`) ya rechazó las cuentas del otro acceso. Aquí
    se decide la verificación del correo: obligatoria para los clientes (HU-69) y omitida para
    los trabajadores, cuyas cuentas crea el dueño. allauth fija la expiración de la sesión
    después del ingreso; aquí se reaplica la del operario.
    """

    def clean(self) -> dict[str, Any]:
        datos: dict[str, Any] = super().clean()
        ingreso = getattr(self, "_login", None)
        usuario = getattr(self, "user", None)
        if ingreso is not None and usuario is not None:
            metodo = allauth_settings.EmailVerificationMethod
            from .segundo_factor_correo import acceso_directo_demo

            ingreso.email_verification = (
                metodo.MANDATORY
                if getattr(usuario, "rol", None) in ROLES_CLIENTES and not acceso_directo_demo()
                else metodo.NONE
            )
        return datos

    def login(self, request: HttpRequest, redirect_url: str | None = None) -> HttpResponse:
        respuesta: HttpResponse = super().login(request, redirect_url)
        usuario: Any = getattr(self, "user", None)
        if getattr(usuario, "rol", None) == Rol.OPERARIO and request.user.is_authenticated:
            request.session.set_expiry(settings.SESION_HORAS_OPERARIO * 3600)
        return respuesta
