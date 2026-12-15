from collections import defaultdict
from dataclasses import dataclass
from datetime import date, timedelta
from decimal import Decimal

from django.contrib.auth.decorators import login_required, permission_required
from django.core.exceptions import ValidationError
from django.db.models import Sum
from django.http import HttpRequest, HttpResponse
from django.shortcuts import render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_safe

from apps.catalogo.models import Material
from apps.produccion.avances import calcular_saldos
from apps.produccion.models import Defecto, Lote, RegistroAvance, ResolucionDefecto
from apps.produccion.tiempos_reales import tandas
from apps.ventas.models import EstadoPedido, Pedido
from motores.promesa import ConfiguracionPromesa, LotePlan, PedidoPlan

from .evaluacion import PlanEvaluacion
from .models import Estacion, ParametrosPlanificacion, TiempoEstandar
from .services import calendario_desde, parametros_vigentes, tiempos_completos, tiempos_vigentes


@login_required
@permission_required("planificacion.configurar_taller", raise_exception=True)
@require_safe
def recalibracion(request: HttpRequest) -> HttpResponse:
    hoy = timezone.localdate()
    desde = hoy - timedelta(days=90)
    avances = RegistroAvance.objects.filter(ocurrido_en__date__gte=desde)
    defectos = Defecto.objects.filter(ocurrido_en__date__gte=desde)
    mediciones = tandas(avances, defectos)
    lotes = {
        pk: (producto, orden)
        for pk, producto, orden in Lote.objects.filter(
            pk__in={tanda.lote_id for tanda in mediciones}
        ).values_list("pk", "linea_pedido__variante__producto_id", "orden_id")
    }
    agrupadas: dict[tuple[int, int], list] = defaultdict(list)
    for tanda in mediciones:
        agrupadas[tanda.estacion_id, lotes[tanda.lote_id][0]].append(tanda)
    vigentes: dict[tuple[int, int], TiempoEstandar] = {}
    for estandar in TiempoEstandar.objects.filter(
        vigente_desde__lte=hoy, estacion__activa=True
    ).select_related("estacion", "producto"):
        vigentes.setdefault((estandar.estacion_id, estandar.producto_id), estandar)
    filas = []
    for clave, estandar in vigentes.items():
        muestras = agrupadas[clave]
        cantidad = sum(tanda.cantidad for tanda in muestras)
        minutos = sum((tanda.minutos for tanda in muestras), Decimal(0))
        ordenes = len({lotes[tanda.lote_id][1] for tanda in muestras})
        estimada = (
            max(Decimal(0), minutos - ordenes * estandar.preparacion_min) * 100 / cantidad
            if cantidad
            else None
        )
        filas.append(
            (
                estandar.estacion.nombre,
                estandar.producto.codigo,
                len(muestras),
                cantidad,
                estandar.minutos_100u,
                round(estimada, 2)
                if estimada is not None and len(muestras) >= 3
                else "Muestra insuficiente",
            )
        )
    return render(
        request,
        "operacion.html",
        {
            "titulo": "Recalibración de tiempos",
            "volver": reverse("planificacion:configurar"),
            "descripcion": (
                "Últimos 90 días. La propuesta usa tandas completas del mismo día, "
                "descuenta la preparación estándar y exige al menos tres observaciones."
            ),
            "columnas": [
                "Estación",
                "Producto",
                "Tandas",
                "Correas procesadas",
                "Estándar min/100",
                "Propuesta min/100",
            ],
            "filas": filas,
        },
    )


ESTADOS_GANTT = (
    EstadoPedido.CONFIRMADO,
    EstadoPedido.EN_PRODUCCION,
    EstadoPedido.PARCIALMENTE_DESPACHADO,
)
MAX_PEDIDOS_GANTT = 30


@dataclass(frozen=True)
class EstacionActual:
    """Dónde está el trabajo real del pedido: la estación con correas en curso o la siguiente."""

    nombre: str
    en_curso: bool


@dataclass(frozen=True)
class FilaProgramacion:
    pedido: PedidoPlan
    inicio: date
    fin: date
    en_riesgo: bool
    lotes: tuple[LotePlan, ...]
    estacion: EstacionActual | None


@dataclass(frozen=True)
class Programacion:
    """Carga real por estación y programación del saldo por fabricar (HU-30).

    La usan la plantilla del Gantt y `GET /api/v1/programacion/`, para que ambas muestren
    exactamente lo mismo.
    """

    hoy: date
    cargas: list[tuple[str, int, int, int]]
    filas: list[FilaProgramacion]
    error: str
    limitado: bool
    atrasados: list[Pedido]


