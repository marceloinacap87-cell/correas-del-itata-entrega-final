"""Mediciones para el tablero. Unidades, cohortes y fuentes permanecen separadas."""

from collections import defaultdict
from datetime import date, timedelta
from decimal import Decimal
from typing import Any

from django.conf import settings
from django.utils import timezone

from apps.bi.consultas import entregas_mensuales
from apps.catalogo.models import Material
from apps.compras.disponibilidad import calcular_disponibilidad
from apps.compras.models import DemandaHistorica, EstadoCompra, OrdenCompra
from apps.inventario.models import MovimientoInventario, Reserva
from apps.produccion.models import Defecto, RegistroAvance
from motores.proyeccion import desplazar_mes

from .historicos import calidad, exigir_dueno, hechos, mes
from .operacion import _numero_tras


def coincide(fila: dict[str, Any], prefijo: str, producto: int | None, color: str) -> bool:
    return (not producto or fila[prefijo + "producto_id"] == producto) and (
        not color or fila[prefijo + "color"] == color
    )


def tablero(
    *, usuario, desde: date, hasta: date, producto: int | None = None, color: str = ""
) -> dict[str, Any]:
    """Datos del análisis visual. Fuente de las unidades entregadas: `fuente_entregas`.

    Con carga BI que cubre el período cerrado y sin filtro de producto o color, las unidades
    entregadas vienen de apps.bi.consultas.entregas_mensuales (CA-101.6). En otro caso, y para
    el valor neto, la producción, los proveedores y los consumos, se calcula desde los registros.
    """
    exigir_dueno(usuario)
    datos = hechos(desde, hasta)
    revision = calidad(datos, desde, hasta)
    demo = bool(getattr(settings, "ES_DEMO_LOCAL", False))
    sinteticos = set(datos["sinteticos"]) if not demo else set()
    mensuales = {}
    for fila in revision:
        ventas_revisadas = fila["areas"][0]["completo"]
        mensuales[fila["mes"]] = {
            "mes": fila["mes"],
            "entregadas": 0 if ventas_revisadas else None,
            "devueltas": 0 if ventas_revisadas else None,
            "neto_entregado": Decimal(0),
            "neto_devuelto": Decimal(0),
            "estado": "Revisado" if ventas_revisadas else "Sin datos",
            "preparado": fila["preparado"],
            "demo": demo,
        }
    # CA-101.6: sin filtro de producto ni color, las unidades entregadas por mes salen del
    # modelo BI (HechoDespacho) si una carga cubre el período cerrado; el valor neto, que el
    # hecho de despacho no guarda, y los filtros por producto o color siguen en los registros.
    entregas_bi = (
        None
        if producto or color
        else entregas_mensuales(
            desde=desde,
            hasta=desplazar_mes(hasta, 1) - timedelta(days=1),
            excluir_pedidos=sinteticos,
        )
    )

    def observar(punto: dict[str, Any]) -> None:
        punto["devueltas"] = punto["devueltas"] or 0
        if punto["estado"] == "Sin datos":
            punto["estado"] = "Observado sin revisión"

    for fila in datos["entregas"]:
        if fila["despacho__pedido_id"] in sinteticos or not coincide(
            fila, "lote__linea_pedido__variante__", producto, color
        ):
            continue
        punto = mensuales[mes(fila["despacho__resuelto_en"])]
        if entregas_bi is None:
            punto["entregadas"] = (punto["entregadas"] or 0) + fila["cantidad"]
        punto["neto_entregado"] += fila["cantidad"] * fila["lote__linea_pedido__precio_neto"]
        observar(punto)
    for periodo, unidades in (entregas_bi or {}).items():
        if periodo in mensuales:
            mensuales[periodo]["entregadas"] = (mensuales[periodo]["entregadas"] or 0) + unidades
            observar(mensuales[periodo])
    for fila in datos["devoluciones"]:
        if fila["linea__despacho__pedido_id"] in sinteticos or not coincide(
            fila, "linea__lote__linea_pedido__variante__", producto, color
        ):
            continue
        punto = mensuales[mes(fila["resuelto_en"])]
        punto["devueltas"] = (punto["devueltas"] or 0) + fila["cantidad"]
        punto["entregadas"] = punto["entregadas"] or 0
        punto["neto_devuelto"] += fila["cantidad"] * fila["linea__lote__linea_pedido__precio_neto"]
        if punto["estado"] == "Sin datos":
            punto["estado"] = "Observado sin revisión"
    seleccion = {
        f["pedido_id"] for f in datos["solicitudes"] if coincide(f, "variante__", producto, color)
    }
    estados: dict[str, int] = defaultdict(int)
    for pedido in datos["pedidos"]:
        if pedido["id"] in seleccion and pedido["id"] not in sinteticos:
            estados[pedido["estado"]] += 1
    produccion = {f["mes"]: {"mes": f["mes"], "plan": None, "terminado": None} for f in revision}
    for lote in datos["lotes"]:
        if lote["orden__pedido_id"] in sinteticos or not coincide(
            lote, "linea_pedido__variante__", producto, color
        ):
            continue
        punto = produccion[mes(lote["orden__creada_en"])]
        punto["plan"] = (punto["plan"] or 0) + lote["cantidad"]
        punto["terminado"] = (punto["terminado"] or 0) + (
            lote["cantidad"] if lote["estado"] == "terminado" else 0
        )
    proveedores: dict[tuple[str, str], dict[str, Any]] = {}
    for fila in datos["recepciones"]:
        nombre, codigo = fila["linea__orden__proveedor__nombre"], fila["linea__material__codigo"]
        clave = (nombre, codigo)
        grupo = proveedores.setdefault(
            clave,
            {
                "nombre": nombre,
                "material": codigo,
                "unidad": fila["linea__material__unidad"],
                "aceptada": Decimal(0),
                "rechazada": Decimal(0),
                "esperado_total": Decimal(0),
                "real_total": Decimal(0),
                "recepciones": 0,
                "peso_valido": Decimal(0),
                "fechas_invalidas": 0,
            },
        )
        esperado = (
            fila["linea__orden__fecha_estimada"]
            - timezone.localdate(fila["linea__orden__creada_en"])
        ).days
        real = (
            timezone.localdate(fila["creada_en"])
            - timezone.localdate(fila["linea__orden__creada_en"])
        ).days
        grupo["aceptada"] += fila["aceptada"]
        grupo["rechazada"] += fila["rechazada"]
        if esperado < 0 or real < 0:
            grupo["fechas_invalidas"] += 1
        else:
            grupo["esperado_total"] += esperado * fila["aceptada"]
            grupo["real_total"] += real * fila["aceptada"]
            grupo["peso_valido"] += fila["aceptada"]
        grupo["recepciones"] += 1
    for grupo in proveedores.values():
        for nombre in ("esperado", "real"):
            grupo[nombre] = (
                (grupo[nombre + "_total"] / grupo["peso_valido"]).quantize(Decimal("0.01"))
                if grupo["peso_valido"]
                else None
            )
    # Consumo acumulado del mismo conjunto de pedidos, sin falsa atribución por producto.
    cohorte = {p["id"] for p in datos["pedidos"] if p["id"] not in sinteticos}
    reservas = list(
        Reserva.objects.filter(pedido_id__in=cohorte).select_related("material").order_by("pk")
    )
    materiales = {m.pk: m for m in Material.objects.order_by("pk")}
    consumos: dict[int, dict[str, Any]] = {}

    def fila_consumo(material_id):
        material = materiales[material_id]
        return consumos.setdefault(
            material_id,
            {
                "codigo": material.codigo,
                "unidad": material.unidad,
                "plan": None,
                "consumo": Decimal(0),
                "merma": Decimal(0),
                "registrado": False,
            },
        )

    for reserva in reservas:
        fila = fila_consumo(reserva.material_id)
        fila["plan"] = (fila["plan"] or Decimal(0)) + reserva.cantidad
    avances = set(
        RegistroAvance.objects.filter(lote__orden__pedido_id__in=cohorte).values_list(
            "pk", flat=True
        )
    )
    rids = {r.pk for r in reservas}
    mermas = set(
        Defecto.objects.filter(
            lote__orden__pedido_id__in=cohorte, movimiento__isnull=False
        ).values_list("movimiento_id", flat=True)
    )
    for mov in (
        MovimientoInventario.objects.filter(aplicado_en__isnull=False)
        .filter(tipo__in=["consumo", "merma"])
        .order_by("pk")
    ):
        ligado = (
            _numero_tras("Avance de corte ", mov.referencia) in avances
            or _numero_tras("Consumo diferido · reserva ", mov.referencia) in rids
            or mov.pk in mermas
        )
        if ligado:
            fila = fila_consumo(mov.material_id)
            fila["merma" if mov.tipo == "merma" else "consumo"] -= mov.cantidad
            fila["registrado"] = True
    actual = calcular_disponibilidad(usuario=usuario)
    for punto in mensuales.values():
        punto["neto"] = punto["neto_entregado"] - punto["neto_devuelto"]
        if punto["mes"] == mes(timezone.localdate()):
            punto["estado"] = "Mes en curso"
    return {
        "desde": mes(desde),
        "hasta": mes(hasta),
        "corte": timezone.now().isoformat(),
        "demo": demo,
        "fuente_entregas": "Modelo BI" if entregas_bi is not None else "Registros de despacho",
        "producto": producto,
        "color": color,
        "ventas": list(mensuales.values()),
        "calidad": revision,
        "produccion": list(produccion.values()),
        "proveedores": list(proveedores.values()),
        "consumos": list(consumos.values()),
        "materiales": actual["materiales"],
        "estados": dict(estados),
        "referencia": list(
            DemandaHistorica.objects.filter(periodo__gte=desde, periodo__lte=hasta)
            .order_by("periodo")
            .values("periodo", "correas")
        )
        if not producto and not color
        else [],
        "resumen": {
            "entregadas": sum(p["entregadas"] or 0 for p in mensuales.values()),
            "devueltas": sum(p["devueltas"] or 0 for p in mensuales.values()),
            "neto": sum((p["neto"] for p in mensuales.values()), Decimal(0)),
            "pedidos_activos": len(actual["pedidos"]),
            "materiales_faltantes": sum(Decimal(m["faltante"]) > 0 for m in actual["materiales"]),
            "compras_pendientes": OrdenCompra.objects.exclude(estado=EstadoCompra.RECIBIDA).count(),
        },
    }
