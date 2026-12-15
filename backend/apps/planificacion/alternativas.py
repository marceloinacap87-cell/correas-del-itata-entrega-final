"""Alternativas comparadas con la misma cola de evaluación."""

from dataclasses import dataclass, replace
from datetime import date, datetime
from decimal import Decimal

from django.core.exceptions import ValidationError

from apps.catalogo.services import MaterialesPedido, materiales_de_pedido, recetas_activas
from apps.compras.models import ProveedorMaterial
from apps.ventas.models import Pedido

from .evaluacion import _armar_plan, _disponibilidad, cantidad_compra


@dataclass(frozen=True)
class AlternativaCompra:
    proveedor: str
    material: str
    cantidad: Decimal
    costo_neto: Decimal
    fecha: date


@dataclass(frozen=True)
class ComparacionPedido:
    fecha_base: date
    limitante: str
    materiales: MaterialesPedido
    compras: list[AlternativaCompra]
    entrega_parcial: int
    total_pendiente: int
    ingreso_neto: Decimal
    costo_material: Decimal | None
    margen: Decimal | None
    inicio_por_carga: datetime | None = None
    nombre_recurso: str = ""


def comparar_alternativas(pedido: Pedido) -> ComparacionPedido:
    plan = _armar_plan(pedido)
    base = plan.calcular(plan.cola)[pedido.numero]
    objetivo = next(p for p in plan.cola if p.numero == pedido.numero)
    materiales = materiales_de_pedido(pedido)
    if materiales is None or materiales.sin_lista:
        raise ValidationError("Las listas de materiales cambiaron. Vuelve a evaluar el pedido.")
    filas = {fila.material.pk: fila for fila in materiales.lineas}
    ofertas = list(
        ProveedorMaterial.objects.filter(material_id__in=filas)
        .select_related("proveedor")
        .order_by("es_respaldo", "precio_neto", "pk")
    )
    precios: dict[int, Decimal] = {}
    compras = []
    for oferta in ofertas:
        precios.setdefault(oferta.material_id, oferta.precio_neto)
        fila = filas[oferta.material_id]
        if not oferta.es_respaldo or not fila.faltante:
            continue
        cantidad = cantidad_compra(fila.faltante, oferta.lote_minimo)
        costo = cantidad * oferta.precio_neto
        tope = fila.material.tope_mensual
        proveedor = oferta.proveedor
        if tope is not None and cantidad > tope:
            continue
        if proveedor.cupo_credito is not None and (
            proveedor.deuda_vigente is None
            or costo > proveedor.cupo_credito - proveedor.deuda_vigente
        ):
            continue
        desde, limitante = _disponibilidad(
            pedido,
            plan.ahora.date(),
            plan.parametros.meses_peak,
            respaldo=oferta,
            materiales=materiales,
        )
        if objetivo.material_desde is not None and desde >= objetivo.material_desde:
            continue
        variante = replace(objetivo, material_desde=desde, material_limitante=limitante)
        resultado = plan.calcular([variante if p.numero == pedido.numero else p for p in plan.cola])
        fecha = resultado[pedido.numero].fecha_entrega
        if fecha < base.fecha_entrega:
            compras.append(
                AlternativaCompra(proveedor.nombre, fila.material.codigo, cantidad, costo, fecha)
            )
    lineas = list(pedido.lineas.select_related("variante__producto").order_by("pk"))
    ingreso = sum(
        ((linea.cantidad - linea.cantidad_entregada) * linea.precio_neto for linea in lineas),
        Decimal(0),
    )
    costo_material = None
    if filas.keys() <= precios.keys():
        costo_material = sum(
            (fila.requerido * precios[clave] for clave, fila in filas.items()), Decimal(0)
        )
    total = sum(cantidad for _, cantidad in objetivo.lineas)
    parcial = 0
    solicitada = pedido.fecha_solicitada
    if solicitada and base.fecha_entrega > solicitada:
        parcial = sum(lote.cantidad for lote in base.lotes if lote.entrega <= solicitada)
        stock = {fila.material.codigo: fila.disponible for fila in filas.values()}
        recetas = recetas_activas(linea.variante_id for linea in lineas)
        posibles = []
        for linea in lineas:
            pendiente = linea.cantidad - linea.cantidad_entregada
            if pendiente <= 0:
                continue
            componentes = recetas.get(linea.variante_id)
            if not componentes or any(c.material not in stock for c in componentes):
                raise ValidationError(
                    "Las listas de materiales cambiaron. Vuelve a evaluar el pedido."
                )
            por_correa = {c.material: c.por_correa_con_holgura() for c in componentes}
            posible = min(
                [pendiente, *(int(stock[codigo] // uso) for codigo, uso in por_correa.items())]
            )
            if posible:
                posibles.append((linea.variante.producto.codigo, posible))
                for codigo, uso in por_correa.items():
                    stock[codigo] -= posible * uso
        if posibles:
            variante = replace(
                objetivo, lineas=tuple(posibles), material_desde=None, material_limitante=""
            )
            resultado = plan.calcular(
                [variante if p.numero == pedido.numero else p for p in plan.cola]
            )
            parcial = max(
                parcial,
                sum(
                    lote.cantidad
                    for lote in resultado[pedido.numero].lotes
                    if lote.entrega <= solicitada
                ),
            )
    return ComparacionPedido(
        base.fecha_entrega,
        base.limitante,
        materiales,
        sorted(compras, key=lambda c: (c.fecha, c.costo_neto)),
        parcial,
        total,
        ingreso,
        costo_material,
        ingreso - costo_material if costo_material is not None else None,
        inicio_por_carga=base.inicio_por_carga,
        nombre_recurso=next(
            (
                tiempo.nombre_recurso
                for tiempo in plan.tiempos
                if base.limitante == f"capacidad:{tiempo.recurso}"
            ),
            "",
        ),
    )
