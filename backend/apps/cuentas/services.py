"""Servicios de cuentas: registro en la bitácora y administración de usuarios (HU-54)."""

from typing import Any

from django.core.exceptions import PermissionDenied, ValidationError
from django.db import models, transaction
from django.db.models import Exists, OuterRef
from django.utils import timezone

from apps.comun.textos import recortar

from .models import (
    MAX_ACCION,
    MAX_ENTIDAD,
    MAX_MOTIVO,
    ROLES_CLIENTES,
    AsignacionRol,
    Bitacora,
    Rol,
    Usuario,
)


@transaction.atomic
def registrar(
    usuario: Usuario | None,
    accion: str,
    entidad: models.Model | tuple[str, int],
    motivo: str = "",
) -> Bitacora:
    """Registra una acción crítica. Se llama dentro de la misma transacción que la acción.

    `entidad` puede ser la instancia afectada o un par (nombre, id).
    """
    if not accion:
        raise ValueError("La acción es obligatoria.")
    if isinstance(entidad, models.Model):
        if entidad.pk is None:
            raise ValueError("La entidad debe estar guardada antes de registrarla.")
        nombre_entidad = entidad._meta.label_lower
        id_entidad = int(entidad.pk)
    else:
        nombre_entidad, id_entidad = entidad
    motivo = (motivo or "").strip()
    for nombre, valor, maximo in (
        ("acción", accion, MAX_ACCION),
        ("entidad", nombre_entidad, MAX_ENTIDAD),
        ("motivo", motivo, MAX_MOTIVO),
    ):
        if len(valor) > maximo:
            raise ValueError(f"El campo {nombre} supera {maximo} caracteres.")
    fila = Bitacora.objects.create(
        usuario=usuario,
        rol=usuario.rol if usuario is not None else "",
        accion=accion,
        entidad=nombre_entidad,
        entidad_id=id_entidad,
        motivo=motivo,
    )
    # Lista positiva de eventos; hecho y bitácora comparten la transacción de negocio.
    from apps.notificaciones.eventos import desde_bitacora

    desde_bitacora(fila, entidad)
    return fila


# --- Administración de usuarios (HU-54, CU-28, CA-22)


def _exigir_gestor_usuarios(
    actor: Usuario, usuario: Usuario | None = None, rol: str | None = None
) -> None:
    """Administración gestiona usuarios sin poder intervenir la cuenta de un dueño."""
    if not actor.has_perm("cuentas.administrar_usuarios"):
        raise PermissionDenied("No tienes permiso para administrar usuarios.")
    if actor.rol == Rol.DUENO:
        return
    if rol == Rol.DUENO or (
        usuario is not None
        and usuario.asignaciones_rol.filter(rol=Rol.DUENO, revocado_en__isnull=True).exists()
    ):
        raise PermissionDenied("Solo el dueño puede administrar cuentas con ese rol.")


def _validar_rol_y_cliente(rol: str, cliente: Any) -> None:
    """Cliente empresa exige un cliente de tipo empresa; los roles internos no llevan cliente."""
    from apps.ventas.models import TipoCliente

    if rol not in Rol.values:
        raise ValidationError("El rol no es válido.")
    if rol == Rol.CLIENTE_EMPRESA:
        if cliente is None:
            raise ValidationError("Un cliente empresa debe estar asociado a un cliente.")
        if cliente.tipo != TipoCliente.EMPRESA:
            raise ValidationError(f"{cliente} no es una empresa: elige un cliente de tipo empresa.")
    elif rol == Rol.CONSUMIDOR:
        if cliente is not None and cliente.tipo != TipoCliente.CONSUMIDOR:
            raise ValidationError(f"{cliente} es una empresa: un consumidor va con un consumidor.")
    elif cliente is not None:
        raise ValidationError("Los roles internos y los operarios no se asocian a un cliente.")


def _exigir_motivo(motivo: str) -> str:
    """Toda acción sobre un usuario queda en la bitácora con su motivo (RNF-10)."""
    motivo = (motivo or "").strip()
    if not motivo:
        raise ValidationError("Indica el motivo: queda en la bitácora.")
    return motivo[:MAX_MOTIVO]


def _proteger_ultimo_dueno(usuario: Usuario) -> None:
    """Impide dejar el sistema sin un dueño activo (nadie podría administrar usuarios).

    Se llama dentro de una transacción: bloquea las filas de los dueños activos según sus
    asignaciones vigentes de Rol.DUENO para que dos cambios simultáneos no los desactiven a la vez.
    """
    if not usuario.asignaciones_rol.filter(rol=Rol.DUENO, revocado_en__isnull=True).exists():
        return
    es_dueno_vigente = Exists(
        AsignacionRol.objects.filter(
            usuario_id=OuterRef("pk"), rol=Rol.DUENO, revocado_en__isnull=True
        )
    )
    duenos = list(
        Usuario.objects.select_for_update()
        .filter(is_active=True)
        .filter(es_dueno_vigente)
        .values_list("pk", flat=True)
    )
    if duenos == [usuario.pk]:
        raise ValidationError("Es el único dueño activo: crea o activa otro dueño antes.")


def _sincronizar_acceso_al_admin(usuario: Usuario) -> None:
    """El dueño consulta el admin de Django (en solo lectura); los demás roles no entran."""
    usuario.is_staff = usuario.is_superuser = usuario.rol == Rol.DUENO


