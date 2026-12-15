"""Precios del catálogo (HU-06): vigencia, registro, anulación y resumen por canal.

Los precios nunca se editan: se registra uno nuevo con su vigencia, o se anula uno que aún no
entra en vigencia. Así los pedidos ya registrados siempre explican el precio que se les aplicó.
"""

import uuid
from collections.abc import Iterable
from dataclasses import dataclass, field
from datetime import date
from decimal import ROUND_HALF_UP, Decimal
from typing import Any

from django.core.exceptions import PermissionDenied, ValidationError
from django.db import IntegrityError, transaction
from django.db.models import Q
from django.utils import timezone

from apps.comun.montos import pesos
from apps.cuentas.services import recortar_motivo, registrar
from apps.ventas.models import Cliente, LineaPedido, TipoCliente

from .models import CanalPrecio, PrecioCliente, Producto
from .montos import CENTAVOS, FACTOR_MAYORISTA, TipoMonto, con_iva, neto_desde


class SinPrecioVigenteError(Exception):
    """No hay un precio vigente para el producto, el cliente y la fecha."""


def canal_de_precio(cliente: Cliente) -> str:
    """Canal de precios que corresponde al tipo del cliente."""
    return CanalPrecio.CONSUMIDOR if cliente.tipo == TipoCliente.CONSUMIDOR else CanalPrecio.EMPRESA


def _mayorista_por_defecto(neto_consumidor: Decimal) -> Decimal:
    return (neto_consumidor * FACTOR_MAYORISTA).quantize(CENTAVOS, rounding=ROUND_HALF_UP)


def precios_vigentes(
    productos_ids: Iterable[int], cliente: Cliente | None, fecha: date
) -> dict[int, Decimal]:
    """Precio neto vigente por producto, en una consulta. Omite los productos sin precio.

    Sin cliente, solo devuelve los precios generales para consumidores de la tienda.
    Con cliente gana su precio especial, seguido del general de su canal.
    Para empresas, a falta de ambos se aplica un 10 % de descuento al neto general minorista.
    """
    ids = set(productos_ids)
    if not ids:
        return {}
    canal = canal_de_precio(cliente) if cliente is not None else CanalPrecio.CONSUMIDOR
    alcance = Q(canal=canal, cliente__isnull=True)
    if cliente is not None:
        alcance |= Q(canal=canal, cliente=cliente)
    if canal == CanalPrecio.EMPRESA:
        alcance |= Q(canal=CanalPrecio.CONSUMIDOR, cliente__isnull=True)
    candidatos = (
        PrecioCliente.objects.activos()
        .filter(alcance, producto_id__in=ids, vigente_desde__lte=fecha)
        .order_by("-vigente_desde", "-id")
        .values_list("producto_id", "canal", "cliente_id", "precio_neto")
    )
    especiales: dict[int, Decimal] = {}
    generales: dict[int, Decimal] = {}
    minoristas: dict[int, Decimal] = {}
    for producto_id, canal_precio, cliente_id, precio in candidatos:
        if canal_precio != canal:
            minoristas.setdefault(producto_id, precio)
        elif cliente_id is not None:
            especiales.setdefault(producto_id, precio)
        else:
            generales.setdefault(producto_id, precio)
    return {
        **{pk: _mayorista_por_defecto(precio) for pk, precio in minoristas.items()},
        **generales,
        **especiales,
    }


def precio_vigente(producto: Producto, cliente: Cliente, fecha: date) -> Decimal:
    """Precio neto a la fecha: primero el especial del cliente, luego el general del canal."""
    precio = precios_vigentes([producto.pk], cliente, fecha).get(producto.pk)
    if precio is None:
        raise SinPrecioVigenteError(
            f"No hay un precio vigente de {producto.codigo} para {cliente} al {fecha:%d-%m-%Y}."
        )
    return precio


def _describir(precio: PrecioCliente) -> str:
    """Resumen legible del precio para el motivo de la bitácora."""
    destino = (precio.cliente.codigo or str(precio.cliente)) if precio.cliente else "general"
    return (
        f"{precio.producto.codigo} {precio.get_canal_display().lower()} {destino} "
        f"{pesos(precio.precio_neto)} neto desde {precio.vigente_desde:%d-%m-%Y}"
    )


