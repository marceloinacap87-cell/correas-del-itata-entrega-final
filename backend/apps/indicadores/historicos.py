"""HU-83/84: hechos trazables, revisiones declaradas y conjuntos mensuales sin inferir ceros."""

import hashlib
import json
from datetime import date, datetime, time
from typing import Any
from uuid import UUID

from django.conf import settings
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction
from django.utils import timezone

from apps.compras.models import RecepcionCompra
from apps.cuentas.models import Bitacora, Usuario
from apps.cuentas.services import registrar
from apps.inventario.models import MovimientoInventario, Reserva
from apps.produccion.models import Lote, RegistroAvance
from apps.ventas.models import (
    Despacho,
    EstadoDespacho,
    LineaDespacho,
    LineaPedido,
    Pedido,
    ReclamoEntrega,
)
from motores.proyeccion import desplazar_mes

from .models import RevisionHistorico, VentanaSinStock


def exigir_dueno(usuario: Usuario) -> None:
    if not usuario.is_active or not usuario.has_perm("cuentas.ver_bitacora"):
        raise PermissionDenied


def instante(dia: date) -> datetime:
    return timezone.make_aware(datetime.combine(dia, time.min))


def mes(fecha: datetime | date) -> str:
    if isinstance(fecha, datetime):
        fecha = timezone.localdate(fecha)
    return fecha.strftime("%Y-%m")


def normalizar(filas: Any) -> Any:
    return json.loads(json.dumps(filas, default=str))


def huella(filas: Any) -> str:
    return hashlib.sha256(
        json.dumps(normalizar(filas), sort_keys=True, separators=(",", ":")).encode()
    ).hexdigest()


