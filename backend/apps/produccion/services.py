"""División por línea y generación atómica de una orden de trabajo."""

from dataclasses import dataclass
from uuid import UUID

from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction

from apps.catalogo.models import LineaLista
from apps.cuentas.models import Rol, Usuario
from apps.cuentas.services import MAX_MOTIVO, registrar
from apps.inventario.models import EstadoReserva
from apps.inventario.reservas import reservas_con_faltante
from apps.planificacion.models import Estacion, ParametrosPlanificacion
from apps.ventas.models import EstadoPedido, LineaPedido, OrigenAtencion, Pedido
from apps.ventas.services import siguiente_numero
from motores.promesa import MAX_LOTES

from .models import Lote, OrdenTrabajo


@dataclass(frozen=True)
class LotePropuesto:
    linea: LineaPedido
    cantidad: int


def limite_lote() -> int:
    fila = ParametrosPlanificacion.objects.filter(pk=1).first()
    return fila.lote_max if fila is not None else ParametrosPlanificacion().lote_max


def proponer_lotes(pedido: Pedido, maximo: int) -> list[LotePropuesto]:
    if pedido.origen_atencion == OrigenAtencion.STOCK_PT:
        raise ValidationError(
            "Los pedidos atendidos desde stock de productos terminados no generan orden de trabajo."
        )
    if pedido.estado != EstadoPedido.CONFIRMADO:
        raise ValidationError("El cliente debe aceptar la propuesta antes de generar la orden.")
    if not 1 <= maximo <= limite_lote():
        raise ValidationError("El tamaño del lote debe estar dentro del límite de planificación.")
    resultado: list[LotePropuesto] = []
    for linea in pedido.lineas.select_related("variante__producto").order_by("pk"):
        pendientes = linea.cantidad - linea.cantidad_entregada
        completos, resto = divmod(pendientes, maximo)
        if len(resultado) + completos + bool(resto) > MAX_LOTES:
            raise ValidationError("La orden supera el máximo de lotes permitido.")
        resultado.extend(LotePropuesto(linea, maximo) for _ in range(completos))
        if resto:
            resultado.append(LotePropuesto(linea, resto))
    if not resultado:
        raise ValidationError("El pedido no tiene correas pendientes.")
    return resultado


def _primera_activa() -> Estacion | None:
    return Estacion.objects.select_for_update().filter(activa=True).order_by("orden").first()


def estacion_de_corte() -> Estacion | None:
    """Bloquea la primera estación activa para que no se desactive mientras se asigna (M4).

    En PostgreSQL, si otra transacción desactiva la estación mientras se espera el bloqueo,
    la fila se reevalúa y la consulta con LIMIT 1 puede volver vacía aunque exista otra
    activa: se reintenta una vez antes de rechazar. Si el taller aún no tiene ninguna
    estación configurada, la orden queda sin estación de corte y el primer avance la fija
    (comportamiento previo de `liquidar_corte`).
    """
    estacion = _primera_activa() or _primera_activa()
    if estacion is None and Estacion.objects.exists():
        raise ValidationError(
            "No hay estaciones activas para asignar el corte. Activa una estación en "
            "planificación antes de generar la orden."
        )
    return estacion


def tiene_reserva_incompleta(pedido: Pedido) -> bool:
    """Indica si el pedido carece de reserva completa de materiales (HU-105, CA-105.3)."""
    if reservas_con_faltante(pedido):
        return True
    if pedido.reservas.filter(estado=EstadoReserva.VIGENTE).exists():
        return False
    if pedido.reservas.exists():
        return True
    return LineaLista.objects.filter(
        lista__activa=True,
        lista__variante_id__in=pedido.lineas.values("variante_id"),
    ).exists()


@transaction.atomic
def generar_orden(
    *,
    usuario: Usuario,
    numero_pedido: int,
    maximo: int,
    clave: UUID,
    sin_reserva_completa: bool = False,
    motivo: str = "",
) -> OrdenTrabajo:
    if not usuario.has_perm("produccion.generar_orden"):
        raise PermissionDenied
    pedido = Pedido.objects.for_user(usuario).select_for_update().get(numero=numero_pedido)
    con_clave = OrdenTrabajo.objects.filter(clave_operacion=clave).first()
    if con_clave is not None and con_clave.pedido_id != pedido.pk:
        raise ValidationError("La clave de operación ya pertenece a otro pedido.")
    existente = OrdenTrabajo.objects.filter(pedido=pedido).first()
    if existente is not None:
        return existente
    propuesta = proponer_lotes(pedido, maximo)
    incompleta = tiene_reserva_incompleta(pedido)
    motivo_limpio = (motivo or "").strip()
    if incompleta:
        if not sin_reserva_completa:
            raise ValidationError(
                "El pedido no tiene la reserva de materiales completa. "
                "Solo el dueño puede autorizar una excepción con motivo."
            )
        if getattr(usuario, "rol", None) != Rol.DUENO:
            raise PermissionDenied(
                "Solo el dueño puede generar una orden de trabajo sin reserva completa."
            )
        if not motivo_limpio:
            raise ValidationError(
                "Indica el motivo para generar la orden de trabajo sin reserva completa."
            )
    numero = siguiente_numero("orden_trabajo")
    if OrdenTrabajo.objects.filter(clave_operacion=clave).exists():
        raise ValidationError("La clave de operación ya pertenece a otro pedido.")
    orden = OrdenTrabajo.objects.create(
        pedido=pedido,
        numero=numero,
        clave_operacion=clave,
        creada_por=usuario,
        estacion_corte=estacion_de_corte(),
    )
    Lote.objects.bulk_create(
        Lote(orden=orden, linea_pedido=lote.linea, cantidad=lote.cantidad, posicion=posicion)
        for posicion, lote in enumerate(propuesta, start=1)
    )
    if pedido.estado == EstadoPedido.CONFIRMADO:
        pedido.estado = EstadoPedido.EN_PRODUCCION
        pedido.save(update_fields=["estado"])
    registrar(
        usuario, "generar_orden_trabajo", orden, f"Pedido {pedido.numero}. Lotes: {len(propuesta)}."
    )
    if incompleta and sin_reserva_completa:
        registrar(
            usuario,
            "generar_orden_sin_reserva",
            orden,
            f"Pedido {pedido.numero}. {motivo_limpio}"[:MAX_MOTIVO],
        )
    return orden
