"""Aprobación, emisión interna y recepción parcial de órdenes (HU-17)."""

from collections.abc import Mapping
from datetime import date
from decimal import Decimal
from uuid import UUID, uuid4

from django.core.exceptions import PermissionDenied, ValidationError
from django.core.validators import DecimalValidator
from django.db import transaction
from django.db.models import F
from django.utils import timezone

from apps.catalogo.models import Material, Unidad
from apps.cuentas.models import Usuario
from apps.cuentas.services import registrar
from apps.inventario.disponible import cortado_sin_existencia
from apps.inventario.models import TipoMovimiento
from apps.inventario.movimientos import registrar_movimiento
from apps.inventario.reservas import conciliar_faltantes

from .abastecimiento import CAPACIDAD_PIELES
from .models import (
    EstadoCompra,
    LineaCompra,
    MezclaColores,
    OrdenCompra,
    Proveedor,
    ProveedorMaterial,
    RecepcionCompra,
)


def _cantidad(valor: Decimal) -> None:
    if not valor.is_finite() or valor < 0:
        raise ValidationError("Indica cantidades válidas y no negativas.")
    DecimalValidator(12, 2)(valor)


def _bloquear_bodega(material_id: int, unidad: str) -> tuple[Material, Decimal]:
    materiales = Material.objects.select_for_update().order_by("pk")
    if unidad != Unidad.PIEL:
        return materiales.get(pk=material_id), Decimal(0)
    pieles = list(materiales.filter(unidad=Unidad.PIEL))
    material = next((m for m in pieles if m.pk == material_id), None)
    if material is None:
        raise ValidationError("Cambió la unidad del material. Vuelve a abrir la orden.")
    # Lo cortado sin existencia y aún sin conciliar figura en el físico pero ya no ocupa bodega.
    huecos = cortado_sin_existencia(m.pk for m in pieles)
    ocupado = sum(
        (max(m.stock_fisico - huecos.get(m.pk, Decimal(0)), Decimal(0)) for m in pieles),
        Decimal(0),
    )
    return material, ocupado


@transaction.atomic
def aprobar_orden(
    *, usuario: Usuario, oferta_id: int, cantidad: Decimal, fecha: date, clave: UUID
) -> OrdenCompra:
    if not usuario.has_perm("compras.aprobar_orden"):
        raise PermissionDenied
    _cantidad(cantidad)
    oferta = ProveedorMaterial.objects.select_related("material").get(pk=oferta_id)
    proveedor = Proveedor.objects.select_for_update().get(pk=oferta.proveedor_id)
    material, ocupado = _bloquear_bodega(oferta.material_id, oferta.material.unidad)
    orden, creada = OrdenCompra.objects.get_or_create(
        clave_operacion=clave,
        defaults={"proveedor": proveedor, "aprobado_por": usuario, "fecha_estimada": fecha},
    )
    if not creada:
        if (
            orden.aprobado_por_id != usuario.pk
            or orden.proveedor_id != proveedor.pk
            or orden.fecha_estimada != fecha
            or not orden.lineas.filter(material=material, cantidad=cantidad).exists()
        ):
            raise ValidationError("Esta clave ya se usó en otra orden de compra.")
        return orden
    if not cantidad or cantidad % oferta.lote_minimo:
        raise ValidationError(f"La cantidad debe ser un múltiplo de {oferta.lote_minimo} unidades.")
    if fecha < timezone.localdate():
        raise ValidationError("La llegada estimada debe ser hoy o posterior.")
    en_tramite = LineaCompra.objects.exclude(orden__estado=EstadoCompra.RECIBIDA)
    if material.unidad == Unidad.PIEL:
        en_camino = sum(
            linea.pendiente for linea in en_tramite.filter(material__unidad=Unidad.PIEL)
        )
        if ocupado + en_camino + cantidad > CAPACIDAD_PIELES:
            raise ValidationError("La compra excedería la capacidad de bodega de cuero.")
    if material.tope_mensual is not None:
        en_mes = sum(
            LineaCompra.objects.filter(
                material=material,
                orden__proveedor=proveedor,
                orden__fecha_estimada__year=fecha.year,
                orden__fecha_estimada__month=fecha.month,
            ).values_list("cantidad", flat=True)
        )
        if en_mes + cantidad > material.tope_mensual:
            raise ValidationError("La compra supera el tope mensual del proveedor.")
    if proveedor.cupo_credito is not None:
        if proveedor.deuda_vigente is None:
            raise ValidationError("Confirma la deuda vigente del proveedor antes de usar crédito.")
        comprometido = sum(
            linea.pendiente * linea.precio_neto
            for linea in en_tramite.filter(orden__proveedor=proveedor)
        )
        if (
            proveedor.deuda_vigente + comprometido + cantidad * oferta.precio_neto
            > proveedor.cupo_credito
        ):
            raise ValidationError("La compra supera el cupo de crédito disponible.")
    LineaCompra.objects.create(
        orden=orden, material=material, cantidad=cantidad, precio_neto=oferta.precio_neto
    )
    registrar(usuario, "aprobar_orden_compra", orden, f"{material.codigo}: {cantidad}")
    return orden


