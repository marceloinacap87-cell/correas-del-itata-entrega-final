"""Administración de usuarios por el dueño (HU-54, CU-28): lista, alta, edición y acceso."""

import logging
from collections.abc import Callable
from typing import Any, cast

from allauth.account.forms import ResetPasswordForm
from allauth.mfa.models import Authenticator
from django.contrib import messages
from django.contrib.auth import update_session_auth_hash
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied, ValidationError
from django.db.models import Exists, OuterRef
from django.http import HttpRequest, HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from .forms_usuarios import AccesoForm, FiltroUsuariosForm, GestionRolForm, UsuarioForm
from .models import (
    ROLES_CON_SEGUNDO_FACTOR,
    ROLES_TRABAJADORES,
    AsignacionRol,
    Bitacora,
    Rol,
    Usuario,
)
from .roles import asignar_rol, revocar_rol, roles_de
from .services import (
    _exigir_gestor_usuarios,
    activar_usuario,
    crear_usuario,
    desactivar_usuario,
    modificar_usuario,
    revocar_sesiones,
)

logger = logging.getLogger(__name__)

HISTORIAL_MAXIMO = 20
ACCIONES_LEGIBLES = {
    "crear_usuario": "Usuario creado",
    "modificar_usuario": "Datos cambiados",
    "cambiar_rol": "Rol cambiado",
    "asignar_rol": "Rol asignado",
    "revocar_rol": "Rol retirado",
    "cambiar_rol_activo": "Rol activo cambiado",
    "desactivar_usuario": "Acceso desactivado",
    "activar_usuario": "Acceso activado",
    "revocar_sesiones": "Sesiones cerradas",
}  # acciones recientes que se muestran en el detalle del usuario


def _gestor(request: HttpRequest) -> Usuario:
    """Usuario autorizado a gestionar cuentas."""
    if not request.user.has_perm("cuentas.administrar_usuarios"):
        raise PermissionDenied
    return cast(Usuario, request.user)


def _con_segundo_factor() -> Any:
    """Anotación: indica si el usuario ya activó su TOTP (para avisar si un interno no lo tiene)."""
    return Exists(
        Authenticator.objects.filter(user_id=OuterRef("pk"), type=Authenticator.Type.TOTP)
    )


def _requiere_segundo_factor() -> Any:
    """Anotación: indica si la cuenta exige segundo factor por alguno de sus roles vigentes."""
    return Exists(
        AsignacionRol.objects.filter(
            usuario_id=OuterRef("pk"),
            rol__in=ROLES_CON_SEGUNDO_FACTOR,
            revocado_en__isnull=True,
        )
    )


@login_required
def lista(request: HttpRequest) -> HttpResponse:
    """Usuarios con su rol, cliente, estado del acceso y último ingreso."""
    _gestor(request)
    filtros = FiltroUsuariosForm(request.GET or None)
    usuarios = (
        Usuario.objects.select_related("cliente")
        .annotate(
            tiene_segundo_factor=_con_segundo_factor(),
            requiere_segundo_factor=_requiere_segundo_factor(),
        )
        .order_by("-is_active", "rol", "nombre")
    )
    if filtros.is_valid():
        if filtros.cleaned_data["rol"]:
            usuarios = usuarios.filter(
                Exists(
                    AsignacionRol.objects.filter(
                        usuario_id=OuterRef("pk"),
                        rol=filtros.cleaned_data["rol"],
                        revocado_en__isnull=True,
                    )
                )
            )
        estado = filtros.cleaned_data["estado"]
        if estado:
            usuarios = usuarios.filter(is_active=estado == "activos")
    return render(
        request,
        "cuentas/usuarios.html",
        {
            "usuarios": list(usuarios),
            "filtros": filtros if filtros.is_bound else FiltroUsuariosForm(),
        },
    )


def _enviar_enlace_de_clave(request: HttpRequest, usuario: Usuario) -> bool:
    """Envía al usuario nuevo el correo de allauth para crear su clave; nadie más la conoce.

    Si el envío falla, el usuario ya quedó creado: se avisa y el dueño puede reenviarlo desde
    el ingreso ("olvidé mi clave"). Devuelve si se envió.
    """
    formulario = ResetPasswordForm(data={"email": usuario.correo})
    try:
        if formulario.is_valid():
            formulario.save(request)
            return True
    except Exception:  # el correo es un servicio externo: no debe deshacer el alta
        logger.exception("No se pudo enviar el enlace de clave a %s", usuario.pk)
    return False


