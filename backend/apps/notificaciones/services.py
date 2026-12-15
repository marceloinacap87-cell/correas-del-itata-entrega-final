"""Publicación durable y distribución local; sin correo ni llamadas externas."""

import logging
from typing import Any

from django.core.exceptions import ValidationError
from django.db import models, transaction
from django.utils import timezone

from apps.cuentas.models import Rol, Usuario

from .atencion import _origen, actuar
from .catalogo import TIPOS
from .destinatarios import _destinatarios
from .mantenimiento import escalar_pendientes, reconciliar_resueltas
from .models import AREAS_POR_ROL, Aviso, EstadoAtencion, EventoNotificacion, Prioridad, Recepcion
from .resolucion import RESOLUTORES, _puede_resolver

# Re-exportaciones: tasks, comandos, eventos y pruebas importan desde este módulo.
__all__ = [
    "REFERENCIAS",
    "RESOLUTORES",
    "_destinatarios",
    "_distribuir",
    "_origen",
    "_puede_resolver",
    "actuar",
    "emitir",
    "escalar_pendientes",
    "procesar_pendientes",
    "procesar_seguro",
    "reconciliar_resueltas",
]

logger = logging.getLogger(__name__)
REFERENCIAS = ("pedido", "lote", "material", "compra", "cuenta")


@transaction.atomic
def emitir(
    *,
    clave: str,
    tipo: str,
    pedido: Any = None,
    lote: Any = None,
    material: Any = None,
    compra: Any = None,
    cuenta: Any = None,
    grupo: str = "",
    origen: Any = None,
    prioridad: str = "",
    resuelto: bool = False,
    despertar: bool = True,
) -> EventoNotificacion:
    """La clave identifica un hecho, no un intento de entrega ni un texto libre."""
    if tipo not in TIPOS or not clave or len(clave) > 160:
        raise ValidationError("El tipo o la clave del evento no es válido.")
    if prioridad and prioridad not in Prioridad.values:
        raise ValidationError("Prioridad no válida.")
    referencias = dict(zip(REFERENCIAS, (pedido, lote, material, compra, cuenta), strict=True))
    ids = {nombre + "_id": obj.pk if obj else None for nombre, obj in referencias.items()}
    if not any(ids.values()):
        raise ValidationError("El evento necesita una referencia de negocio.")
    identidad = ":".join(str(v or 0) for v in ids.values())
    grupo = grupo or f"{tipo}:{identidad}"
    if len(grupo) > 160:
        raise ValidationError("La clave del grupo es demasiado larga.")
    datos = {
        "tipo": tipo,
        "grupo": grupo,
        **ids,
        "origen_modelo": origen._meta.label_lower if origen else "",
        "origen_id": origen.pk if origen else None,
        "prioridad": prioridad or TIPOS[tipo].prioridad,
        "resuelto": resuelto,
    }
    existente = EventoNotificacion.objects.filter(clave=clave).first()
    if existente:
        if {k: v for k, v in existente.datos.items() if k != "destinatarios"} != datos:
            raise ValidationError("Esta clave ya corresponde a otro evento.")
        return existente
    datos["destinatarios"] = _destinatarios(datos)
    evento, creado = EventoNotificacion.objects.get_or_create(
        clave=clave, defaults={"datos": datos}
    )
    if not creado and {k: v for k, v in evento.datos.items() if k != "destinatarios"} != {
        k: v for k, v in datos.items() if k != "destinatarios"
    }:
        raise ValidationError("Esta clave ya corresponde a otro evento.")
    if creado and despertar:
        transaction.on_commit(procesar_seguro)
    return evento


def procesar_seguro() -> None:
    try:
        procesar_pendientes(limite=50)
        reconciliar_resueltas()
        procesar_pendientes(limite=50)
    except Exception as error:  # El hecho ya se confirmó; permanece durable para reintentar.
        logger.error("Notificaciones pendientes: %s", type(error).__name__)


def procesar_pendientes(*, limite: int = 100) -> int:
    ids = list(
        EventoNotificacion.objects.filter(procesado_en=None)
        .order_by("pk")
        .values_list("pk", flat=True)[:limite]
    )
    total = 0
    for pk in ids:
        try:
            with transaction.atomic():
                evento = EventoNotificacion.objects.select_for_update().get(pk=pk)
                if evento.procesado_en:
                    continue
                _distribuir(evento)
                total += 1
        except Exception as error:
            EventoNotificacion.objects.filter(pk=pk, procesado_en=None).update(
                intentos=models.F("intentos") + 1, error=type(error).__name__[:80]
            )
            logger.error("Evento de notificación %s pendiente: %s", pk, type(error).__name__)
    return total


