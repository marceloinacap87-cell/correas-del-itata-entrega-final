"""Acciones de una cuenta sobre un aviso: leer, archivar, atender y resolver."""

from typing import Any
from uuid import UUID

from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction
from django.utils import timezone

from apps.cuentas.models import Rol, Usuario

from .models import Aviso, EstadoAtencion, Prioridad, Recepcion, Seguimiento
from .resolucion import _puede_resolver


@transaction.atomic
def actuar(
    *,
    usuario: Usuario,
    aviso_id: int,
    accion: str,
    version: int,
    clave: UUID | None = None,
    motivo: str = "",
) -> Aviso:
    # La autorización puede usar DISTINCT/joins externos. Bloquear solo la fila de Aviso,
    # sin esos joins: PostgreSQL no admite FOR UPDATE con DISTINCT ni lados anulables.
    permitidos = Aviso.objects.for_user(usuario).values("pk")
    aviso = Aviso.objects.select_for_update().get(pk=aviso_id, pk__in=permitidos)
    recepcion = Recepcion.objects.for_user(usuario).filter(aviso=aviso).first()
    if recepcion is None and usuario.rol != Rol.DUENO:
        raise PermissionDenied
    if accion in ("leer", "archivar"):
        if version != aviso.version:
            raise ValidationError("El aviso cambió; actualiza la pantalla.")
        if recepcion is None:
            recepcion = Recepcion.objects.create(aviso=aviso, usuario=usuario, rol=usuario.rol)
        recepcion.leida_version = aviso.version
        recepcion.leida_en = timezone.now()
        if accion == "archivar":
            recepcion.archivada_version = aviso.version
        recepcion.save()
        return aviso
    if not usuario.has_perm("notificaciones.atender") or not aviso.requiere_atencion:
        raise PermissionDenied
    motivo = motivo.strip()
    if accion not in ("atender", "resolver") or clave is None or not 10 <= len(motivo) <= 200:
        raise ValidationError("Indica una acción válida y un motivo de 10 a 200 caracteres.")
    previo = Seguimiento.objects.filter(clave=clave).first()
    if previo:
        if (
            previo.aviso_id,
            previo.usuario_id,
            previo.accion,
            previo.motivo,
            previo.version_previa,
        ) != (aviso.pk, usuario.pk, accion, motivo, version):
            raise ValidationError("La clave ya se utilizó en otra acción.")
        return aviso
    if version != aviso.version or aviso.estado == EstadoAtencion.RESUELTO:
        raise ValidationError("El aviso cambió o ya fue resuelto; actualiza la pantalla.")
    if accion == "resolver" and not _puede_resolver(aviso):
        raise ValidationError(
            "El problema continúa abierto en su módulo. Revisa el recurso antes de resolver."
        )
    if (
        accion == "atender"
        and aviso.responsable_id not in (None, usuario.pk)
        and usuario.rol != Rol.DUENO
    ):
        raise ValidationError("Otro responsable ya está atendiendo esta alerta.")
    aviso.estado = EstadoAtencion.ATENCION if accion == "atender" else EstadoAtencion.RESUELTO
    aviso.responsable = usuario
    if accion == "resolver":
        aviso.resuelto_en = timezone.now()
        aviso.prioridad = Prioridad.CONFIRMACION
        aviso.titulo = f"Resuelto: {aviso.titulo}"[:160]
    aviso.version += 1
    aviso.save()
    Seguimiento.objects.create(
        aviso=aviso,
        usuario=usuario,
        clave=clave,
        accion=accion,
        motivo=motivo,
        version_previa=version,
    )
    from apps.cuentas.services import registrar

    registrar(
        usuario,
        "atender_notificacion" if accion == "atender" else "resolver_notificacion",
        aviso,
        motivo,
    )
    return aviso


def _origen(aviso: Aviso) -> Any:
    from django.apps import apps

    if not aviso.origen_modelo or not aviso.origen_id:
        return None
    modelo = apps.get_model(aviso.origen_modelo)
    return modelo.objects.filter(pk=aviso.origen_id).first()
