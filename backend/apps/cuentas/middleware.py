"""Middleware de cuentas: segundo factor obligatorio y expiración de sesiones por inactividad."""

import time
from collections.abc import Callable

from allauth.mfa.models import Authenticator
from django.conf import settings
from django.contrib.auth import logout
from django.http import HttpRequest, HttpResponse, JsonResponse
from django.shortcuts import redirect

from .models import ROLES_TRABAJADORES, Rol
from .signals import CLAVE_ELEGIR_ROL, CLAVE_INICIO_SESION, CLAVE_ULTIMA_ACTIVIDAD, registrar_evento

# Rutas que no exigen TOTP. /cuentas/ queda libre para que la persona pueda ingresar y activar
# el segundo factor; si no, la redirección a la activación sería un ciclo.
RUTAS_LIBRES = ("/cuentas/", "/salud/", "/static/", "/media/", "/__debug__/")

# La marca de última actividad se reescribe a lo más una vez por este intervalo, para no
# guardar la sesión en cada petición.
INTERVALO_MARCA_ACTIVIDAD = 60


class ExigirSegundoFactorMiddleware:
    """Exige el segundo paso configurado para dueño y administración.

    En la API responde 403 en JSON, porque una isla no puede seguir una redirección a HTML.
    """

    def __init__(self, get_response: Callable[[HttpRequest], HttpResponse]) -> None:
        self.get_response = get_response

    def __call__(self, request: HttpRequest) -> HttpResponse:
        usuario = getattr(request, "user", None)
        from .segundo_factor_correo import (
            acceso_directo_demo,
            defensa_sin_enlace,
            enlace_defensa,
            habilitado,
        )

        if acceso_directo_demo():
            return self.get_response(request)
        if usuario is not None and usuario.is_authenticated and defensa_sin_enlace(usuario):
            if request.path.startswith("/cuentas/2fa/"):
                return redirect("inicio")
            return self.get_response(request)
        if usuario is not None and usuario.is_authenticated and enlace_defensa(usuario):
            from allauth.account.authentication import get_authentication_records

            if not any(
                registro.get("method") == "code"
                for registro in get_authentication_records(request, usuario)
            ):
                logout(request)
                acceso = "ingreso_trabajadores" if usuario.es_trabajador else "ingreso_clientes"
                return redirect(acceso)
            if request.path.startswith("/cuentas/2fa/"):
                return redirect("inicio")
            return self.get_response(request)
        if habilitado():
            if usuario is not None and usuario.is_authenticated and usuario.exige_segundo_factor:
                from allauth.account.internal.flows.login import get_authentication_records

                confirmado = any(
                    registro.get("method") == "code"
                    for registro in get_authentication_records(request, usuario)
                )
                if not confirmado:
                    logout(request)
                    return redirect("ingreso_trabajadores")
                if request.path.startswith("/cuentas/2fa/"):
                    return redirect("inicio")
            return self.get_response(request)
        if (
            usuario is not None
            and usuario.is_authenticated
            and getattr(usuario, "exige_segundo_factor", False)
            and not request.path.startswith(RUTAS_LIBRES)
            and not Authenticator.objects.filter(
                user=usuario, type=Authenticator.Type.TOTP
            ).exists()
        ):
            if request.path.startswith("/api/"):
                return JsonResponse({"detalle": "Debes activar el segundo factor."}, status=403)
            return redirect("mfa_activate_totp")
        return self.get_response(request)


def limites_sesion(rol: str) -> tuple[int, int] | None:
    """(inactividad máxima, duración máxima) en segundos para el rol, o None si no aplica.

    Dueño y administración: SESION_INACTIVIDAD_MINUTOS (30 min por defecto) y como máximo
    SESSION_COOKIE_AGE (8 h). Operario: SESION_INACTIVIDAD_MINUTOS_OPERARIO (120 min por
    defecto) y como máximo SESION_HORAS_OPERARIO (12 h), la duración que ya tenía.
    Los clientes no tienen límite de inactividad: conservan la expiración de la cookie.
    """
    if rol == Rol.OPERARIO:
        return (
            settings.SESION_INACTIVIDAD_MINUTOS_OPERARIO * 60,
            settings.SESION_HORAS_OPERARIO * 3600,
        )
    if rol in ROLES_TRABAJADORES:
        return settings.SESION_INACTIVIDAD_MINUTOS * 60, settings.SESSION_COOKIE_AGE
    return None


class ExpirarSesionInactivaMiddleware:
    """Cierra la sesión del personal tras un periodo sin actividad o al superar su máximo.

    La inactividad se mide desde la última petición; el máximo absoluto, desde el ingreso
    (no se renueva con la actividad). Al expirar se cierra la sesión, se registra el evento
    en `correas.seguridad` y la petición sigue como anónima: las vistas piden ingresar
    (redirección) y la API responde 403.
    """

    def __init__(self, get_response: Callable[[HttpRequest], HttpResponse]) -> None:
        self.get_response = get_response

    def __call__(self, request: HttpRequest) -> HttpResponse:
        usuario = getattr(request, "user", None)
        limites = (
            limites_sesion(getattr(usuario, "rol", ""))
            if usuario is not None and usuario.is_authenticated
            else None
        )
        if limites is not None and usuario is not None:
            inactividad, maximo = limites
            sesion = request.session
            ahora = time.time()
            inicio = sesion.get(CLAVE_INICIO_SESION)
            ultima = sesion.get(CLAVE_ULTIMA_ACTIVIDAD)
            motivo = None
            if isinstance(inicio, int | float) and ahora - inicio > maximo:
                motivo = "maximo"
            elif isinstance(ultima, int | float) and ahora - ultima > inactividad:
                motivo = "inactividad"
            if motivo:
                registrar_evento("sesion_expirada", request, usuario.pk, motivo=motivo)
                logout(request)
            elif not (
                request.method == "GET"
                and request.path_info in ("/", "/produccion/taller/")
                and request.GET.get("traspasos") == "1"
            ):
                # Sesiones abiertas antes de este control: empiezan a contar desde ahora.
                if not isinstance(inicio, int | float):
                    sesion[CLAVE_INICIO_SESION] = ahora
                if not isinstance(ultima, int | float) or (
                    ahora - ultima >= INTERVALO_MARCA_ACTIVIDAD
                ):
                    sesion[CLAVE_ULTIMA_ACTIVIDAD] = ahora
        return self.get_response(request)


class ElegirRolMiddleware:
    """Pide la elección del perfil incluso tras un ingreso con destino explícito."""

    def __init__(self, get_response: Callable[[HttpRequest], HttpResponse]) -> None:
        self.get_response = get_response

    def __call__(self, request: HttpRequest) -> HttpResponse:
        if (
            request.session.get(CLAVE_ELEGIR_ROL)
            and request.user.is_authenticated
            and not request.path.startswith(RUTAS_LIBRES)
            and request.path not in ("/equipo/elegir-rol/", "/equipo/rol/")
        ):
            if request.path.startswith("/api/"):
                return JsonResponse({"detalle": "Debes elegir tu rol activo."}, status=403)
            return redirect("elegir_rol")
        return self.get_response(request)