def _distribuir(evento: EventoNotificacion) -> None:
    datos = evento.datos
    definicion = TIPOS[datos["tipo"]]
    campos = {
        "tipo": datos["tipo"],
        "titulo": definicion.titulo,
        "texto": definicion.texto,
        "area": definicion.area,
        "prioridad": datos["prioridad"],
        "solo_interno": definicion.interna,
        "requiere_atencion": definicion.atencion,
        "origen_modelo": datos["origen_modelo"],
        "origen_id": datos["origen_id"],
        **{nombre + "_id": datos[nombre + "_id"] for nombre in REFERENCIAS},
    }
    aviso, creado = Aviso.objects.get_or_create(grupo=datos["grupo"], defaults=campos)
    aviso = Aviso.objects.select_for_update().get(pk=aviso.pk)
    if evento.pk <= aviso.ultimo_evento_id:
        # Un emisor pudo confirmar su transacción después de otro con secuencia mayor.
        # Conservar el hecho en el historial sin volver atrás el estado ya publicado.
        evento.aviso = aviso
        evento.procesado_en = timezone.now()
        evento.save(update_fields=["aviso", "procesado_en"])
        return
    resuelve = datos["tipo"] == "material_resuelto" or datos.get("resuelto", False)
    # Si la alerta fue reabierta mientras esperaba distribución, no cerrar el caso nuevo.
    if resuelve and aviso.material_id:
        from apps.compras.models import AlertaAbastecimiento

        if AlertaAbastecimiento.objects.filter(
            material_id=aviso.material_id, cerrada_en=None
        ).exists():
            evento.procesado_en = timezone.now()
            evento.save(update_fields=["procesado_en"])
            return
    if datos.get("resuelto") and not _puede_resolver(aviso):
        evento.procesado_en = timezone.now()
        evento.save(update_fields=["procesado_en"])
        return
    if not creado:
        if aviso.estado == EstadoAtencion.RESUELTO and definicion.atencion:
            aviso.episodio += 1
            aviso.estado = EstadoAtencion.ABIERTO
            aviso.responsable = None
            aviso.resuelto_en = None
            aviso.episodio_iniciado_en = evento.ocurrido_en
        aviso.version += 1
        for nombre, valor in campos.items():
            setattr(aviso, nombre, valor)
    if resuelve:
        aviso.estado = EstadoAtencion.RESUELTO
        aviso.resuelto_en = timezone.now()
        aviso.prioridad = Prioridad.CONFIRMACION
        aviso.texto = "El control del módulo confirmó la resolución de este episodio."
        aviso.titulo = f"Resuelto: {aviso.titulo}"[:160]
    if creado:
        aviso.episodio_iniciado_en = evento.ocurrido_en
    aviso.ultimo_evento_id = evento.pk
    aviso.save()
    for destino in datos["destinatarios"]:
        rol_destino = destino["rol"]
        usuario = Usuario.objects.filter(pk=destino["id"], is_active=True).first()
        if usuario is None:
            continue
        if usuario.rol == rol_destino:
            autorizado = Aviso.objects.for_user(usuario).filter(pk=aviso.pk).exists()
        else:
            # Cuenta multi-rol operando bajo otro perfil: crea recepción para el rol asignado
            # vigente (CA-108.4); al cambiar a ese rol activo, for_user revalida el acceso.
            tiene_rol = usuario.asignaciones_rol.filter(
                rol=rol_destino, revocado_en__isnull=True
            ).exists()
            autorizado = tiene_rol and (
                rol_destino == Rol.DUENO or aviso.area in AREAS_POR_ROL.get(rol_destino, ())
            )
        if autorizado:
            Recepcion.objects.get_or_create(aviso=aviso, usuario=usuario, rol=rol_destino)
    evento.aviso = aviso
    evento.procesado_en = timezone.now()
    evento.intentos += 1
    evento.error = ""
    evento.save(update_fields=["aviso", "procesado_en", "intentos", "error"])