def hechos(desde: date, hasta: date) -> dict[str, Any]:
    """Cada hecho tiene fecha efectiva o se identifica como advertencia. Sin nombres de clientes."""
    inicio, fin = instante(desde), instante(desplazar_mes(hasta, 1))
    pedidos = list(
        Pedido.objects.filter(creado_en__gte=inicio, creado_en__lt=fin)
        .order_by("pk")
        .values("id", "numero", "estado", "creado_en")
    )
    pedidos_ids = [p["id"] for p in pedidos]
    solicitudes = list(
        LineaPedido.objects.filter(pedido_id__in=pedidos_ids)
        .order_by("pk")
        .values(
            "id",
            "pedido_id",
            "cantidad",
            "cantidad_entregada",
            "variante__producto_id",
            "variante__color",
        )
    )
    entregas = list(
        LineaDespacho.objects.filter(
            despacho__estado=EstadoDespacho.ENTREGADO,
            despacho__resuelto_en__gte=inicio,
            despacho__resuelto_en__lt=fin,
        )
        .order_by("pk")
        .values(
            "id",
            "cantidad",
            "despacho__pedido_id",
            "despacho__resuelto_en",
            "lote__linea_pedido__precio_neto",
            "lote__linea_pedido__variante__producto_id",
            "lote__linea_pedido__variante__color",
        )
    )
    devoluciones = list(
        ReclamoEntrega.objects.filter(
            tipo="devolucion", resultado="aceptado", resuelto_en__gte=inicio, resuelto_en__lt=fin
        )
        .order_by("pk")
        .values(
            "id",
            "cantidad",
            "resuelto_en",
            "linea__despacho__pedido_id",
            "linea__lote__linea_pedido__precio_neto",
            "linea__lote__linea_pedido__variante__producto_id",
            "linea__lote__linea_pedido__variante__color",
        )
    )
    lotes = list(
        Lote.objects.filter(orden__creada_en__gte=inicio, orden__creada_en__lt=fin)
        .order_by("pk")
        .values(
            "id",
            "cantidad",
            "estado",
            "orden__pedido_id",
            "orden__creada_en",
            "linea_pedido__variante__producto_id",
            "linea_pedido__variante__color",
        )
    )
    avances = list(
        RegistroAvance.objects.filter(recibido_en__gte=inicio, recibido_en__lt=fin)
        .order_by("pk")
        .values("id", "lote_id", "tipo", "cantidad", "estacion_id", "recibido_en")
    )
    reservas = list(
        Reserva.objects.filter(creada_en__gte=inicio, creada_en__lt=fin)
        .order_by("pk")
        .values(
            "id",
            "pedido_id",
            "material_id",
            "cantidad",
            "consumida",
            "descontada",
            "sin_cubrir",
            "conciliada_cantidad",
            "repuesta",
            "conciliada_en",
            "creada_en",
        )
    )
    movimientos = list(
        MovimientoInventario.objects.filter(aplicado_en__gte=inicio, aplicado_en__lt=fin)
        .order_by("pk")
        .values("id", "material_id", "tipo", "cantidad", "referencia", "aplicado_en")
    )
    recepciones = list(
        RecepcionCompra.objects.filter(creada_en__gte=inicio, creada_en__lt=fin)
        .order_by("pk")
        .values(
            "id",
            "aceptada",
            "rechazada",
            "creada_en",
            "linea__material_id",
            "linea__material__codigo",
            "linea__material__unidad",
            "linea__orden__proveedor__nombre",
            "linea__orden__creada_en",
            "linea__orden__fecha_estimada",
        )
    )
    sin_fecha = list(
        Despacho.objects.filter(
            estado=EstadoDespacho.ENTREGADO,
            resuelto_en__isnull=True,
            fecha__gte=desde,
            fecha__lt=desplazar_mes(hasta, 1),
        )
        .order_by("pk")
        .values("id", "pedido_id", "fecha")
    )
    ventanas = list(
        VentanaSinStock.objects.filter(inicio__lt=desplazar_mes(hasta, 1), fin__gte=desde)
        .order_by("pk")
        .values("id", "material_id", "inicio", "fin", "fuente", "motivo")
    )
    devoluciones_sin_fecha = list(
        ReclamoEntrega.objects.filter(
            tipo="devolucion", resultado="aceptado", resuelto_en__isnull=True
        )
        .order_by("pk")
        .values("id", "cantidad", "linea_id")
    )
    todos_ids = (
        set(pedidos_ids)
        | {f["despacho__pedido_id"] for f in entregas}
        | {f["linea__despacho__pedido_id"] for f in devoluciones}
        | {f["orden__pedido_id"] for f in lotes}
    )
    sinteticos = {
        int(i)
        for i in Bitacora.objects.filter(
            accion="importar_historico_demo", entidad="ventas.pedido", entidad_id__in=todos_ids
        ).values_list("entidad_id", flat=True)
        if str(i).isdigit()
    }
    return {
        "pedidos": pedidos,
        "solicitudes": solicitudes,
        "entregas": entregas,
        "devoluciones": devoluciones,
        "lotes": lotes,
        "avances": avances,
        "reservas": reservas,
        "movimientos": movimientos,
        "recepciones": recepciones,
        "sin_fecha": sin_fecha,
        "ventanas": ventanas,
        "sinteticos": sorted(sinteticos),
        "devoluciones_sin_fecha": devoluciones_sin_fecha,
    }


def firma_area(datos: dict[str, Any], periodo: date, area: str) -> str:
    etiqueta = mes(periodo)
    campos = {
        "ventas": [
            ("pedidos", "creado_en"),
            ("entregas", "despacho__resuelto_en"),
            ("devoluciones", "resuelto_en"),
            ("sin_fecha", "fecha"),
        ],
        "produccion": [("lotes", "orden__creada_en"), ("avances", "recibido_en")],
        "materiales": [("reservas", "creada_en"), ("movimientos", "aplicado_en")],
        "compras": [("recepciones", "creada_en")],
    }
    seleccionado = {
        nombre: [f for f in datos[nombre] if mes(f[campo]) == etiqueta]
        for nombre, campo in campos[area]
    }
    if area == "ventas":
        seleccionado["devoluciones_sin_fecha"] = datos["devoluciones_sin_fecha"]
        pids = {f["id"] for f in seleccionado["pedidos"]}
        seleccionado["lineas"] = [f for f in datos["solicitudes"] if f["pedido_id"] in pids]
        seleccionado["ventanas"] = [
            f
            for f in datos["ventanas"]
            if f["inicio"] < desplazar_mes(periodo, 1) and f["fin"] >= periodo
        ]
        ids = (
            pids
            | {f["despacho__pedido_id"] for f in seleccionado["entregas"]}
            | {f["linea__despacho__pedido_id"] for f in seleccionado["devoluciones"]}
        )
        seleccionado["sinteticos"] = sorted(ids.intersection(datos["sinteticos"]))
    return huella(seleccionado)


