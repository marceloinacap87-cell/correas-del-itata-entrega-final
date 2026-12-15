"""Registro de movimientos y aprobación de ajustes (HU-10, RN-02, RN-06)."""

from decimal import Decimal
from uuid import NAMESPACE_URL, UUID, uuid4, uuid5

from django.core.exceptions import PermissionDenied, ValidationError
from django.core.validators import DecimalValidator
from django.db import transaction
from django.utils import timezone

from apps.catalogo.models import Material
from apps.compras.alertas import alertar_faltante_reserva
from apps.cuentas.models import Usuario
from apps.cuentas.services import registrar

from .disponible import cortado_sin_existencia, disponible_real, para_mostrar
from .models import ConteoFisico, MovimientoInventario, TipoMovimiento
from .reservas import (
    conciliar_faltantes,
    descontar_reserva_por_merma,
    descontar_reservas_por_conteo,
)

MAX_STOCK = Decimal("9999999999.99")


def validar_saldo(material: Material, cantidad: Decimal) -> Decimal:
    saldo = material.stock_fisico + cantidad
    if saldo < material.stock_reservado:
        raise ValidationError("El movimiento supera el stock disponible y afectaría las reservas.")
    if saldo > MAX_STOCK:
        raise ValidationError("El saldo resultante supera el máximo permitido.")
    return saldo


def _aplicar(material: Material, movimiento: MovimientoInventario) -> None:
    material.stock_fisico = validar_saldo(material, movimiento.cantidad)
    material.save(update_fields=["stock_fisico"])


@transaction.atomic
def registrar_movimiento(
    *,
    usuario: Usuario,
    material_id: int,
    tipo: str,
    cantidad: Decimal,
    clave: UUID,
    motivo: str = "",
    referencia: str = "",
) -> MovimientoInventario:
    """Recibe cantidades con signo. Solo el dueño aplica ajustes."""
    if not usuario.has_perm("inventario.registrar_movimiento"):
        raise PermissionDenied
    return _registrar_movimiento(
        usuario=usuario,
        material_id=material_id,
        tipo=tipo,
        cantidad=cantidad,
        clave=clave,
        motivo=motivo,
        referencia=referencia,
        validar_disponible_real=True,
    )


@transaction.atomic
def registrar_merma_taller(
    *,
    usuario: Usuario,
    material_id: int,
    cantidad: Decimal,
    defecto_id: int,
    motivo: str,
    clave_defecto: UUID | None = None,
    pedido_id: int | None = None,
) -> MovimientoInventario:
    """Entrada acotada al flujo de defectos, con autorización por estación en producción.

    M5: la merma real siempre se registra. Si el físico quedaría bajo lo reservado, la
    diferencia se descuenta de la reserva vigente del mismo material y del pedido del lote
    (`pedido_id`), queda como faltante visible y abre una alerta de compra. Si ni así alcanza,
    porque tocaría reservas de otros pedidos, se rechaza. La clave del movimiento deriva de la
    clave del defecto, así un reintento no descuenta dos veces.
    """
    if not usuario.has_perm("produccion.registrar_avance"):
        raise PermissionDenied
    if not cantidad.is_finite() or cantidad <= 0:
        raise ValidationError("La merma debe ser una cantidad positiva.")
    DecimalValidator(12, 2)(cantidad)
    clave = uuid5(NAMESPACE_URL, f"merma-defecto:{clave_defecto}") if clave_defecto else uuid4()
    material = Material.objects.select_for_update().get(pk=material_id)
    descuento = None
    if not MovimientoInventario.objects.filter(clave_operacion=clave).exists():
        descuento = descontar_reserva_por_merma(material, pedido_id, cantidad)
    movimiento = _registrar_movimiento(
        usuario=usuario,
        material_id=material_id,
        tipo=TipoMovimiento.MERMA,
        cantidad=-cantidad,
        clave=clave,
        motivo=motivo,
        referencia=f"Defecto {defecto_id}",
    )
    if descuento is not None:
        reserva, descontado = descuento
        registrar(
            usuario,
            "descontar_reserva_merma",
            reserva,
            f"{material.codigo} · pedido {reserva.pedido_id} · descontado {descontado} · "
            f"faltante {reserva.faltante} · defecto {defecto_id}",
        )
        material.refresh_from_db(fields=["stock_fisico", "stock_reservado"])
        alertar_faltante_reserva(material)
    return movimiento


