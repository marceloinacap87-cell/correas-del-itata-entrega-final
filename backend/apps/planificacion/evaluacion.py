"""Arma y guarda la evaluación interna sin reservar ni aprobar (HU-23)."""

from collections import defaultdict
from dataclasses import dataclass, replace
from datetime import date, datetime, timedelta
from decimal import ROUND_CEILING, Decimal

from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction
from django.db.models import Q
from django.utils import timezone

from apps.catalogo.models import Material
from apps.catalogo.services import MaterialesPedido, materiales_de_pedido
from apps.compras.models import EstadoCompra, LineaCompra, ProveedorMaterial
from apps.cuentas.models import Usuario
from apps.cuentas.services import registrar
from apps.ventas.models import EstadoPedido, LineaPedido, Pedido
from motores.capacidad import Calendario, Parametros, SinCapacidadError, Tiempo
from motores.promesa import ConfiguracionPromesa, PedidoPlan, ResultadoPromesa, programar

from .models import Estacion, ParametrosPlanificacion
from .services import calendario_desde, parametros_vigentes, tiempos_completos, tiempos_vigentes

ESTADOS_PROGRAMADOS = (
    EstadoPedido.APROBADO,
    EstadoPedido.CONFIRMADO,
    EstadoPedido.EN_PRODUCCION,
    EstadoPedido.PARCIALMENTE_DESPACHADO,
)
ESTADOS_EVALUABLES = (EstadoPedido.PENDIENTE_REVISION, EstadoPedido.EVALUADO)
# CU-08: se simula adelantar un pedido por evaluar o uno ya programado (CA-04 usa el pedido
# confirmado de CL-02). Evaluar y guardar la fecha sigue limitado a ESTADOS_EVALUABLES.
ESTADOS_SIMULABLES = ESTADOS_EVALUABLES + ESTADOS_PROGRAMADOS


@dataclass(frozen=True)
class PlanEvaluacion:
    cola: list[PedidoPlan]
    tiempos: list[Tiempo]
    parametros: Parametros
    calendario: Calendario
    configuracion: ConfiguracionPromesa
    ahora: datetime

    def calcular(self, cola: list[PedidoPlan]) -> dict[int, ResultadoPromesa]:
        try:
            return programar(
                cola, self.tiempos, self.parametros, self.calendario, self.configuracion, self.ahora
            )
        except (ValueError, SinCapacidadError) as error:
            raise ValidationError(str(error)) from error


@dataclass(frozen=True)
class ImpactoUrgencia:
    numero: int
    fecha_base: date
    fecha_urgente: date
    cambio_dias: int
    fuera_de_fecha: bool


def explicar_limitante(
    limitante: str, inicio_por_carga: datetime | None = None, nombre_recurso: str | None = None
) -> str:
    """Traduce el código del factor limitante del motor a un texto para el dueño."""
    tipo, _, referencia = limitante.partition(":")
    if tipo == "capacidad":
        etiqueta = "Carga de trabajo de un recurso del taller"
        clave = referencia[1:]
        if nombre_recurso is None and clave.isascii() and clave.isdecimal() and len(clave) <= 19:
            if referencia.startswith("u"):
                nombre_recurso = (
                    Usuario.objects.filter(pk=clave).values_list("nombre", flat=True).first()
                )
            elif referencia.startswith("e"):
                nombre_recurso = (
                    Estacion.objects.filter(pk=clave).values_list("nombre", flat=True).first()
                )
        if nombre_recurso:
            etiqueta = (
                f"Carga de trabajo de {nombre_recurso} (operario)"
                if referencia.startswith("u")
                else f"Carga de trabajo en la estación {nombre_recurso}"
            )
        if inicio_por_carga is not None:
            etiqueta += (
                f". Inicio previsto de la operación el {inicio_por_carga:%d-%m-%Y a las %H:%M}"
            )
        return etiqueta
    return {
        "material": f"Disponibilidad de material · {referencia}",
        "secado": "Espera por secado después del teñido",
        "tope_fragua": "Tope mensual de hebillas de fragua",
        "calendario": "Duración de las operaciones y días hábiles",
    }.get(tipo, "")