def calidad(datos: dict[str, Any], desde: date, hasta: date) -> list[dict[str, Any]]:
    revisiones = RevisionHistorico.objects.filter(periodo__gte=desde, periodo__lte=hasta).order_by(
        "periodo", "area", "-pk"
    )
    ultimas: dict[tuple[date, str], RevisionHistorico] = {}
    for revision in revisiones:
        ultimas.setdefault((revision.periodo, revision.area), revision)
    filas = []
    periodo = desde
    demo = bool(getattr(settings, "ES_DEMO_LOCAL", False))
    while periodo <= hasta:
        areas = []
        for area, titulo in RevisionHistorico.Area.choices:
            r = ultimas.get((periodo, area))
            vigente = bool(r and r.huella == firma_area(datos, periodo, area))
            estado = (
                r.get_estado_display()
                if vigente and r
                else "Desactualizado"
                if r
                else "Sin revisión"
            )
            areas.append(
                {
                    "area": area,
                    "titulo": titulo,
                    "estado": estado,
                    "completo": bool(
                        vigente
                        and r
                        and r.estado == "completo"
                        and periodo < timezone.localdate().replace(day=1)
                    ),
                    "disponibilidad": bool(vigente and r and r.disponibilidad_revisada),
                    "revision": r.pk if r else None,
                    "fuente": r.fuente if r else "",
                    "huella": firma_area(datos, periodo, area),
                }
            )
        problemas = []
        if datos["devoluciones_sin_fecha"]:
            problemas.append(
                "Devoluciones aceptadas sin fecha de resolución: no se pueden atribuir a un mes; "
                "revisar antes de preparar ventas."
            )
        if any(mes(f["fecha"]) == mes(periodo) for f in datos["sin_fecha"]):
            problemas.append("Hay entregas sin fecha efectiva; no se incluyen en ventas.")
        if any(
            mes(f["creada_en"]) == mes(periodo)
            and f["sin_cubrir"] > f["conciliada_cantidad"] - f["repuesta"]
            for f in datos["reservas"]
        ):
            problemas.append("Material cortado sin existencia pendiente de conciliación.")
        if any(mes(f["orden__creada_en"]) == mes(periodo) for f in datos["lotes"]) and not any(
            mes(f["recibido_en"]) == mes(periodo) for f in datos["avances"]
        ):
            problemas.append("Lotes sin avances registrados en el mes; revisar trazabilidad.")
        if periodo >= timezone.localdate().replace(day=1):
            problemas.append("Mes en curso: información parcial.")
        if demo:
            problemas.append(
                "Entorno de demostración: datos sintéticos, excluidos de entrenamiento real."
            )
        if any(
            mes(f["creada_en"]) == mes(periodo)
            and (
                f["linea__orden__fecha_estimada"] < timezone.localdate(f["linea__orden__creada_en"])
                or timezone.localdate(f["creada_en"])
                < timezone.localdate(f["linea__orden__creada_en"])
            )
            for f in datos["recepciones"]
        ):
            problemas.append(
                "Recepciones con fechas inconsistentes; revisar antes de preparar los datos."
            )
        sinteticos_mes = set(datos["sinteticos"]).intersection(
            {p["id"] for p in datos["pedidos"] if mes(p["creado_en"]) == mes(periodo)}
            | {
                f["despacho__pedido_id"]
                for f in datos["entregas"]
                if mes(f["despacho__resuelto_en"]) == mes(periodo)
            }
            | {
                f["linea__despacho__pedido_id"]
                for f in datos["devoluciones"]
                if mes(f["resuelto_en"]) == mes(periodo)
            }
        )
        if sinteticos_mes and not demo:
            problemas.append("Pedidos sintéticos identificados y excluidos de ventas reales.")
        filas.append(
            {
                "periodo": periodo.isoformat(),
                "mes": mes(periodo),
                "areas": areas,
                "problemas": problemas,
                "preparado": all(a["completo"] for a in areas)
                and areas[0]["disponibilidad"]
                and not problemas
                and not sinteticos_mes,
                "demo": demo,
                "ventanas_declaradas": sum(
                    v["inicio"] < desplazar_mes(periodo, 1) and v["fin"] >= periodo
                    for v in datos["ventanas"]
                ),
            }
        )
        periodo = desplazar_mes(periodo, 1)
    return filas


