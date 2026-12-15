"""Asignaciones vigentes y cambio de perfil (HU-89)."""

from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction
from django.utils import timezone

from .models import ROLES_CLIENTES, ROLES_CON_SEGUNDO_FACTOR, AsignacionRol, Rol, Usuario
from .services import (
    _exigir_gestor_usuarios,
    _exigir_motivo,
    _proteger_ultimo_dueno,
    _sincronizar_acceso_al_admin,
    _validar_rol_y_cliente,
    recortar_motivo,
    registrar,
)


def roles_de(usuario: Usuario) -> list[str]:
    return list(
        usuario.asignaciones_rol.filter(revocado_en__isnull=True)
        .order_by("rol")
        .values_list("rol", flat=True)
    )


# Barra lateral del dueño: vistas de cada rol del equipo, en el orden del flujo del negocio
# (dirección, administración, venta, bodega, producción, cobro y taller).
ORDEN_VISTAS_DUENO: tuple[str, ...] = (
    Rol.DUENO,
    Rol.ADMINISTRACION,
    Rol.JEFE_COMERCIAL,
    Rol.JEFE_BODEGA,
    Rol.JEFE_PRODUCCION,
    Rol.FINANZAS,
    Rol.OPERARIO,
)
MOTIVO_VISTA_DUENO = "Vista habilitada desde la barra lateral del dueño"


def es_dueno_vigente(usuario: Usuario) -> bool:
    """La cuenta tiene el rol Dueño vigente, aunque en este momento opere con otro rol."""
    return bool(
        usuario.is_authenticated
        and usuario.is_active
        and usuario.asignaciones_rol.filter(rol=Rol.DUENO, revocado_en__isnull=True).exists()
    )


@transaction.atomic
def cambiar_vista_dueno(usuario: Usuario, rol: str) -> Usuario:
    """El dueño pasa a la vista de un rol del equipo desde su barra lateral.

    Si la cuenta aún no tiene ese rol, se le asigna (queda en la bitácora) y luego se activa
    con las mismas reglas de `cambiar_rol_activo`. Solo para cuentas con el rol Dueño vigente.
    """
    cuenta = Usuario.objects.select_for_update().get(pk=usuario.pk)
    if not es_dueno_vigente(cuenta):
        raise PermissionDenied("Solo el dueño puede cambiar de vista desde la barra lateral.")
    if rol not in ORDEN_VISTAS_DUENO:
        raise PermissionDenied("Esa vista no está disponible en la barra lateral.")
    _, creada = cuenta.asignaciones_rol.get_or_create(
        rol=rol,
        revocado_en=None,
        defaults={"asignado_por": cuenta, "motivo": MOTIVO_VISTA_DUENO},
    )
    if creada:
        registrar(
            cuenta,
            "asignar_rol",
            cuenta,
            recortar_motivo(f"{Rol(rol).label}: {MOTIVO_VISTA_DUENO}"),
        )
    return cambiar_rol_activo(usuario, rol)


def exige_segundo_factor(usuario: Usuario) -> bool:
    return usuario.rol in ROLES_CON_SEGUNDO_FACTOR or (
        usuario.pk is not None
        and usuario.rol not in ROLES_CLIENTES
        and usuario.asignaciones_rol.filter(
            rol__in=ROLES_CON_SEGUNDO_FACTOR, revocado_en__isnull=True
        ).exists()
    )


def _bloquear_gestion(actor: Usuario, usuario: Usuario, rol: str) -> tuple[Usuario, Usuario]:
    cuentas = {
        cuenta.pk: cuenta
        for cuenta in Usuario.objects.select_for_update()
        .filter(pk__in=[actor.pk, usuario.pk])
        .order_by("pk")
    }
    actor = cuentas[actor.pk]
    usuario = cuentas[usuario.pk]
    _exigir_gestor_usuarios(actor, usuario, rol)
    if actor.pk == usuario.pk and actor.rol != Rol.DUENO:
        raise PermissionDenied("No puedes modificar los roles de tu propia cuenta.")
    return actor, usuario


@transaction.atomic
def asignar_rol(actor: Usuario, usuario: Usuario, rol: str, motivo: str) -> AsignacionRol:
    actor, usuario = _bloquear_gestion(actor, usuario, rol)
    motivo = _exigir_motivo(motivo)
    _validar_rol_y_cliente(rol, usuario.cliente)
    if (rol in ROLES_CLIENTES) != usuario.es_cliente:
        raise ValidationError("Una cuenta de cliente no se combina con perfiles del equipo.")
    if rol in ROLES_CLIENTES and rol != usuario.rol:
        raise ValidationError("Cambia el tipo de cuenta de cliente desde la edición de usuario.")
    tenia_segundo_factor = exige_segundo_factor(usuario)
    asignacion, creada = usuario.asignaciones_rol.get_or_create(
        rol=rol, revocado_en=None, defaults={"asignado_por": actor, "motivo": motivo}
    )
    if creada:
        if not tenia_segundo_factor and rol in ROLES_CON_SEGUNDO_FACTOR:
            usuario.version_sesion += 1
            usuario.save(update_fields=["version_sesion"])
        registrar(actor, "asignar_rol", usuario, recortar_motivo(f"{Rol(rol).label}: {motivo}"))
    return asignacion


def _activar(usuario: Usuario, rol: str) -> None:
    _validar_rol_y_cliente(rol, usuario.cliente)
    usuario.rol = rol
    _sincronizar_acceso_al_admin(usuario)
    usuario.version_sesion += 1
    usuario.save(update_fields=["rol", "is_staff", "is_superuser", "version_sesion"])


@transaction.atomic
def revocar_rol(actor: Usuario, usuario: Usuario, rol: str, motivo: str) -> None:
    actor, usuario = _bloquear_gestion(actor, usuario, rol)
    motivo = _exigir_motivo(motivo)
    vigentes = {fila.rol: fila for fila in usuario.asignaciones_rol.filter(revocado_en=None)}
    asignacion = vigentes.pop(rol, None)
    if asignacion is None:
        return
    if not vigentes:
        raise ValidationError("La cuenta debe conservar al menos un rol.")
    if actor.pk == usuario.pk and usuario.rol == rol:
        raise ValidationError("Cambia tu rol activo antes de retirar este rol.")
    if rol == Rol.DUENO and usuario.is_active:
        _proteger_ultimo_dueno(usuario)
    if usuario.rol == rol:
        _activar(usuario, min(vigentes))
    asignacion.revocado_en = timezone.now()
    asignacion.save(update_fields=["revocado_en"])
    registrar(actor, "revocar_rol", usuario, recortar_motivo(f"{Rol(rol).label}: {motivo}"))


@transaction.atomic
def cambiar_rol_activo(usuario: Usuario, rol: str) -> Usuario:
    cuenta = Usuario.objects.select_for_update().get(pk=usuario.pk)
    if not cuenta.is_active or rol not in roles_de(cuenta):
        raise PermissionDenied("El rol solicitado no está asignado a tu cuenta.")
    if cuenta.version_sesion != usuario.version_sesion:
        raise PermissionDenied("Vuelve a ingresar para cambiar de rol.")
    if cuenta.rol != rol:
        anterior = cuenta.get_rol_display()
        _activar(cuenta, rol)
        registrar(cuenta, "cambiar_rol_activo", cuenta, f"{anterior} a {cuenta.get_rol_display()}")
        usuario.rol = cuenta.rol
        usuario.version_sesion = cuenta.version_sesion
    return cuenta
