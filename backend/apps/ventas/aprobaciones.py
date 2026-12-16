"""Aprobación de una fecha evaluada y liberación de la propuesta (HU-11)."""

from datetime import date, datetime

from django.conf import settings
from django.core.exceptions import PermissionDenied, ValidationError
from django.core.mail import get_connection, send_mail
from django.db import transaction
from django.urls import reverse
from django.utils import timezone

from apps.cuentas.models import Usuario
from apps.cuentas.services import MAX_MOTIVO, registrar
from apps.inventario.models import ResultadoRevision
from apps.inventario.reservas import liberar_materiales, reservar_materiales
from apps.inventario.revisiones import revision_vigente, sigue_vigente
from apps.notificaciones.services import emitir
from apps.planificacion.services import calendario_desde
from motores.capacidad import SinCapacidadError, sumar_habiles

from .credito import revisar_credito
from .models import Canal, Cliente, EstadoPedido, Pedido

PLAZO_PROPUESTA_HABILES = 3


def _bloquear_pedido(usuario: Usuario, numero: int) -> Pedido:
    if not usuario.has_perm("ventas.aprobar_pedido"):
        raise PermissionDenied
    return Pedido.objects.for_user(usuario).select_for_update().get(numero=numero)


def _enviar_propuesta(pedido: Pedido) -> None:
    comprador = pedido.creado_por
    destino = (
        comprador.correo
        if comprador and comprador.cliente_id == pedido.cliente_id
        else pedido.cliente.correo_contacto
    )
    if not destino:
        return
    destinatarios = (
        list(settings.DEFENSA_DESTINATARIOS_CORREO)
        if destino.lower().endswith(".test")
        and getattr(settings, "DEFENSA_DESTINATARIOS_CORREO", ())
        else [destino]
    )
    origen = getattr(settings, "DEFENSA_ORIGEN", f"https://{settings.DOMINIO_SITIO}")
    enlace = origen + reverse("portal:solicitud", args=[pedido.numero])
    vence = timezone.localtime(pedido.vence_propuesta)
    send_mail(
        f"{settings.NOMBRE_SITIO}: propuesta de entrega para el pedido N° {pedido.numero}",
        f"Fecha de entrega propuesta: {pedido.fecha_comprometida:%d-%m-%Y}.\n"
        f"Puedes aceptarla hasta el {vence:%d-%m-%Y a las %H:%M} (hora de Chile).\n\n"
        f"Entra al portal para revisar, aceptar o rechazar la propuesta: {enlace}",
        None,
        destinatarios,
        connection=get_connection(getattr(settings, "EMAIL_BACKEND_PROPUESTAS", None)),
    )


def aprobar_pedido(
    *,
    usuario: Usuario,
    numero: int,
    fecha: date,
    motivo: str = "",
    autoriza_credito: bool = False,
    sin_visto_bueno: bool = False,
) -> None:
    revision_vencida = False
    with transaction.atomic():
        pedido = _bloquear_pedido(usuario, numero)
        if pedido.estado == EstadoPedido.APROBADO and pedido.fecha_comprometida == fecha:
            return
        if pedido.estado != EstadoPedido.EVALUADO or pedido.fecha_sugerida is None:
            raise ValidationError("El pedido debe tener una evaluación antes de aprobarse.")
        if fecha < timezone.localdate():
            raise ValidationError("La fecha de entrega debe ser hoy o posterior.")
        motivo = motivo.strip()
        if fecha != pedido.fecha_sugerida and not motivo:
            raise ValidationError("Indica el motivo del cambio de fecha.")
        aprobo_sin_visto_bueno = False
        if pedido.canal != Canal.TIENDA:
            revision = revision_vigente(pedido)
            if revision is not None and revision.resultado == ResultadoRevision.VISTO_BUENO:
                if not sigue_vigente(revision):
                    revision.invalidada_en = timezone.now()
                    revision.save(update_fields=["invalidada_en"])
                    emitir(
                        clave=f"revision-invalidada:{revision.pk}",
                        tipo="materiales_por_revisar",
                        origen=pedido,
                        pedido=pedido,
                    )
                    revision_vencida = True
            elif sin_visto_bueno:
                if not motivo:
                    raise ValidationError(
                        "Indica el motivo para aprobar el pedido sin el visto bueno de Bodega."
                    )
                aprobo_sin_visto_bueno = True
            else:
                raise ValidationError(
                    "El pedido requiere el visto bueno de Bodega "
                    "o una excepción del dueño con motivo."
                )
        if not revision_vencida:
            pedido.cliente = Cliente.objects.select_for_update().get(pk=pedido.cliente_id)
            credito = revisar_credito(pedido)
            if credito is not None and credito.excede and not (autoriza_credito and motivo):
                raise ValidationError(
                    "El pedido supera el cupo. Autoriza el exceso e indica el motivo."
                )
            ahora = timezone.localtime()
            try:
                dia_vence = sumar_habiles(
                    ahora.date(), PLAZO_PROPUESTA_HABILES, calendario_desde(ahora.date())
                )
            except SinCapacidadError as error:
                raise ValidationError(
                    "El calendario no permite calcular la vigencia de la propuesta."
                ) from error
            reservar_materiales(pedido)
            pedido.estado = EstadoPedido.APROBADO
            pedido.fecha_comprometida = fecha
            pedido.aprobado_por = usuario
            pedido.vence_propuesta = datetime.combine(dia_vence, ahora.time(), tzinfo=ahora.tzinfo)
            pedido.save(
                update_fields=["estado", "fecha_comprometida", "aprobado_por", "vence_propuesta"]
            )
            if credito is not None and credito.excede:
                registrar(usuario, "autorizar_exceso_credito", pedido, motivo[:MAX_MOTIVO])
            registrar(
                usuario, "aprobar_pedido", pedido, f"Fecha {fecha:%d-%m-%Y}. {motivo}"[:MAX_MOTIVO]
            )
            if pedido.canal == Canal.PORTAL:
                transaction.on_commit(lambda: _enviar_propuesta(pedido), robust=True)
            if aprobo_sin_visto_bueno:
                registrar(usuario, "aprobar_sin_visto_bueno", pedido, motivo[:MAX_MOTIVO])
    if revision_vencida:
        raise ValidationError(
            "Stock insuficiente desde el visto bueno de Bodega: "
            "se avisó a Bodega y se requiere un nuevo visto bueno."
        )


