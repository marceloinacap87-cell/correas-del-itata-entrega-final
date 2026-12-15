"""Pagos de Webpay que quedaron para conciliar a mano: consulta y cierre de la revisión."""

from typing import Any

from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction
from django.db.models import Exists, OuterRef, Q, QuerySet
from django.utils import timezone

from apps.cuentas.models import MAX_MOTIVO, Usuario
from apps.cuentas.services import registrar
from apps.inventario.models import Reserva
from apps.ventas.models import EstadoPedido, Pedido

from .models import EncargoTienda

# Un encargo en revisión deja su pedido pendiente de pago o cancelado. Si alguien ya lo
# reactivó (confirmado, en producción, etc.) o lo rechazó, se considera resuelto.
ESTADOS_POR_CONCILIAR = (EstadoPedido.PENDIENTE_PAGO, EstadoPedido.CANCELADO)


def pedidos_por_conciliar[Consulta: QuerySet[Any]](pedidos: Consulta) -> Consulta:
    """Filtra los pedidos con un encargo de tienda en revisión y aún sin resolver.

    Conserva el tipo del queryset recibido (con anotaciones o el de `for_user`).
    """
    return pedidos.filter(
        pk__in=Pedido.objects.filter(
            pagos__encargo_tienda__requiere_revision=True,
            pagos__encargo_tienda__conciliado_en__isnull=True,
            estado__in=ESTADOS_POR_CONCILIAR,
        ).values("pk")
    )


# Un pedido pagado sin material sigue en el aviso mientras no se despache ni se cancele.
ESTADOS_SIN_MATERIAL = (
    EstadoPedido.CONFIRMADO,
    EstadoPedido.EN_PRODUCCION,
    EstadoPedido.PARCIALMENTE_DESPACHADO,
)


def pedidos_sin_material[Consulta: QuerySet[Any]](pedidos: Consulta) -> Consulta:
    """Pedidos de tienda pagados cuyo material no alcanzó al autorizar y siguen sin resolver.

    Se resuelve cuando la reserva ya no tiene faltante sin conciliar (llegó la compra o un
    ajuste) o el pedido salió de los estados activos. Sin ninguna reserva (la receta falló al
    pagar), sigue en el aviso.
    """
    con_faltante = Reserva.objects.filter(pedido=OuterRef("pk"), conciliada_en__isnull=True).filter(
        Q(descontada__gt=0) | Q(sin_cubrir__gt=0)
    )
    sin_reserva = ~Exists(Reserva.objects.filter(pedido=OuterRef("pk")))
    return pedidos.filter(
        pk__in=Pedido.objects.filter(
            pagos__encargo_tienda__sin_material=True, estado__in=ESTADOS_SIN_MATERIAL
        )
        .filter(Exists(con_faltante) | sin_reserva)
        .values("pk")
    )


def puede_conciliar(usuario: Any) -> bool:
    """Dueño y administración: quienes ven la bandeja y los importes."""
    return bool(usuario.has_perm("ventas.gestionar_cobranza"))


@transaction.atomic
def marcar_conciliado(*, usuario: Usuario, numero: int, motivo: str) -> EncargoTienda:
    """Cierra a mano la revisión de un pago de Webpay, con motivo y bitácora.

    Solo deja constancia de que alguien verificó el pago en Webpay (por ejemplo, que se
    reembolsó o que nunca se cobró): no reactiva el pedido, no reserva ni mueve dinero.
    Repetir la acción sobre un encargo ya conciliado no cambia nada.
    """
    if not puede_conciliar(usuario):
        raise PermissionDenied
    pedido = Pedido.objects.for_user(usuario).select_for_update().filter(numero=numero).first()
    if pedido is None or not usuario.has_perm("ventas.ver_pedido", pedido):
        raise Pedido.DoesNotExist
    encargo = (
        EncargoTienda.objects.select_for_update(of=("self",))
        .select_related("pago")
        # Un pedido puede tener más de un encargo: se cierra el que está en revisión.
        .filter(pago__pedido=pedido, requiere_revision=True, conciliado_en__isnull=True)
        .order_by("pk")
        .first()
    )
    if encargo is None:
        # Repetir la acción sobre un pago ya conciliado no cambia nada.
        conciliado = (
            EncargoTienda.objects.filter(
                pago__pedido=pedido, requiere_revision=True, conciliado_en__isnull=False
            )
            .order_by("pk")
            .first()
        )
        if conciliado is not None:
            return conciliado
        raise ValidationError("Este pedido no tiene un pago de Webpay en revisión.")
    motivo = motivo.strip()
    if not 1 <= len(motivo) <= MAX_MOTIVO:
        raise ValidationError(
            f"Indica el motivo de la conciliación (hasta {MAX_MOTIVO} caracteres)."
        )
    encargo.conciliado_en = timezone.now()
    encargo.conciliado_por = usuario
    encargo.conciliacion_motivo = motivo
    encargo.save(update_fields=["conciliado_en", "conciliado_por", "conciliacion_motivo"])
    registrar(usuario, "conciliar_pago_webpay", encargo.pago, motivo)
    return encargo