@login_required
def nuevo(request: HttpRequest) -> HttpResponse:
    """Alta de un usuario con su rol; recibe por correo el enlace para crear su clave."""
    actor = _gestor(request)
    formulario = UsuarioForm(request.POST or None, permite_dueno=actor.rol == Rol.DUENO)
    if request.method == "POST" and formulario.is_valid():
        datos = formulario.cleaned_data
        try:
            usuario = crear_usuario(
                actor=actor,
                correo=datos["correo"],
                nombre=datos["nombre"],
                rol=datos["rol"],
                cliente=datos["cliente"],
                motivo=datos["motivo"],
            )
        except ValidationError as error:
            for mensaje in error.messages:
                formulario.add_error(None, mensaje)
        else:
            if _enviar_enlace_de_clave(request, usuario):
                messages.success(
                    request,
                    f"{usuario.nombre} fue creado y recibirá un correo para crear su clave.",
                )
            else:
                messages.warning(
                    request,
                    f"{usuario.nombre} fue creado, pero el correo no se pudo enviar. Pídele que "
                    "use “¿Olvidaste tu clave?” en el ingreso.",
                )
            return redirect("usuarios:detalle", pk=usuario.pk)
    return render(
        request,
        "cuentas/usuario_formulario.html",
        {"formulario": formulario, "usuario": None, "es_creacion": True},
    )


@login_required
def editar(request: HttpRequest, pk: int) -> HttpResponse:
    """Cambio de nombre, rol y cliente de un usuario existente."""
    actor = _gestor(request)
    usuario = get_object_or_404(Usuario, pk=pk)
    _exigir_gestor_usuarios(actor, usuario)
    inicial = {"nombre": usuario.nombre, "rol": usuario.rol, "cliente": usuario.cliente}
    formulario = UsuarioForm(
        request.POST or None,
        initial=inicial,
        es_creacion=False,
        permite_dueno=actor.rol == Rol.DUENO,
    )
    if request.method == "POST" and formulario.is_valid():
        datos = formulario.cleaned_data
        try:
            modificar_usuario(
                actor=actor,
                usuario=usuario,
                nombre=datos["nombre"],
                rol=datos["rol"],
                cliente=datos["cliente"],
                motivo=datos["motivo"],
            )
        except ValidationError as error:
            for mensaje in error.messages:
                formulario.add_error(None, mensaje)
        else:
            messages.success(request, "Cambios guardados.")
            return redirect("usuarios:detalle", pk=usuario.pk)
    return render(
        request,
        "cuentas/usuario_formulario.html",
        {"formulario": formulario, "usuario": usuario, "es_creacion": False},
    )


def _pagina_detalle(
    request: HttpRequest, actor: Usuario, usuario: Usuario, error_acceso: str | None = None
) -> HttpResponse:
    """Detalle con las acciones de acceso y el historial del usuario en la bitácora."""
    usuario.tiene_segundo_factor = Authenticator.objects.filter(  # type: ignore[attr-defined]
        user=usuario, type=Authenticator.Type.TOTP
    ).exists()
    bitacora = list(
        Bitacora.objects.filter(entidad="cuentas.usuario", entidad_id=usuario.pk).select_related(
            "usuario"
        )[:HISTORIAL_MAXIMO]
    )
    for registro in bitacora:
        registro.accion_legible = ACCIONES_LEGIBLES.get(  # type: ignore[attr-defined]
            registro.accion, registro.accion
        )
    vigentes = roles_de(usuario)
    return render(
        request,
        "cuentas/usuario_detalle.html",
        {
            "usuario": usuario,
            "es_uno_mismo": usuario.pk == actor.pk,
            "formulario_acceso": AccesoForm(),
            "error_acceso": error_acceso,
            "bitacora": list(bitacora),
            "roles_vigentes": [(rol, Rol(rol).label) for rol in vigentes],
            "roles_disponibles": [
                (rol, etiqueta)
                for rol, etiqueta in Rol.choices
                if rol in ROLES_TRABAJADORES
                and rol not in vigentes
                and (rol != Rol.DUENO or actor.rol == Rol.DUENO)
            ],
            "puede_retirar_roles": len(vigentes) > 1,
            "puede_gestionar": actor.rol == Rol.DUENO or Rol.DUENO not in vigentes,
            "puede_editar_roles": (actor.rol == Rol.DUENO or Rol.DUENO not in vigentes)
            and (actor.rol == Rol.DUENO or usuario.pk != actor.pk),
        },
    )