def _disponibilidad(
    pedido: Pedido,
    hoy: date,
    meses_peak: frozenset[int],
    respaldo: ProveedorMaterial | None = None,
    materiales: MaterialesPedido | None = None,
) -> tuple[date, str]:
    # Quien compara varias ofertas pasa los materiales ya calculados para no releerlos.
    if materiales is None:
        materiales = materiales_de_pedido(pedido)
    if materiales is None or materiales.sin_lista or not materiales.lineas:
        raise ValidationError("Completa las listas de materiales antes de evaluar el pedido.")
    faltantes = {fila.material.pk: fila for fila in materiales.lineas if fila.faltante > 0}
    llegadas: dict[int, list[tuple[date, Decimal]]] = defaultdict(list)
    for linea in (
        LineaCompra.objects.filter(
            material_id__in=faltantes,
            orden__estado__in=(EstadoCompra.EMITIDA, EstadoCompra.PARCIAL),
            orden__fecha_estimada__gte=hoy,
        )
        .select_related("orden")
        .order_by("orden__fecha_estimada", "pk")
    ):
        llegadas[linea.material_id].append((linea.orden.fecha_estimada, linea.pendiente))
    ofertas: dict[int, ProveedorMaterial] = {}
    for opcion in ProveedorMaterial.objects.filter(material_id__in=faltantes).order_by(
        "es_respaldo", "precio_neto", "pk"
    ):
        ofertas.setdefault(opcion.material_id, opcion)
    desde, limitante = hoy, ""
    for material_id, fila in faltantes.items():
        saldo = fila.faltante
        if respaldo is not None and respaldo.material_id == material_id:
            fecha = llegada_proveedor(respaldo, hoy, meses_peak)
            if fecha >= desde:
                desde, limitante = fecha, fila.material.codigo
            continue
        for llegada, cantidad in llegadas[material_id]:
            saldo -= cantidad
            if saldo <= 0:
                fecha = llegada
                break
        else:
            oferta = ofertas.get(material_id)
            if oferta is None:
                raise ValidationError(
                    f"Falta stock de {fila.material.codigo} y no hay proveedor configurado."
                )
            # La compra estimada cubre el faltante completo si el tránsito existente no alcanza.
            fecha = llegada_proveedor(oferta, hoy, meses_peak)
        if fecha >= desde:
            desde, limitante = fecha, fila.material.codigo
    return desde, limitante


def llegada_proveedor(oferta: ProveedorMaterial, hoy: date, meses_peak: frozenset[int]) -> date:
    normal = hoy + timedelta(days=oferta.plazo_dias)
    return hoy + timedelta(days=oferta.plazo_peak_dias) if normal.month in meses_peak else normal


def cantidad_compra(faltante: Decimal, lote: Decimal) -> Decimal:
    return (faltante / lote).to_integral_value(rounding=ROUND_CEILING) * lote


