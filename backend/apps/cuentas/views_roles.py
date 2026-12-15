"""Elección del rol activo de la cuenta."""

from typing import cast

from django.conf import settings
from django.contrib.auth import update_session_auth_hash
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.http import HttpRequest, HttpResponse
from django.shortcuts import redirect, render
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_GET, require_POST

from .models import Rol, Usuario
from .roles import cambiar_rol_activo, cambiar_vista_dueno, roles_de
from .signals import CLAVE_ELEGIR_ROL


def _trabajador(request: HttpRequest) -> Usuario:
    usuario = cast(Usuario, request.user)
    if not usuario.es_trabajador or not usuario.is_active:
        raise PermissionDenied
    return usuario


@login_required
@never_cache
@require_GET
def elegir(request: HttpRequest) -> HttpResponse:
    usuario = _trabajador(request)
    opciones = [(rol, Rol(rol).label) for rol in roles_de(usuario)]
    if len(opciones) < 2:
        request.session.pop(CLAVE_ELEGIR_ROL, None)
        return redirect("inicio")
    return render(request, "cuentas/elegir_rol.html", {"opciones": opciones})


@login_required
@require_POST
def cambiar(request: HttpRequest) -> HttpResponse:
    usuario = cambiar_rol_activo(_trabajador(request), request.POST.get("rol", ""))
    update_session_auth_hash(request, usuario)
    request.session.set_expiry(
        settings.SESION_HORAS_OPERARIO * 3600 if usuario.rol == Rol.OPERARIO else None
    )
    request.session.pop(CLAVE_ELEGIR_ROL, None)
    return redirect("inicio")


@login_required
@require_POST
def cambiar_vista(request: HttpRequest) -> HttpResponse:
    """Barra lateral del dueño: pasa a la vista de otro rol del equipo (o vuelve a Dueño)."""
    usuario = cambiar_vista_dueno(_trabajador(request), request.POST.get("rol", ""))
    update_session_auth_hash(request, usuario)
    request.session.set_expiry(
        settings.SESION_HORAS_OPERARIO * 3600 if usuario.rol == Rol.OPERARIO else None
    )
    request.session.pop(CLAVE_ELEGIR_ROL, None)
    return redirect("inicio")