@transaction.atomic
def cerrar_propuesta(*, usuario: Usuario, numero: int, motivo: str, estado: str) -> None:
    pedido = _bloquear_pedido(usuario, numero)
    if estado not in (EstadoPedido.CANCELADO, EstadoPedido.RECHAZADO):
        raise ValidationError("El cierre de la propuesta no es válido.")
    if pedido.estado == estado:
        return
    if pedido.estado != EstadoPedido.APROBADO:
        raise ValidationError("Solo se puede cerrar una propuesta aprobada.")
    motivo = motivo.strip()
    if not motivo:
        raise ValidationError("Indica el motivo del cierre de la propuesta.")
    _cerrar_propuesta(pedido, usuario, estado, "cerrar_propuesta", motivo)


def _cerrar_propuesta(
    pedido: Pedido, usuario: Usuario, estado: str, accion: str, motivo: str
) -> None:
    liberar_materiales(pedido)
    pedido.estado = estado
    pedido.save(update_fields=["estado"])
    registrar(usuario, accion, pedido, motivo[:MAX_MOTIVO])


@transaction.atomic
def rechazar_propuesta(*, usuario: Usuario, numero: int) -> None:
    if not usuario.has_perm("ventas.ver_mis_pedidos"):
        raise PermissionDenied
    pedido = (
        Pedido.objects.for_user(usuario).select_for_update().get(numero=numero, canal=Canal.PORTAL)
    )
    if (
        pedido.estado != EstadoPedido.APROBADO
        or pedido.vence_propuesta is None
        or pedido.vence_propuesta <= timezone.now()
    ):
        raise ValidationError("Solo puedes rechazar una propuesta de entrega vigente.")
    _cerrar_propuesta(
        pedido,
        usuario,
        EstadoPedido.RECHAZADO,
        "rechazar_propuesta",
        "El cliente rechazó la fecha de entrega propuesta.",
    )


@transaction.atomic
def confirmar_propuesta(*, usuario: Usuario, numero: int) -> None:
    interna = usuario.has_perm("ventas.aprobar_pedido")
    if interna:
        pedido = _bloquear_pedido(usuario, numero)
    elif usuario.has_perm("ventas.ver_mis_pedidos"):
        pedido = (
            Pedido.objects.for_user(usuario)
            .select_for_update()
            .get(numero=numero, canal=Canal.PORTAL)
        )
    else:
        raise PermissionDenied
    if pedido.estado == EstadoPedido.CONFIRMADO:
        return
    if pedido.estado != EstadoPedido.APROBADO:
        raise ValidationError("Solo se puede confirmar una propuesta aprobada.")
    if not interna and pedido.vence_propuesta is None:
        raise ValidationError("La propuesta no tiene un plazo de aceptación vigente.")
    if pedido.vence_propuesta and pedido.vence_propuesta <= timezone.now():
        raise ValidationError("El plazo para confirmar esta propuesta ya venció.")
    pedido.estado = EstadoPedido.CONFIRMADO
    pedido.save(update_fields=["estado"])
    registrar(usuario, "confirmar_propuesta", pedido, "Aceptación del cliente registrada.")


@transaction.atomic
def vencer_propuesta(*, pedido_id: int, ahora: datetime) -> bool:
    pedido = (
        Pedido.objects.select_for_update()
        .filter(
            pk=pedido_id,
            estado=EstadoPedido.APROBADO,
            vence_propuesta__lte=ahora,
            aprobado_por__isnull=False,
        )
        .first()
    )
    if pedido is None or pedido.aprobado_por is None:
        return False
    liberar_materiales(pedido)
    pedido.estado = EstadoPedido.RECHAZADO
    pedido.save(update_fields=["estado"])
    # Lo cierra la tarea periódica, no una persona: el autor queda vacío, como en la tienda.
    registrar(
        None,
        "vencer_propuesta",
        pedido,
        "Cierre automático por falta de respuesta. Se liberaron las reservas vigentes.",
    )
    return True