def programacion_taller() -> Programacion:
    hoy = timezone.localdate()
    estaciones = list(Estacion.objects.filter(activa=True))
    pedidos = list(
        Pedido.objects.filter(estado__in=ESTADOS_GANTT)
        .order_by("fecha_comprometida", "numero")
        .prefetch_related("lineas__variante__producto")[: MAX_PEDIDOS_GANTT + 1]
    )
    mostrados = pedidos[:MAX_PEDIDOS_GANTT]
    lotes = Lote.objects.filter(orden__pedido__in=mostrados)
    avances: dict[int, dict[tuple[int, str], int]] = defaultdict(dict)
    for lote, estacion, tipo, total in (
        RegistroAvance.objects.filter(lote__in=lotes)
        .values_list("lote_id", "estacion_id", "tipo")
        .annotate(total=Sum("cantidad"))
    ):
        avances[lote][estacion, tipo] = total
    defectos: dict[int, dict[int, int]] = defaultdict(dict)
    for lote, estacion, total in (
        Defecto.objects.filter(lote__in=lotes, resolucion=ResolucionDefecto.DESCARTAR)
        .values_list("lote_id", "estacion_id")
        .annotate(total=Sum("cantidad"))
    ):
        defectos[lote][estacion] = total
    cargas: dict[int, list[int]] = {e.pk: [0, 0, 0] for e in estaciones}
    producido: dict[int, int] = defaultdict(int)
    # Por pedido y estación: correas en curso y por iniciar de sus lotes reales.
    trabajo: dict[int, dict[int, list[int]]] = defaultdict(dict)
    for pk, linea_id, pedido_id, cantidad in lotes.values_list(
        "pk", "linea_pedido_id", "linea_pedido__pedido_id", "cantidad"
    ):
        saldos = calcular_saldos(cantidad, estaciones, avances[pk], defectos[pk])
        if saldos:
            # Las correas descartadas se reponen: solo cuentan las terminadas al final.
            producido[linea_id] += saldos[-1].terminadas
        for saldo in saldos:
            carga = cargas[saldo.estacion.pk]
            carga[0] += saldo.pendientes_de_inicio
            carga[1] += saldo.en_curso
            carga[2] += saldo.terminadas
            del_pedido = trabajo[pedido_id].setdefault(saldo.estacion.pk, [0, 0])
            del_pedido[0] += saldo.en_curso
            del_pedido[1] += saldo.pendientes_de_inicio
    cola = []
    for pedido in mostrados:
        lineas = tuple(
            (linea.variante.producto.codigo, restante)
            for linea in pedido.lineas.all()
            if (restante := linea.cantidad - max(producido[linea.pk], linea.cantidad_entregada)) > 0
        )
        if lineas:
            cola.append(
                PedidoPlan(
                    pedido.numero, lineas, pedido.fecha_comprometida, prioridad=pedido.prioridad
                )
            )
    id_por_numero = {pedido.numero: pedido.pk for pedido in mostrados}
    filas = []
    error = ""
    if cola:
        tiempos = tiempos_vigentes(hoy)
        parametros = ParametrosPlanificacion.vigentes()
        tope = (
            Material.objects.filter(codigo="HEB-FRA").values_list("tope_mensual", flat=True).first()
        )
        if tiempos_completos(tiempos, {codigo: cant for p in cola for codigo, cant in p.lineas}):
            plan = PlanEvaluacion(
                cola,
                tiempos,
                parametros_vigentes(parametros),
                calendario_desde(hoy),
                ConfiguracionPromesa(
                    parametros.inicio_jornada,
                    parametros.lote_max,
                    parametros.secado_horas,
                    parametros.corte_secado,
                    int(tope) if tope is not None else 200,
                ),
                timezone.localtime().replace(tzinfo=None),
            )
            try:
                resultados = plan.calcular(cola)
            except ValidationError as exc:
                error = exc.messages[0]
            else:
                for pedido_plan in cola:
                    resultado = resultados[pedido_plan.numero]
                    fin = resultado.fecha_entrega
                    filas.append(
                        FilaProgramacion(
                            pedido_plan,
                            min(lote.inicio.date() for lote in resultado.lotes),
                            fin,
                            bool(pedido_plan.fecha and fin > pedido_plan.fecha),
                            resultado.lotes,
                            _estacion_actual(
                                estaciones, trabajo.get(id_por_numero[pedido_plan.numero], {})
                            ),
                        )
                    )
        else:
            error = "Completa los tiempos estándar para programar la cola."
    return Programacion(
        hoy=hoy,
        cargas=[(e.nombre, cargas[e.pk][0], cargas[e.pk][1], cargas[e.pk][2]) for e in estaciones],
        filas=filas,
        error=error,
        limitado=len(pedidos) > MAX_PEDIDOS_GANTT,
        atrasados=[
            pedido
            for pedido in mostrados
            if pedido.fecha_comprometida and pedido.fecha_comprometida < hoy
        ],
    )


def _estacion_actual(
    estaciones: list[Estacion], trabajo: dict[int, list[int]]
) -> EstacionActual | None:
    """Primera estación con correas en curso; si no hay, la primera con correas por iniciar."""
    for indice, nombre in ((0, True), (1, False)):
        for estacion in estaciones:
            if trabajo.get(estacion.pk, [0, 0])[indice] > 0:
                return EstacionActual(estacion.nombre, en_curso=nombre)
    return None


@login_required
@permission_required("planificacion.configurar_taller", raise_exception=True)
@require_safe
def gantt(request: HttpRequest) -> HttpResponse:
    programacion = programacion_taller()
    fechas = [programacion.hoy + timedelta(days=i) for i in range(14)]
    return render(
        request,
        "planificacion/gantt.html",
        {
            "fechas": fechas,
            "filas": [
                (
                    fila.pedido,
                    fila.fin,
                    fila.en_riesgo,
                    [fila.inicio <= dia <= fila.fin for dia in fechas],
                )
                for fila in programacion.filas
            ],
            "error": programacion.error,
            "limitado": programacion.limitado,
            "cargas": programacion.cargas,
            "atrasados": programacion.atrasados,
        },
    )