def _vigente_al(
    producto: Producto, canal: str, cliente: Cliente | None, fecha: date
) -> PrecioCliente | None:
    """Precio activo de ese producto, canal y cliente (o general) vigente a la fecha."""
    return (
        PrecioCliente.objects.activos()
        .filter(producto=producto, canal=canal, cliente=cliente, vigente_desde__lte=fecha)
        .order_by("-vigente_desde")
        .first()
    )


def puede_anularse(precio: PrecioCliente, hoy: date) -> bool:
    """Se anula un precio que nunca se aplicó: futuro, o de hoy sin pedidos desde su registro.

    El criterio es conservador: basta un pedido del producto de cualquier cliente o canal
    registrado después del precio para impedir la anulación (D-16).
    """
    if precio.anulado or precio.vigente_desde < hoy:
        return False
    if precio.es_futuro_al(hoy):
        return True
    return not LineaPedido.objects.filter(
        variante__producto_id=precio.producto_id, pedido__creado_en__gte=precio.creado_en
    ).exists()


def registrar_precio(
    *,
    usuario: Any,
    producto: Producto,
    canal: str,
    monto: Decimal,
    tipo_monto: str,
    vigente_desde: date,
    motivo: str,
    clave_operacion: uuid.UUID,
    cliente: Cliente | None = None,
) -> PrecioCliente:
    """Registra un precio nuevo con su vigencia. Es idempotente por `clave_operacion`."""
    if not usuario.has_perm("catalogo.gestionar_precios"):
        raise PermissionDenied("No tienes permiso para gestionar precios.")
    existente = PrecioCliente.objects.filter(clave_operacion=clave_operacion).first()
    if existente is not None:
        _verificar_reintento(existente, producto, canal, cliente, vigente_desde)
        return existente

    motivo = (motivo or "").strip()
    hoy = timezone.localdate()
    errores: list[str] = []
    if not motivo:
        errores.append("Indica el motivo del precio: queda en la bitácora.")
    if monto <= 0:
        errores.append("El monto debe ser mayor que cero.")
    if vigente_desde < hoy:
        errores.append("La vigencia debe partir hoy o en una fecha futura.")
    if not producto.activo:
        errores.append(f"{producto} no está activo.")
    if errores:
        raise ValidationError(errores)

    precio = PrecioCliente(
        producto=producto,
        cliente=cliente,
        canal=canal,
        precio_neto=neto_desde(monto, tipo_monto),
        vigente_desde=vigente_desde,
        motivo=motivo[:200],
        clave_operacion=clave_operacion,
        creado_por=usuario,
    )
    # La unicidad se deja a la base de datos: así una carrera entre dos registros termina en un
    # IntegrityError que se captura abajo, en vez de pasar la validación previa en ambos.
    precio.full_clean(validate_unique=False, validate_constraints=False)
    try:
        with transaction.atomic():
            anterior = _vigente_al(producto, canal, cliente, vigente_desde)
            precio.save()
            antes = pesos(anterior.precio_neto) if anterior else "sin precio"
            ingresado = (
                f"; ingresado {pesos(monto)} con IVA" if tipo_monto == TipoMonto.CON_IVA else ""
            )
            registrar(
                usuario,
                "registrar_precio",
                precio,
                motivo=recortar_motivo(
                    f"{motivo} ({_describir(precio)}; antes {antes}{ingresado})"
                ),
            )
    except IntegrityError as error:
        # Si otro envío con la misma clave ganó la carrera, es un reintento: se devuelve ese
        # precio (RN-06). Si no, chocó con otro precio de la misma vigencia.
        existente = PrecioCliente.objects.filter(clave_operacion=clave_operacion).first()
        if existente is not None:
            _verificar_reintento(existente, producto, canal, cliente, vigente_desde)
            return existente
        sugerencia = "Anúlalo primero." if vigente_desde > hoy else "Elige otra fecha."
        raise ValidationError(
            "Ya hay un precio para ese producto, canal y cliente desde esa fecha. " + sugerencia
        ) from error
    return precio