def _registrar_movimiento(
    *,
    usuario: Usuario,
    material_id: int,
    tipo: str,
    cantidad: Decimal,
    clave: UUID,
    motivo: str,
    referencia: str,
    validar_disponible_real: bool = False,
) -> MovimientoInventario:
    if not cantidad.is_finite():
        raise ValidationError("Ingresa una cantidad finita.")
    DecimalValidator(12, 2)(cantidad)
    material = Material.objects.select_for_update().get(pk=material_id)
    motivo = motivo.strip()
    referencia = referencia.strip()
    ajuste = tipo == TipoMovimiento.AJUSTE
    if tipo not in TipoMovimiento.values or not cantidad:
        raise ValidationError("Indica un tipo de movimiento y una cantidad distinta de cero.")
    if not ajuste and (tipo == TipoMovimiento.ENTRADA) != (cantidad > 0):
        raise ValidationError("Las entradas son positivas y los consumos y mermas son negativos.")
    if ajuste and not motivo:
        raise ValidationError("Indica el motivo del ajuste.")
    if len(motivo) > 200 or len(referencia) > 60:
        raise ValidationError("El motivo o la referencia supera el largo permitido.")
    aplicar = not ajuste or usuario.has_perm("inventario.aprobar_ajuste")
    if (
        validar_disponible_real
        and tipo in (TipoMovimiento.CONSUMO, TipoMovimiento.MERMA)
        and not MovimientoInventario.objects.filter(clave_operacion=clave).exists()
    ):
        # Un consumo o una merma manual no puede tomar lo que ya se cortó sin existencia: el
        # disponible real descuenta ese corte aunque el físico registrado aún lo incluya.
        # Las mermas de taller (M5) siguen su propia regla en `registrar_merma_taller`.
        real = disponible_real(material)
        if -cantidad > real:
            raise ValidationError(
                f"El movimiento supera el stock disponible real de {material.codigo} "
                f"({para_mostrar(real)}) y afectaría las reservas o lo ya cortado sin "
                "existencia registrada."
            )
    movimiento, creado = MovimientoInventario.objects.get_or_create(
        clave_operacion=clave,
        defaults={
            "material": material,
            "usuario": usuario,
            "tipo": tipo,
            "cantidad": cantidad,
            "motivo": motivo,
            "referencia": referencia,
            "aplicado_en": timezone.now() if aplicar else None,
            "aprobado_por": usuario if ajuste and aplicar else None,
        },
    )
    if not creado:
        if (
            movimiento.usuario_id != usuario.pk
            or movimiento.material_id != material_id
            or (movimiento.tipo, movimiento.cantidad, movimiento.motivo, movimiento.referencia)
            != (tipo, cantidad, motivo, referencia)
        ):
            raise ValidationError("Esta operación ya se usó. Abre un formulario nuevo.")
        return movimiento
    if aplicar:
        _aplicar(material, movimiento)
    registrar(usuario, "registrar_movimiento" if aplicar else "proponer_ajuste", movimiento, motivo)
    if ajuste and aplicar and cantidad > 0:
        # Un ajuste positivo concilia solo hasta su cantidad; uno negativo no concilia.
        conciliar_faltantes(
            material,
            usuario,
            f"Ajuste {movimiento.pk}",
            origen=f"ajuste:{movimiento.pk}",
            entrada=cantidad,
        )
    return movimiento


