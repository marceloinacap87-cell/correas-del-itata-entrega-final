"""Simulación de reorden a partir de una proyección de materiales."""

from collections import defaultdict
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import date, timedelta
from decimal import Decimal

from django.db.models import Q, Sum

from apps.catalogo.models import Material, Unidad
from apps.inventario.disponible import disponibles_reales, para_mostrar
from apps.planificacion.services import calendario_desde, parametros_vigentes
from motores.capacidad import es_habil
from motores.proyeccion import desplazar_mes
from motores.reorden import CondicionCompra, Reorden, calcular_reorden

from .models import EstadoCompra, LineaCompra, ProveedorMaterial

CAPACIDAD_PIELES = Decimal(60)  # RN-15


@dataclass(frozen=True)
class SimulacionCompra:
    material: Material
    respaldo: bool
    credito_pendiente: bool
    resultado: Reorden
    oferta_id: int
    fecha_estimada: date


def simular_reordenes(
    hoy: date,
    mensual: Mapping[date, Decimal],
    materiales: Mapping[str, Decimal],
    *,
    incluir_sin_riesgo: bool = False,
    capacidad_pieles: Decimal = CAPACIDAD_PIELES,
    limite_credito: Decimal | None = None,
) -> list[SimulacionCompra]:
    inicio = max(hoy, min(mensual))
    fin = desplazar_mes(max(mensual), 1)
    if inicio >= fin:
        return []
    calendario = calendario_desde(inicio)
    consumo_correas = {}
    for periodo, cantidad in mensual.items():
        siguiente = desplazar_mes(periodo, 1)
        dias = [
            periodo + timedelta(days=i)
            for i in range((siguiente - periodo).days)
            if es_habil(periodo + timedelta(days=i), calendario)
        ]
        for dia in dias:
            if dia >= inicio:
                consumo_correas[dia] = cantidad / len(dias)
    if not consumo_correas:
        return []
    consumo_proximo_dia = consumo_correas[min(consumo_correas)]
    peak = parametros_vigentes().meses_peak
    ocupado = Material.objects.filter(unidad=Unidad.PIEL).aggregate(
        total=Sum("stock_fisico", default=0)
    )["total"]
    por_llegar: dict[int, dict[date, Decimal]] = defaultdict(lambda: defaultdict(Decimal))
    creditos: dict[int, Decimal] = defaultdict(Decimal)
    compras_del_mes: dict[tuple[int, int, date], Decimal] = defaultdict(Decimal)
    lineas = LineaCompra.objects.filter(
        ~Q(orden__estado=EstadoCompra.RECIBIDA)
        | Q(orden__fecha_estimada__gte=inicio.replace(day=1))
    ).select_related("orden", "material")
    for linea in lineas:
        orden = linea.orden
        estimada = orden.fecha_estimada
        compras_del_mes[(linea.material_id, orden.proveedor_id, estimada.replace(day=1))] += (
            linea.cantidad
        )
        if orden.estado != EstadoCompra.RECIBIDA:
            creditos[orden.proveedor_id] += linea.pendiente * linea.precio_neto
            if linea.material.unidad == Unidad.PIEL:
                ocupado += linea.pendiente
        if orden.estado in (EstadoCompra.EMITIDA, EstadoCompra.PARCIAL) and estimada >= inicio:
            por_llegar[linea.material_id][estimada] += linea.pendiente
    condiciones = list(
        ProveedorMaterial.objects.filter(material__codigo__in=materiales)
        .select_related("material", "proveedor")
        .order_by("material__codigo", "es_respaldo", "precio_neto", "pk")
    )
    # Disponible real (sin lo cortado sin existencia aún sin conciliar), sin bajar de cero:
    # el motor no admite saldos negativos y el hueco ya mantiene su propia alerta.
    reales = disponibles_reales(
        {oferta.material.pk: oferta.material for oferta in condiciones}.values()
    )
    simulaciones = []
    for oferta in condiciones:
        material = oferta.material
        proveedor = oferta.proveedor
        plazo = oferta.plazo_dias
        if (inicio + timedelta(days=plazo)).month in peak:
            plazo = oferta.plazo_peak_dias
        llegada = inicio + timedelta(days=plazo)
        if inicio + timedelta(days=plazo + 30) >= fin:
            continue  # Falta proyección para cubrir todo el plazo y el período de cobertura.
        credito = None
        credito_pendiente = proveedor.cupo_credito is not None and proveedor.deuda_vigente is None
        if proveedor.cupo_credito is not None:
            credito = (
                proveedor.cupo_credito - proveedor.deuda_vigente - creditos[proveedor.pk]
                if proveedor.deuda_vigente is not None
                else Decimal(0)
            )
            if limite_credito is not None:
                credito = min(credito, limite_credito)
        factor = materiales[material.codigo]
        tope = material.tope_mensual
        if tope is not None:
            tope -= compras_del_mes[(material.pk, proveedor.pk, llegada.replace(day=1))]
        resultado = calcular_reorden(
            hoy=inicio,
            disponible=para_mostrar(reales[material.pk]),
            consumo_diario=consumo_proximo_dia * factor,
            consumo_por_dia={dia: cantidad * factor for dia, cantidad in consumo_correas.items()},
            llegadas=por_llegar[material.pk],
            condicion=CondicionCompra(
                proveedor=proveedor.nombre,
                plazo_dias=plazo,
                lote_minimo=oferta.lote_minimo,
                precio_neto=oferta.precio_neto,
                tope_unidades=tope,
                credito_disponible=credito,
            ),
            espacio_disponible=capacidad_pieles - ocupado
            if material.unidad == Unidad.PIEL
            else None,
        )
        if incluir_sin_riesgo or resultado.requiere_alerta or resultado.cantidad_objetivo:
            simulaciones.append(
                SimulacionCompra(
                    material, oferta.es_respaldo, credito_pendiente, resultado, oferta.pk, llegada
                )
            )
    return simulaciones