def _armar_plan(pedido: Pedido, *, simulacion: bool = False) -> PlanEvaluacion:
    """Cola programada más el pedido indicado.

    Un pedido por evaluar entra con su fecha solicitada y espera los materiales que le faltan.
    Uno ya programado (solo al simular, `simulacion=True`) entra como el resto de la cola: con
    su fecha comprometida y sin espera de material, porque sus materiales ya están reservados.
    """
    if pedido.estado not in (ESTADOS_SIMULABLES if simulacion else ESTADOS_EVALUABLES):
        raise ValidationError(
            "Solo se pueden simular pedidos por evaluar o ya programados."
            if simulacion
            else "Solo se pueden evaluar pedidos pendientes o ya evaluados."
        )
    programado = pedido.estado in ESTADOS_PROGRAMADOS
    ahora = timezone.localtime().replace(tzinfo=None)
    hoy = ahora.date()
    fila_config = ParametrosPlanificacion.objects.filter(pk=1).first() or ParametrosPlanificacion()
    parametros = parametros_vigentes(fila_config)
    tiempos = tiempos_vigentes(hoy)
    desde, limitante = (
        (None, "") if programado else _disponibilidad(pedido, hoy, parametros.meses_peak)
    )
    lineas: dict[int, list[tuple[str, int]]] = defaultdict(list)
    cabeceras = {}
    # Une las líneas programadas y las del pedido a evaluar en una sola lectura; un pedido
    # programado cumple ambas condiciones, pero cada línea sale una sola vez.
    filas = (
        LineaPedido.objects.filter(Q(pedido__estado__in=ESTADOS_PROGRAMADOS) | Q(pedido=pedido))
        .select_related("pedido__cliente", "variante__producto")
        .order_by("pedido_id", "pk")
    )
    for linea in filas:
        cantidad = linea.cantidad - linea.cantidad_entregada
        if cantidad > 0:
            cabeceras[linea.pedido_id] = linea.pedido
            lineas[linea.pedido_id].append((linea.variante.producto.codigo, cantidad))
    productos = {producto: cantidad for grupo in lineas.values() for producto, cantidad in grupo}
    if pedido.pk not in lineas or not tiempos_completos(tiempos, productos):
        raise ValidationError("Faltan líneas pendientes o tiempos estándar para evaluar la cola.")
    cola = [
        PedidoPlan(
            numero=p.numero,
            lineas=tuple(lineas[p.pk]),
            fecha=pedido.fecha_solicitada
            if p.pk == pedido.pk and not programado
            else p.fecha_comprometida,
            categoria=p.cliente.categoria,
            prioridad=p.prioridad,
            material_desde=desde if p.pk == pedido.pk else None,
            material_limitante=limitante if p.pk == pedido.pk else "",
        )
        for p in cabeceras.values()
    ]
    tope = Material.objects.filter(codigo="HEB-FRA").values_list("tope_mensual", flat=True).first()
    configuracion = ConfiguracionPromesa(
        fila_config.inicio_jornada,
        fila_config.lote_max,
        fila_config.secado_horas,
        fila_config.corte_secado,
        int(tope) if tope is not None else 200,
    )
    return PlanEvaluacion(cola, tiempos, parametros, calendario_desde(hoy), configuracion, ahora)


def simular_urgencia(*, usuario: Usuario, numero: int) -> list[ImpactoUrgencia]:
    """Compara la cola normal y la urgente sin escribir pedidos, fechas ni bitácora."""
    if not usuario.has_perm("planificacion.simular_urgencias"):
        raise PermissionDenied
    pedido = Pedido.objects.for_user(usuario).get(numero=numero)
    return comparar_urgencia(_armar_plan(pedido, simulacion=True), numero)[0]


def comparar_urgencia(plan: PlanEvaluacion, numero: int) -> tuple[list[ImpactoUrgencia], int]:
    """Impactos de dar al pedido la prioridad más alta y la prioridad que recibiría.

    Lo usan la simulación (que no guarda) y su aplicación (`urgencias.aplicar_urgencia`), para que
    ambas calculen exactamente lo mismo.
    """
    base = plan.calcular(plan.cola)
    mayor = max(p.prioridad for p in plan.cola) + 1
    urgente = plan.calcular(
        [replace(p, prioridad=mayor) if p.numero == numero else p for p in plan.cola]
    )
    impactos = []
    for p in sorted(plan.cola, key=lambda p: p.numero):
        fecha_base = base[p.numero].fecha_entrega
        fecha_urgente = urgente[p.numero].fecha_entrega
        if fecha_base != fecha_urgente or p.numero == numero:
            impactos.append(
                ImpactoUrgencia(
                    p.numero,
                    fecha_base,
                    fecha_urgente,
                    (fecha_urgente - fecha_base).days,
                    p.numero != numero and p.fecha is not None and fecha_urgente > p.fecha,
                )
            )
    return impactos, mayor


@transaction.atomic
def evaluar_pedido(*, usuario: Usuario, numero: int) -> ResultadoPromesa:
    if not usuario.has_perm("ventas.evaluar_pedido"):
        raise PermissionDenied
    pedido = Pedido.objects.for_user(usuario).select_for_update().get(numero=numero)
    plan = _armar_plan(pedido)
    resultado = plan.calcular(plan.cola)[numero]
    if (
        pedido.estado != EstadoPedido.EVALUADO
        or pedido.fecha_sugerida != resultado.fecha_entrega
        or pedido.limitante != resultado.limitante
    ):
        pedido.estado = EstadoPedido.EVALUADO
        pedido.fecha_sugerida = resultado.fecha_entrega
        pedido.limitante = resultado.limitante
        pedido.save(update_fields=["estado", "fecha_sugerida", "limitante"])
        registrar(usuario, "evaluar_pedido", pedido, f"Fecha {resultado.fecha_entrega:%d-%m-%Y}")
    return resultado