@transaction.atomic
def aprobar_ajuste(*, usuario: Usuario, movimiento_id: int) -> None:
    if not usuario.has_perm("inventario.aprobar_ajuste"):
        raise PermissionDenied
    movimiento = MovimientoInventario.objects.select_for_update().get(
        pk=movimiento_id, tipo=TipoMovimiento.AJUSTE
    )
    if movimiento.aplicado_en is not None:
        return
    material = Material.objects.select_for_update().get(pk=movimiento.material_id)
    conteo = getattr(movimiento, "conteo_fisico", None)
    if conteo is not None and material.stock_fisico != conteo.registrado:
        raise ValidationError("El stock cambió desde el conteo. Registra un nuevo conteo.")
    if conteo is not None and conteo.cortado_sin_existencia != cortado_sin_existencia(
        [material.pk]
    ).get(material.pk, Decimal(0)):
        raise ValidationError(
            "Desde el conteo se registraron cortes sin existencia o se conciliaron otros. "
            "Registra un nuevo conteo."
        )
    if conteo is not None:
        # Faltante al otro pedido: el conteo se aprueba aunque deje el físico bajo lo
        # reservado; la diferencia sale de las reservas vigentes, de la más reciente a la más
        # antigua, y queda como faltante visible con su alerta de compra.
        descontar_reservas_por_conteo(
            material,
            material.stock_reservado - material.stock_fisico - movimiento.cantidad,
            usuario,
            f"Conteo {conteo.pk}",
        )
    _aplicar(material, movimiento)
    movimiento.aplicado_en = timezone.now()
    movimiento.aprobado_por = usuario
    movimiento.save(update_fields=["aplicado_en", "aprobado_por"])
    registrar(usuario, "aprobar_ajuste", movimiento, movimiento.motivo)
    # El ajuste de un conteo deja el físico igual a lo contado: concilia lo cortado sin
    # existencia y, si la diferencia es positiva, hasta esa cantidad de cortes pendientes. Un
    # ajuste directo concilia solo si es positivo y hasta su cantidad.
    if conteo is not None:
        conciliar_faltantes(
            material,
            usuario,
            f"Ajuste {movimiento.pk}",
            origen=f"conteo:{conteo.pk}",
            entrada=max(movimiento.cantidad, Decimal(0)),
            conteo=True,
        )
        alertar_faltante_reserva(material)
    elif movimiento.cantidad > 0:
        conciliar_faltantes(
            material,
            usuario,
            f"Ajuste {movimiento.pk}",
            origen=f"ajuste:{movimiento.pk}",
            entrada=movimiento.cantidad,
        )


@transaction.atomic
def registrar_conteo(
    usuario: Usuario, material_id: int, contado: Decimal, motivo: str, clave: UUID
) -> ConteoFisico:
    if not usuario.has_perm("inventario.aprobar_ajuste"):
        raise PermissionDenied
    motivo = motivo.strip()
    if not contado.is_finite() or contado < 0 or not 1 <= len(motivo) <= 200:
        raise ValidationError("Indica un saldo contado válido y el motivo.")
    DecimalValidator(12, 2)(contado)
    material = Material.objects.select_for_update().get(pk=material_id)
    conteo, creado = ConteoFisico.objects.get_or_create(
        clave=clave,
        defaults={
            "material": material,
            "usuario": usuario,
            "registrado": material.stock_fisico,
            "contado": contado,
            "cortado_sin_existencia": cortado_sin_existencia([material.pk]).get(
                material.pk, Decimal(0)
            ),
            "motivo": motivo,
        },
    )
    if not creado:
        if (conteo.material_id, conteo.usuario_id, conteo.contado, conteo.motivo) != (
            material_id,
            usuario.pk,
            contado,
            motivo,
        ):
            raise ValidationError("La clave pertenece a otro conteo.")
        return conteo
    if conteo.diferencia:
        conteo.movimiento = MovimientoInventario.objects.create(
            material=material,
            usuario=usuario,
            tipo=TipoMovimiento.AJUSTE,
            cantidad=conteo.diferencia,
            motivo=motivo,
            referencia=f"Conteo {conteo.pk}",
            clave_operacion=uuid4(),
        )
        conteo.save(update_fields=["movimiento"])
    registrar(usuario, "registrar_conteo", conteo, motivo)
    if not conteo.diferencia:
        # Un conteo que confirma el saldo verifica el físico: concilia de inmediato lo cortado
        # sin existencia (sin entrada para los cortes pendientes). Con diferencia, al aprobar.
        conciliar_faltantes(
            material, usuario, f"Conteo {conteo.pk}", origen=f"conteo:{conteo.pk}", conteo=True
        )
    return conteo