def _verificar_reintento(
    existente: PrecioCliente,
    producto: Producto,
    canal: str,
    cliente: Cliente | None,
    vigente_desde: date,
) -> None:
    """Una clave repetida solo vale para el mismo precio; si no, es un error de la pantalla."""
    datos = (existente.producto_id, existente.canal, existente.cliente_id, existente.vigente_desde)
    if datos != (producto.pk, canal, cliente.pk if cliente else None, vigente_desde):
        raise ValidationError("Este formulario ya se usó para otro precio. Vuelve a abrirlo.")


def anular_precio(*, usuario: Any, precio: PrecioCliente, motivo: str) -> PrecioCliente:
    """Anula un precio que aún no entra en vigencia (nunca se aplicó a un pedido)."""
    if not usuario.has_perm("catalogo.gestionar_precios"):
        raise PermissionDenied("No tienes permiso para gestionar precios.")
    motivo = (motivo or "").strip()
    if not motivo:
        raise ValidationError("Indica el motivo de la anulación: queda en la bitácora.")
    with transaction.atomic():
        precio = (
            # Solo se bloquea la fila del precio: PostgreSQL no admite FOR UPDATE sobre el
            # lado opcional del JOIN con cliente.
            PrecioCliente.objects.select_for_update(of=("self",))
            .select_related("producto", "cliente")
            .get(pk=precio.pk)
        )
        if precio.anulado:
            return precio
        if not puede_anularse(precio, timezone.localdate()):
            raise ValidationError(
                "Solo se anulan precios que aún no se aplican a ningún pedido: los futuros, o "
                "los de hoy sin pedidos registrados desde entonces. Para cambiar un precio "
                "vigente, registra uno nuevo."
            )
        precio.anulado_en = timezone.now()
        precio.anulado_por = usuario
        precio.motivo_anulacion = motivo[:200]
        precio.save(update_fields=["anulado_en", "anulado_por", "motivo_anulacion"])
        registrar(
            usuario,
            "anular_precio",
            precio,
            motivo=recortar_motivo(f"{motivo} ({_describir(precio)})"),
        )
    return precio


@dataclass
class FilaPrecios:
    """Una fila de la pantalla de precios: vigentes por canal, programados y especiales."""

    producto: Producto
    empresa: PrecioCliente | None = None
    consumidor: PrecioCliente | None = None
    consumidor_con_iva: Decimal | None = None
    empresa_por_defecto: Decimal | None = None
    proximos: list[PrecioCliente] = field(default_factory=list)
    especiales: list[PrecioCliente] = field(default_factory=list)


def resumen_precios(hoy: date) -> list[FilaPrecios]:
    """Precio vigente por canal, programados y especiales vigentes, en dos consultas."""
    productos = list(Producto.objects.filter(activo=True).order_by("codigo"))
    filas = {producto.pk: FilaPrecios(producto=producto) for producto in productos}
    precios = (
        PrecioCliente.objects.activos()
        .filter(producto__in=productos)
        .select_related("cliente")
        .order_by("producto_id", "-vigente_desde", "-id")
    )
    especiales_vistos: set[tuple[int, int, str]] = set()
    for precio in precios:
        fila = filas[precio.producto_id]
        if precio.vigente_desde > hoy:
            fila.proximos.append(precio)
        elif precio.cliente_id is None:
            if precio.canal == CanalPrecio.EMPRESA and fila.empresa is None:
                fila.empresa = precio
            elif precio.canal == CanalPrecio.CONSUMIDOR and fila.consumidor is None:
                fila.consumidor = precio
        else:
            llave = (precio.producto_id, precio.cliente_id, precio.canal)
            if llave not in especiales_vistos:
                especiales_vistos.add(llave)
                fila.especiales.append(precio)
    for fila in filas.values():
        fila.proximos.sort(key=lambda precio: precio.vigente_desde)
        if fila.consumidor is not None:
            fila.consumidor_con_iva = con_iva(fila.consumidor.precio_neto)
            if fila.empresa is None:
                fila.empresa_por_defecto = _mayorista_por_defecto(fila.consumidor.precio_neto)
    return list(filas.values())
