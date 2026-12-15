"""HU-82: fotografía global explicable y conversión segura a compras existentes."""

import hashlib
import json
from collections import defaultdict
from datetime import date, timedelta
from decimal import ROUND_CEILING, Decimal
from typing import Any
from uuid import NAMESPACE_URL, UUID, uuid5

from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction
from django.utils import timezone

from apps.catalogo.models import Material
from apps.catalogo.services import recetas_activas
from apps.cuentas.models import Usuario
from apps.cuentas.services import registrar
from apps.inventario.models import Reserva
from apps.planificacion.models import ParametrosPlanificacion
from apps.produccion.models import Lote
from apps.ventas.models import EstadoPedido, Pedido
from motores.disponibilidad import consolidar, multiplo_compra

from .models import (
    AplicacionAbastecimiento,
    EstadoCompra,
    EvaluacionAbastecimiento,
    LineaCompra,
    Proveedor,
    ProveedorMaterial,
)
from .ordenes import aprobar_orden

CERO = Decimal(0)
CENTESIMA = Decimal("0.01")
ABIERTOS = (
    EstadoPedido.PENDIENTE_REVISION,
    EstadoPedido.EVALUADO,
    EstadoPedido.APROBADO,
    EstadoPedido.CONFIRMADO,
    EstadoPedido.EN_PRODUCCION,
    EstadoPedido.PARCIALMENTE_DESPACHADO,
)
SOLICITUDES = (EstadoPedido.PENDIENTE_REVISION, EstadoPedido.EVALUADO)


def _permiso(usuario: Usuario, nombre: str = "compras.tramitar_orden") -> None:
    if not usuario.is_active or not usuario.has_perm(nombre):
        raise PermissionDenied