@transaction.atomic
def revisar(
    *,
    usuario: Usuario,
    periodo: date,
    area: str,
    estado: str,
    fuente: str,
    motivo: str,
    disponibilidad_revisada: bool,
    clave: UUID,
) -> RevisionHistorico:
    exigir_dueno(usuario)
    fuente, motivo = fuente.strip(), motivo.strip()
    if (
        periodo.day != 1
        or periodo > timezone.localdate().replace(day=1)
        or area not in RevisionHistorico.Area.values
        or estado not in RevisionHistorico.Estado.values
    ):
        raise ValidationError("Indica un mes, área y estado válidos, sin fechas futuras.")
    if estado == "completo" and periodo == timezone.localdate().replace(day=1):
        raise ValidationError("El mes actual no se puede declarar completo.")
    if not fuente or not motivo or max(len(fuente), len(motivo)) > 200:
        raise ValidationError("Indica fuente y motivo, de hasta 200 caracteres.")
    parametros = {
        "usuario_id": usuario.pk,
        "periodo": periodo,
        "area": area,
        "estado": estado,
        "fuente": fuente,
        "motivo": motivo,
        "disponibilidad_revisada": disponibilidad_revisada,
    }
    anterior = RevisionHistorico.objects.filter(clave=clave).first()
    if anterior:
        if any(getattr(anterior, k) != v for k, v in parametros.items()):
            raise ValidationError("La clave pertenece a otra revisión.")
        return anterior
    datos = hechos(periodo, periodo)
    revision, creada = RevisionHistorico.objects.get_or_create(
        clave=clave, defaults={**parametros, "huella": firma_area(datos, periodo, area)}
    )
    if any(getattr(revision, k) != v for k, v in parametros.items()):
        raise ValidationError("La clave pertenece a otra revisión.")
    if creada:
        registrar(usuario, "revisar_historico", revision, motivo)
    return revision


@transaction.atomic
def registrar_ventana(
    *,
    usuario: Usuario,
    material_id: int,
    inicio: date,
    fin: date,
    fuente: str,
    motivo: str,
    clave: UUID,
) -> VentanaSinStock:
    exigir_dueno(usuario)
    fuente, motivo = fuente.strip(), motivo.strip()
    if (
        inicio > fin
        or fin > timezone.localdate()
        or not fuente
        or not motivo
        or max(len(fuente), len(motivo)) > 200
    ):
        raise ValidationError(
            "Revisa las fechas, la fuente y el motivo; no se admiten fechas futuras."
        )
    valores = {
        "usuario_id": usuario.pk,
        "material_id": material_id,
        "inicio": inicio,
        "fin": fin,
        "fuente": fuente,
        "motivo": motivo,
    }
    ventana, creada = VentanaSinStock.objects.get_or_create(clave=clave, defaults=valores)
    if any(getattr(ventana, k) != v for k, v in valores.items()):
        raise ValidationError("La clave pertenece a otro intervalo.")
    if creada:
        registrar(usuario, "registrar_sin_stock", ventana, motivo)
    return ventana