@login_required
def detalle(request: HttpRequest, pk: int) -> HttpResponse:
    """Datos del usuario, acciones de acceso e historial."""
    actor = _gestor(request)
    return _pagina_detalle(request, actor, get_object_or_404(Usuario, pk=pk))


@login_required
@require_POST
def gestionar_rol(request: HttpRequest, pk: int) -> HttpResponse:
    actor = _gestor(request)
    usuario = get_object_or_404(Usuario, pk=pk)
    _exigir_gestor_usuarios(actor, usuario)
    accion = request.POST.get("accion")
    if accion not in ("asignar", "retirar"):
        return _pagina_detalle(request, actor, usuario, "La acción de rol no es válida.")
    formulario = GestionRolForm(request.POST)
    if not formulario.is_valid():
        errores = " ".join(str(error) for lista in formulario.errors.values() for error in lista)
        return _pagina_detalle(request, actor, usuario, errores)
    servicio = asignar_rol if accion == "asignar" else revocar_rol
    try:
        servicio(actor, usuario, formulario.cleaned_data["rol"], formulario.cleaned_data["motivo"])
    except ValidationError as error:
        return _pagina_detalle(request, actor, usuario, " ".join(error.messages))
    messages.success(request, "Rol asignado." if accion == "asignar" else "Rol retirado.")
    return redirect("usuarios:detalle", pk=usuario.pk)


def _accion_de_acceso(
    request: HttpRequest, pk: int, servicio: Callable[..., Usuario], exito: str
) -> HttpResponse:
    """Ejecuta activar, desactivar o revocar con el motivo del formulario."""
    actor = _gestor(request)
    usuario = get_object_or_404(Usuario, pk=pk)
    _exigir_gestor_usuarios(actor, usuario)
    formulario = AccesoForm(request.POST)
    if not formulario.is_valid():
        # Un motivo vacío pide el motivo; uno demasiado largo muestra el límite del formulario.
        motivo = (request.POST.get("motivo") or "").strip()
        error = (
            "Indica el motivo: queda en la bitácora."
            if not motivo
            else " ".join(str(e) for e in formulario.errors.get("motivo", []))
        )
        return _pagina_detalle(request, actor, usuario, error)
    try:
        usuario = servicio(actor=actor, usuario=usuario, motivo=formulario.cleaned_data["motivo"])
    except ValidationError as error:
        return _pagina_detalle(request, actor, usuario, " ".join(error.messages))
    if usuario.pk == actor.pk:
        # El dueño cerró sus otras sesiones (su tablet perdida): conserva la que está usando.
        update_session_auth_hash(request, usuario)
    messages.success(request, exito)
    return redirect("usuarios:detalle", pk=usuario.pk)


@login_required
@require_POST
def desactivar(request: HttpRequest, pk: int) -> HttpResponse:
    """Quita el acceso (CA-22): sus sesiones abiertas caen de inmediato."""
    return _accion_de_acceso(request, pk, desactivar_usuario, "Acceso desactivado.")


@login_required
@require_POST
def activar(request: HttpRequest, pk: int) -> HttpResponse:
    """Devuelve el acceso a un usuario desactivado."""
    return _accion_de_acceso(request, pk, activar_usuario, "Acceso activado.")


@login_required
@require_POST
def revocar(request: HttpRequest, pk: int) -> HttpResponse:
    """Cierra todas las sesiones del usuario (por ejemplo, una tablet perdida)."""
    return _accion_de_acceso(
        request, pk, revocar_sesiones, "Sesiones cerradas: deberá volver a ingresar."
    )