def _huella(datos: dict[str, Any]) -> str:
    return hashlib.sha256(
        json.dumps(datos, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode()
    ).hexdigest()


def calcular_disponibilidad(*, usuario: Usuario) -> dict[str, Any]:
    """Solo consulta. La aprobación vuelve a calcular bajo bloqueos de proveedor/material."""
    _permiso(usuario)
    hoy = timezone.localdate()
    materiales = list(Material.objects.order_by("pk"))
    por_codigo = {m.codigo: m for m in materiales}
    reservas = list(Reserva.objects.order_by("pk"))
    por_pedido: dict[int, list[Reserva]] = defaultdict(list)
    huecos: dict[int, Decimal] = defaultdict(Decimal)
    for reserva in reservas:
        por_pedido[reserva.pedido_id].append(reserva)
        if reserva.conciliada_en is None:
            huecos[reserva.material_id] += reserva.sin_cubrir_pendiente
    pedidos = list(
        Pedido.objects.filter(estado__in=ABIERTOS).prefetch_related("lineas").order_by("numero")
    )
    pedidos.sort(key=lambda p: (p.estado in SOLICITUDES, p.numero))
    recetas = recetas_activas(linea.variante_id for p in pedidos for linea in p.lineas.all())
    lotes = list(
        Lote.objects.filter(orden__pedido__in=pedidos)
        .select_related("orden")
        .order_by("orden_id", "posicion")
    )
    lotes_pedido: dict[int, list[Lote]] = defaultdict(list)
    for lote in lotes:
        lotes_pedido[lote.orden.pedido_id].append(lote)
    pedidos_datos: list[dict[str, Any]] = []
    por_material: dict[int, list[dict[str, Any]]] = defaultdict(list)
    errores = []
    for pedido in pedidos:
        filas: list[dict[str, Any]] = []
        congeladas = por_pedido[pedido.pk]
        requeridos: dict[str, Decimal] = defaultdict(Decimal)
        acumulados: dict[str, Decimal] = defaultdict(Decimal)
        distribucion: dict[int, dict[str, str]] = defaultdict(dict)
        if not congeladas:
            for linea in pedido.lineas.all():
                correas = linea.cantidad - linea.cantidad_entregada
                if correas <= 0:
                    continue
                componentes = recetas.get(linea.variante_id)
                if not componentes:
                    errores.append(
                        f"Pedido {pedido.numero}: falta lista de materiales "
                        f"para la variante {linea.variante_id}."
                    )
                    continue
                for componente in componentes:
                    codigo = componente.material
                    acumulados[codigo] += correas * componente.por_correa_con_holgura()
                    nuevo = acumulados[codigo].quantize(CENTESIMA, rounding=ROUND_CEILING)
                    distribucion[linea.pk][codigo] = str(nuevo - requeridos[codigo])
                    requeridos[codigo] = nuevo
        if congeladas:
            for r in congeladas:
                m = next(m for m in materiales if m.pk == r.material_id)
                fila = {
                    "pedido": pedido.numero,
                    "material_id": m.pk,
                    "codigo": m.codigo,
                    "necesario": str(r.pendiente + r.por_cortar),
                    "reserva": str(r.pendiente),
                    "adicional": str(r.por_cortar),
                    "consumida_reserva": str(r.consumida),
                    "merma_descontada": str(r.descontada),
                    "sin_cubrir": str(r.sin_cubrir_pendiente),
                    "original": str(r.cantidad),
                    "congelada": True,
                }
                filas.append(fila)
                por_material[m.pk].append(fila)
                for linea_id, reparto in r.distribucion.items():
                    distribucion[int(linea_id)][m.codigo] = str(reparto[1])
        else:
            for codigo, cantidad in sorted(requeridos.items()):
                m = por_codigo[codigo]
                fila = {
                    "pedido": pedido.numero,
                    "material_id": m.pk,
                    "codigo": codigo,
                    "necesario": str(cantidad),
                    "reserva": "0",
                    "adicional": str(cantidad),
                    "consumida_reserva": "0",
                    "merma_descontada": "0",
                    "sin_cubrir": "0",
                    "original": str(cantidad),
                    "congelada": False,
                }
                filas.append(fila)
                por_material[m.pk].append(fila)
        # Teórico proporcional por línea. No se inventa una reserva exclusiva por lote.
        detalle_lotes = []
        lineas = {linea.pk: linea for linea in pedido.lineas.all()}
        for lote in lotes_pedido[pedido.pk]:
            linea = lineas[lote.linea_pedido_id]
            base = linea.cantidad
            if congeladas:
                reparto = next(
                    (
                        r.distribucion.get(str(linea.pk))
                        for r in congeladas
                        if str(linea.pk) in r.distribucion
                    ),
                    None,
                )
                if reparto:
                    base = int(reparto[0])
            detalle_lotes.append(
                {
                    "orden": lote.orden.numero,
                    "posicion": lote.posicion,
                    "cantidad": lote.cantidad,
                    "estado": lote.get_estado_display(),
                    "teorico": [
                        {
                            "codigo": c,
                            "cantidad": str(
                                (Decimal(q) * lote.cantidad / base).quantize(
                                    CENTESIMA, rounding=ROUND_CEILING
                                )
                            ),
                        }
                        for c, q in sorted(distribucion[linea.pk].items())
                    ]
                    if base
                    else [],
                }
            )
        pedidos_datos.append(
            {
                "numero": pedido.numero,
                "estado": pedido.get_estado_display(),
                "solicitud": pedido.estado in SOLICITUDES,
                "filas": filas,
                "lotes": detalle_lotes,
            }
        )
    compras: dict[int, list[dict[str, Any]]] = defaultdict(list)
    for compra in (
        LineaCompra.objects.exclude(orden__estado=EstadoCompra.RECIBIDA)
        .select_related("orden", "orden__proveedor")
        .order_by("pk")
    ):
        if compra.pendiente > 0:
            compras[compra.material_id].append(
                {
                    "orden": compra.orden_id,
                    "estado": compra.orden.get_estado_display(),
                    "pendiente": str(compra.pendiente),
                    "fecha": compra.orden.fecha_estimada.isoformat(),
                    "atrasada": compra.orden.fecha_estimada < hoy,
                    "proveedor": compra.orden.proveedor.nombre,
                    "emitida": compra.orden.estado in (EstadoCompra.EMITIDA, EstadoCompra.PARCIAL),
                }
            )
    ofertas = list(
        ProveedorMaterial.objects.select_related("proveedor").order_by(
            "material_id", "es_respaldo", "precio_neto", "pk"
        )
    )
    parametros = ParametrosPlanificacion.objects.filter(pk=1).first() or ParametrosPlanificacion()
    peak = parametros.lista_meses_peak()
    resultado_materiales = []
    for m in materiales:
        filas = por_material[m.pk]
        hueco = huecos[m.pk]
        disponible = m.stock_fisico - m.stock_reservado - hueco
        pendientes = sum((Decimal(c["pendiente"]) for c in compras[m.pk]), CERO)
        reparto, falta, neto = consolidar(
            disponible, [Decimal(f["adicional"]) for f in filas], pendientes
        )
        for fila, (cubierto, faltante) in zip(filas, reparto, strict=True):
            fila["libre_asignado"] = str(cubierto)
            fila["faltante_hoy"] = str(faltante)
        alternativas = []
        if neto:
            for oferta in ofertas:
                if oferta.material_id != m.pk:
                    continue
                plazo = oferta.plazo_dias
                if (hoy + timedelta(days=plazo)).month in peak:
                    plazo = oferta.plazo_peak_dias
                cantidad = multiplo_compra(neto, oferta.lote_minimo)
                alternativas.append(
                    {
                        "oferta": oferta.pk,
                        "proveedor": oferta.proveedor.nombre,
                        "cantidad": str(cantidad),
                        "lote_minimo": str(oferta.lote_minimo),
                        "precio_neto": str(oferta.precio_neto),
                        "total_neto": str(cantidad * oferta.precio_neto),
                        "plazo": plazo,
                        "fecha": (hoy + timedelta(days=plazo)).isoformat(),
                        "respaldo": oferta.es_respaldo,
                    }
                )
        if filas or hueco or compras[m.pk]:
            resultado_materiales.append(
                {
                    "id": m.pk,
                    "codigo": m.codigo,
                    "nombre": m.nombre,
                    "unidad": m.get_unidad_display(),
                    "fisico": str(m.stock_fisico),
                    "reservado": str(m.stock_reservado),
                    "hueco": str(hueco),
                    "disponible": str(disponible),
                    "necesidad": str(sum((Decimal(f["adicional"]) for f in filas), CERO)),
                    "faltante": str(falta),
                    "compras_pendientes": str(pendientes),
                    "neto": str(neto),
                    "compras": compras[m.pk],
                    "alternativas": alternativas,
                }
            )
    # Los insumos de la huella incluyen saldos sin demanda y condiciones que limitan aprobar.
    insumos = {
        "materiales": [
            [m.pk, str(m.stock_fisico), str(m.stock_reservado), str(m.tope_mensual), m.unidad]
            for m in materiales
        ],
        "reservas": list(Reserva.objects.order_by("pk").values()),
        "ofertas": list(ProveedorMaterial.objects.order_by("pk").values()),
        "proveedores": list(Proveedor.objects.order_by("pk").values()),
        "recetas": {
            str(k): [(c.material, str(c.cantidad), str(c.holgura_pct)) for c in v]
            for k, v in recetas.items()
        },
        "pedidos": [
            [
                p.pk,
                p.estado,
                [
                    [item.pk, item.variante_id, item.cantidad, item.cantidad_entregada]
                    for item in p.lineas.all()
                ],
            ]
            for p in pedidos
        ],
        "meses_peak": sorted(peak),
    }
    datos = {
        "fecha": hoy.isoformat(),
        "pedidos": pedidos_datos,
        "materiales": resultado_materiales,
        "errores": errores,
    }
    # Normaliza Decimal, UUID y fechas para un JSON reproducible y auditable.
    datos["insumos"] = json.loads(json.dumps(insumos, default=str))
    return datos


@transaction.atomic
def guardar_evaluacion(*, usuario: Usuario, clave: UUID) -> EvaluacionAbastecimiento:
    _permiso(usuario)
    anterior = EvaluacionAbastecimiento.objects.filter(clave=clave).first()
    if anterior:
        if anterior.usuario_id != usuario.pk:
            raise ValidationError("Esta clave ya pertenece a otra evaluación.")
        return anterior
    datos = calcular_disponibilidad(usuario=usuario)
    evaluacion, creada = EvaluacionAbastecimiento.objects.get_or_create(
        clave=clave, defaults={"usuario": usuario, "datos": datos, "huella": _huella(datos)}
    )
    if evaluacion.usuario_id != usuario.pk:
        raise ValidationError("Esta clave ya pertenece a otra evaluación.")
    if creada:
        registrar(
            usuario,
            "evaluar_abastecimiento",
            evaluacion,
            "Fotografía global de materiales; sin modificación de stock",
        )
    return evaluacion


@transaction.atomic
def aplicar_alternativa(
    *, usuario: Usuario, evaluacion_id: int, oferta_id: int, motivo: str
) -> AplicacionAbastecimiento:
    _permiso(usuario, "compras.aprobar_orden")
    motivo = motivo.strip()
    if not motivo or len(motivo) > 200:
        raise ValidationError("Indica un motivo de hasta 200 caracteres.")
    evaluacion = EvaluacionAbastecimiento.objects.select_for_update().get(pk=evaluacion_id)
    alternativa = next(
        (
            a
            for m in evaluacion.datos["materiales"]
            for a in m["alternativas"]
            if a["oferta"] == oferta_id
        ),
        None,
    )
    if alternativa is None:
        raise ValidationError("La alternativa no pertenece a esta evaluación.")
    oferta = ProveedorMaterial.objects.get(pk=oferta_id)
    anterior = evaluacion.aplicaciones.filter(material_id=oferta.material_id).first()
    if anterior:
        if (
            anterior.oferta_id != oferta_id
            or anterior.usuario_id != usuario.pk
            or anterior.motivo != motivo
        ):
            raise ValidationError("Esta propuesta ya se aplicó con otra decisión.")
        return anterior
    # Mismo orden que aprobar_orden: proveedor antes de bodega; nunca JOIN nullable al bloquear.
    Proveedor.objects.select_for_update().get(pk=oferta.proveedor_id)
    list(Material.objects.select_for_update().order_by("pk"))
    actual = calcular_disponibilidad(usuario=usuario)
    if evaluacion.huella != _huella(actual):
        raise ValidationError(
            "Cambió la información. Guarda una nueva evaluación antes de aprobar."
        )
    if actual["errores"]:
        raise ValidationError("Completa las listas de materiales antes de aprobar esta evaluación.")
    orden = aprobar_orden(
        usuario=usuario,
        oferta_id=oferta_id,
        cantidad=Decimal(alternativa["cantidad"]),
        fecha=date.fromisoformat(alternativa["fecha"]),
        clave=uuid5(NAMESPACE_URL, f"hu82:{evaluacion.pk}:material:{oferta.material_id}"),
    )
    aplicacion = AplicacionAbastecimiento.objects.create(
        evaluacion=evaluacion,
        material_id=oferta.material_id,
        oferta=oferta,
        orden=orden,
        usuario=usuario,
        motivo=motivo,
    )
    registrar(usuario, "aplicar_abastecimiento", evaluacion, f"OC {orden.pk}; {motivo}"[:200])
    return aplicacion