def crear_usuario(
    *, actor: Usuario, correo: str, nombre: str, rol: str, cliente: Any, motivo: str
) -> Usuario:
    """Crea un usuario sin clave utilizable: la crea él mismo con el enlace que recibe (D-22)."""
    _exigir_gestor_usuarios(actor, rol=rol)
    motivo = _exigir_motivo(motivo)
    _validar_rol_y_cliente(rol, cliente)
    correo = (correo or "").strip().lower()
    if Usuario.objects.filter(correo=correo).exists():
        raise ValidationError("Ya existe un usuario con ese correo.")
    with transaction.atomic():
        usuario = Usuario(correo=correo, nombre=nombre.strip(), rol=rol, cliente=cliente)
        _sincronizar_acceso_al_admin(usuario)
        usuario.set_unusable_password()
        usuario.full_clean(exclude=["password"])
        usuario.save()
        registrar(
            actor,
            "crear_usuario",
            usuario,
            motivo=recortar_motivo(f"{motivo} (rol {usuario.get_rol_display()})"),
        )
    return usuario


def modificar_usuario(
    *, actor: Usuario, usuario: Usuario, nombre: str, rol: str, cliente: Any, motivo: str
) -> Usuario:
    """Cambia nombre, rol y cliente. Un cambio de rol queda aparte en la bitácora."""
    _exigir_gestor_usuarios(actor, rol=rol)
    motivo = _exigir_motivo(motivo)
    _validar_rol_y_cliente(rol, cliente)
    if usuario.pk == actor.pk and rol != usuario.rol:
        raise ValidationError("No puedes cambiar tu propio rol.")
    with transaction.atomic():
        usuario = Usuario.objects.select_for_update().get(pk=usuario.pk)
        _exigir_gestor_usuarios(actor, usuario, rol)
        rol_anterior = usuario.rol
        if rol_anterior == Rol.DUENO and rol != Rol.DUENO and usuario.is_active:
            _proteger_ultimo_dueno(usuario)
        if rol_anterior != rol:
            asignaciones = usuario.asignaciones_rol.filter(revocado_en__isnull=True)
            if (rol in ROLES_CLIENTES) != usuario.es_cliente and asignaciones.count() > 1:
                raise ValidationError("Retira los demás roles antes de cambiar el tipo de cuenta.")
            usuario.asignaciones_rol.get_or_create(
                rol=rol, revocado_en=None, defaults={"asignado_por": actor, "motivo": motivo}
            )
            asignaciones.filter(rol=rol_anterior).update(revocado_en=timezone.now())
            usuario.version_sesion += 1
        usuario.nombre, usuario.rol, usuario.cliente = nombre.strip(), rol, cliente
        _sincronizar_acceso_al_admin(usuario)
        usuario.full_clean(exclude=["password"])
        usuario.save()
        if rol_anterior != rol:
            anterior = Rol(rol_anterior).label
            registrar(
                actor,
                "cambiar_rol",
                usuario,
                motivo=recortar_motivo(f"{motivo} ({anterior} a {usuario.get_rol_display()})"),
            )
        else:
            registrar(actor, "modificar_usuario", usuario, motivo=motivo)
    return usuario


def desactivar_usuario(*, actor: Usuario, usuario: Usuario, motivo: str) -> Usuario:
    """Quita el acceso y cierra sus sesiones al instante (CA-22). No borra al usuario."""
    _exigir_gestor_usuarios(actor)
    motivo = _exigir_motivo(motivo)
    if usuario.pk == actor.pk:
        raise ValidationError("No puedes desactivar tu propia cuenta.")
    with transaction.atomic():
        usuario = Usuario.objects.select_for_update().get(pk=usuario.pk)
        _exigir_gestor_usuarios(actor, usuario)
        if not usuario.is_active:
            return usuario
        _proteger_ultimo_dueno(usuario)
        usuario.is_active = False
        usuario.version_sesion += 1
        usuario.save(update_fields=["is_active", "version_sesion"])
        registrar(actor, "desactivar_usuario", usuario, motivo=motivo)
    return usuario


def activar_usuario(*, actor: Usuario, usuario: Usuario, motivo: str) -> Usuario:
    """Devuelve el acceso a un usuario desactivado."""
    _exigir_gestor_usuarios(actor)
    motivo = _exigir_motivo(motivo)
    with transaction.atomic():
        usuario = Usuario.objects.select_for_update().get(pk=usuario.pk)
        _exigir_gestor_usuarios(actor, usuario)
        from apps.privacidad.models import Cierre

        if Cierre.objects.filter(usuario=usuario).exists():
            raise ValidationError(
                "La cuenta fue cerrada por su titular y no se reactiva desde aquí."
            )
        if usuario.is_active:
            return usuario
        usuario.is_active = True
        usuario.save(update_fields=["is_active"])
        registrar(actor, "activar_usuario", usuario, motivo=motivo)
    return usuario


def revocar_sesiones(*, actor: Usuario, usuario: Usuario, motivo: str) -> Usuario:
    """Cierra todas las sesiones abiertas del usuario sin quitarle el acceso (tablet perdida)."""
    _exigir_gestor_usuarios(actor)
    motivo = _exigir_motivo(motivo)
    with transaction.atomic():
        usuario = Usuario.objects.select_for_update().get(pk=usuario.pk)
        _exigir_gestor_usuarios(actor, usuario)
        usuario.version_sesion += 1
        usuario.save(update_fields=["version_sesion"])
        registrar(actor, "revocar_sesiones", usuario, motivo=motivo)
    return usuario


def recortar_motivo(texto: str, maximo: int = MAX_MOTIVO) -> str:
    """Recorta de forma visible un detalle que no cabe en `Bitacora.motivo`."""
    return recortar(texto, maximo)