@transaction.atomic
def emitir_orden(*, usuario: Usuario, orden_id: int) -> None:
    if not usuario.has_perm("compras.tramitar_orden"):
        raise PermissionDenied
    orden = OrdenCompra.objects.select_for_update().get(pk=orden_id)
    if orden.estado != EstadoCompra.APROBADA:
        return
    orden.estado = EstadoCompra.EMITIDA
    orden.save(update_fields=["estado"])
    registrar(usuario, "emitir_orden_compra", orden)


@transaction.atomic
def recibir_linea(
    *,
    usuario: Usuario,
    linea_id: int,
    aceptada: Decimal,
    rechazada: Decimal,
    motivo: str,
    clave: UUID,
) -> None:
    if not usuario.has_perm("compras.tramitar_orden"):
        raise PermissionDenied
    _cantidad(aceptada)
    _cantidad(rechazada)
    motivo = motivo.strip()
    linea = LineaCompra.objects.select_related("material").get(pk=linea_id)
    orden = OrdenCompra.objects.select_for_update().get(pk=linea.orden_id)
    proveedor = Proveedor.objects.select_for_update().get(pk=orden.proveedor_id)
    material, ocupado = _bloquear_bodega(linea.material_id, linea.material.unidad)
    linea.refresh_from_db(fields=["recibida"])
    if not aceptada and not rechazada:
        raise ValidationError("Registra la cantidad que llegó.")
    recepcion, creada = RecepcionCompra.objects.get_or_create(
        clave_operacion=clave,
        defaults={
            "linea": linea,
            "usuario": usuario,
            "aceptada": aceptada,
            "rechazada": rechazada,
            "motivo": motivo,
        },
    )
    if not creada:
        if (
            recepcion.linea_id != linea_id
            or recepcion.usuario_id != usuario.pk
            or (recepcion.aceptada, recepcion.rechazada, recepcion.motivo)
            != (aceptada, rechazada, motivo)
        ):
            raise ValidationError("Esta clave ya se usó en otra recepción.")
        return
    if orden.estado not in (EstadoCompra.EMITIDA, EstadoCompra.PARCIAL):
        raise ValidationError("La orden debe estar emitida y tener saldo pendiente.")
    if aceptada + rechazada > linea.pendiente:
        raise ValidationError("La cantidad que llegó supera lo pendiente en esta línea.")
    if (rechazada or aceptada < linea.pendiente) and not motivo:
        raise ValidationError("Indica el motivo de la diferencia o el rechazo.")
    if len(motivo) > 200:
        raise ValidationError("El motivo admite hasta 200 caracteres.")
    if material.unidad == Unidad.PIEL and ocupado + aceptada > CAPACIDAD_PIELES:
        raise ValidationError("La recepción excedería la capacidad de bodega de cuero.")
    if aceptada:
        registrar_movimiento(
            usuario=usuario,
            material_id=material.pk,
            tipo=TipoMovimiento.ENTRADA,
            cantidad=aceptada,
            motivo=motivo,
            referencia=f"OC {orden.pk}, recepción {recepcion.pk}",
            clave=uuid4(),
        )
        linea.recibida += aceptada
        linea.save(update_fields=["recibida"])
        # M5: lo aceptado concilia los faltantes del material, solo hasta esa cantidad.
        conciliar_faltantes(
            material,
            usuario,
            f"OC {orden.pk}, recepción {recepcion.pk}",
            origen=f"recepcion:{recepcion.pk}",
            entrada=aceptada,
        )
        if proveedor.deuda_vigente is not None:
            proveedor.deuda_vigente += aceptada * linea.precio_neto
            proveedor.save(update_fields=["deuda_vigente"])
    orden.estado = (
        EstadoCompra.PARCIAL
        if orden.lineas.filter(recibida__lt=F("cantidad")).exists()
        else EstadoCompra.RECIBIDA
    )
    orden.save(update_fields=["estado"])
    registrar(usuario, "recibir_orden_compra", recepcion, motivo)


@transaction.atomic
def configurar_mezcla(usuario: Usuario, datos: Mapping[str, int]) -> MezclaColores:
    """Guarda la mezcla de colores de la fila unica y la registra en la bitacora si cambia.

    `datos` trae `negro`, `cafe` y `miel` ya validados por el formulario (suman 100).
    """
    if not usuario.has_perm("compras.aprobar_orden"):
        raise PermissionDenied
    valores = dict(datos)
    mezcla, creada = MezclaColores.objects.select_for_update().get_or_create(pk=1, defaults=valores)
    if creada or any(getattr(mezcla, campo) != valor for campo, valor in valores.items()):
        if not creada:
            for campo, valor in valores.items():
                setattr(mezcla, campo, valor)
            mezcla.save(update_fields=list(valores))
        registrar(usuario, "configurar_mezcla_compras", mezcla, str(mezcla))
    return mezcla
