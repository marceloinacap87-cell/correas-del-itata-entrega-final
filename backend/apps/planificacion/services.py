"""Servicios de planificación: arman las entradas del motor de capacidad desde la base de datos.

La estimación del portal (HU-03) es gruesa y no persiste nada. En I3 la reemplaza el motor de
promesa (HU-23).
"""

from collections import defaultdict
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import date
from typing import Any

import holidays
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction
from django.db.models import F, Q, Sum
from django.utils import timezone

from apps.cuentas.models import Usuario
from apps.cuentas.services import registrar
from apps.ventas.models import EstadoPedido, LineaPedido
from motores import capacidad as motor

from .estaciones import PERMISO, guardar_estacion
from .models import Calendario, Estacion, ParametrosPlanificacion, TiempoEstandar

# Estados que ocupan capacidad. `evaluado` entra porque ya tiene una fecha propuesta al cliente
# (D-18); `pendiente_revision` no, porque aún no se ha revisado.
ESTADOS_EN_COLA = (
    EstadoPedido.EVALUADO,
    EstadoPedido.APROBADO,
    EstadoPedido.CONFIRMADO,
    EstadoPedido.EN_PRODUCCION,
    EstadoPedido.PARCIALMENTE_DESPACHADO,
)
SIN_DATOS = "Aún no podemos estimar una fecha. La empresa te la propondrá al revisar."
MUY_GRANDE = (
    "Tu pedido es grande para estimarlo en línea. La empresa te propondrá una fecha al revisarlo."
)
# Cubre el tope de búsqueda del motor: 730 días hábiles son unos 2,9 años desde hoy, así que
# hacen falta el año en curso y los tres siguientes.
ANOS_DE_FERIADOS = 4


@dataclass(frozen=True)
class EstimacionPortal:
    """Fecha estimada que se muestra en el carro del portal (HU-03)."""

    fecha_entrega: date
    dias_habiles: int
    explicacion: str


def recurso_de(estacion: Estacion) -> str:
    """Clave del recurso que agrupa la carga en el motor.

    `u{id}` es la persona responsable, de modo que todas sus estaciones suman a la misma carga;
    `e{id}` es una estación sin responsable, que se trata como un recurso propio.
    """
    return f"u{estacion.responsable_id}" if estacion.responsable_id else f"e{estacion.pk}"


# Alias del nombre anterior: otros modulos lo siguen importando asi.
_recurso = recurso_de


def tiempos_vigentes(hoy: date) -> list[motor.Tiempo]:
    """Último tiempo vigente por estación activa y producto."""
    vistos: set[tuple[int, int]] = set()
    tiempos: list[motor.Tiempo] = []
    filas = (
        TiempoEstandar.objects.filter(estacion__activa=True, vigente_desde__lte=hoy)
        .select_related("estacion__responsable", "producto")
        .order_by("estacion__orden", "producto__codigo", "-vigente_desde")
    )
    for fila in filas:
        llave = (fila.estacion_id, fila.producto_id)
        if llave in vistos:
            continue
        vistos.add(llave)
        tiempos.append(
            motor.Tiempo(
                estacion=fila.estacion.nombre,
                orden=fila.estacion.orden,
                recurso=recurso_de(fila.estacion),
                producto=fila.producto.codigo,
                minutos_100u=fila.minutos_100u,
                preparacion_min=fila.preparacion_min,
                nombre_recurso=(
                    fila.estacion.responsable.nombre
                    if fila.estacion.responsable
                    else fila.estacion.nombre
                ),
            )
        )
    return tiempos


def parametros_vigentes(fila: ParametrosPlanificacion | None = None) -> motor.Parametros:
    """Parámetros de la fila única de planificación, en el formato del motor."""
    fila = fila or ParametrosPlanificacion.vigentes()
    return motor.Parametros(
        jornada_minutos=fila.jornada_minutos,
        eficiencia=fila.eficiencia,
        dias_despacho=fila.dias_despacho,
        cupo_consumidores_semana=fila.cupo_consumidores_semana,
        cupo_consumidores_peak=fila.cupo_consumidores_peak,
        meses_peak=fila.lista_meses_peak(),
    )


def calendario_desde(hoy: date) -> motor.Calendario:
    """Feriados de Chile de los próximos ANOS_DE_FERIADOS años y las excepciones registradas."""
    anos = range(hoy.year, hoy.year + ANOS_DE_FERIADOS)
    feriados = frozenset(holidays.country_holidays("CL", years=list(anos)))
    excepciones: dict[tuple[date, str | None], int] = {}
    filas = (
        Calendario.objects.filter(fecha__gte=hoy)
        .filter(Q(estacion__isnull=True) | Q(estacion__activa=True))
        .select_related("estacion")
    )
    for fila in filas:
        recurso = recurso_de(fila.estacion) if fila.estacion else None
        llave = (fila.fecha, recurso)
        # Dos estaciones de la misma persona el mismo día: manda la más restrictiva.
        excepciones[llave] = min(
            excepciones.get(llave, fila.minutos_disponibles), fila.minutos_disponibles
        )
    return motor.Calendario(feriados=feriados, excepciones=excepciones)


def cola_comprometida() -> list[motor.Trabajo]:
    """Correas pendientes (pedidas menos entregadas) de los pedidos comprometidos."""
    filas = (
        LineaPedido.objects.filter(pedido__estado__in=ESTADOS_EN_COLA)
        .values("pedido_id", "variante__producto__codigo")
        .annotate(pendiente=Sum(F("cantidad") - F("cantidad_entregada")))
        .order_by("pedido_id")
    )
    por_pedido: dict[int, dict[str, int]] = defaultdict(dict)
    for fila in filas:
        if fila["pendiente"] > 0:
            por_pedido[fila["pedido_id"]][fila["variante__producto__codigo"]] = fila["pendiente"]
    return [motor.Trabajo(correas) for _, correas in sorted(por_pedido.items()) if correas]


def tiempos_completos(tiempos: list[motor.Tiempo], correas_por_producto: Mapping[str, int]) -> bool:
    """Cada producto del carro debe tener tiempo en todas las estaciones activas.

    Si falta alguno, esa carga se perdería en silencio y la fecha saldría optimista. Se compara
    por nombre de estación, porque es lo que `motor.Tiempo` conserva.
    """
    activas = set(Estacion.objects.filter(activa=True).values_list("nombre", flat=True))
    if not activas:
        return False
    por_producto: dict[str, set[str]] = defaultdict(set)
    for tiempo in tiempos:
        por_producto[tiempo.producto].add(tiempo.estacion)
    return all(por_producto.get(producto, set()) >= activas for producto in correas_por_producto)


def estimar_para_carro(
    correas_por_producto: Mapping[str, int], hoy: date
) -> tuple[EstimacionPortal | None, str | None]:
    """Fecha estimada para el carro del portal, o (None, motivo) si no se puede estimar."""
    if not correas_por_producto:
        return None, "Agrega correas para ver una fecha estimada."
    tiempos = tiempos_vigentes(hoy)
    if not tiempos_completos(tiempos, correas_por_producto):
        return None, SIN_DATOS
    try:
        estimacion = motor.estimar_entrega(
            motor.Trabajo(dict(correas_por_producto)),
            cola_comprometida(),
            tiempos,
            parametros_vigentes(),
            calendario_desde(hoy),
            hoy,
        )
    except motor.SinCapacidadError:
        return None, MUY_GRANDE
    except ValueError:
        return None, SIN_DATOS
    return (
        EstimacionPortal(
            fecha_entrega=estimacion.fecha_entrega,
            dias_habiles=estimacion.dias_habiles,
            # La plantilla agrega que es una estimación y que la fecha real se confirma después.
            explicacion=(
                "Considera los pedidos que ya están en el taller, los días hábiles y los feriados."
            ),
        ),
        None,
    )


# --- Configuracion del taller (estaciones, tiempos estandar y calendario).
# Toda escritura de configuracion toma primero el bloqueo de la fila unica de parametros, de modo
# que los cambios y sus reenvios se aplican en un unico orden.


def bloquear_configuracion(usuario: Usuario) -> None:
    """Serializa los cambios de configuración del taller; el llamador mantiene la transacción."""
    if not usuario.has_perm(PERMISO):
        raise PermissionDenied
    ParametrosPlanificacion.objects.select_for_update().get_or_create(pk=1)


@transaction.atomic
def configurar_estacion(usuario: Usuario, estacion: Estacion) -> Estacion:
    """Guarda la estación bajo el bloqueo de configuración (ver `guardar_estacion`)."""
    bloquear_configuracion(usuario)
    return guardar_estacion(usuario=usuario, estacion=estacion)


@transaction.atomic
def guardar_tiempo(usuario: Usuario, datos: Mapping[str, Any]) -> TiempoEstandar:
    """Crea o actualiza el tiempo estándar de estación, producto y fecha de vigencia.

    Solo registra en la bitácora cuando el tiempo es nuevo o cambian sus minutos.
    """
    bloquear_configuracion(usuario)
    tiempo, creado = TiempoEstandar.objects.get_or_create(
        estacion=datos["estacion"],
        producto=datos["producto"],
        vigente_desde=datos["vigente_desde"],
        defaults={
            "minutos_100u": datos["minutos_100u"],
            "preparacion_min": datos["preparacion_min"],
        },
    )
    anterior = (tiempo.minutos_100u, tiempo.preparacion_min)
    nuevo = (datos["minutos_100u"], datos["preparacion_min"])
    if creado or anterior != nuevo:
        if not creado:
            tiempo.minutos_100u, tiempo.preparacion_min = nuevo
            tiempo.save(update_fields=["minutos_100u", "preparacion_min"])
        detalle = f"{nuevo[0]} min/100, preparación {nuevo[1]}"
        if not creado:
            detalle += f" (antes {anterior[0]} y {anterior[1]})"
        registrar(usuario, "configurar_tiempo", tiempo, f"{datos['motivo']}. {detalle}")
    return tiempo


@transaction.atomic
def guardar_excepcion(usuario: Usuario, datos: Mapping[str, Any]) -> Calendario:
    """Crea o actualiza la excepción de calendario de una estación (o del taller) en una fecha.

    Lanza `ValidationError` en el campo `minutos_disponibles` si la jornada pasaría de la
    medianoche desde la hora de inicio vigente.
    """
    bloquear_configuracion(usuario)
    inicio = ParametrosPlanificacion.vigentes().inicio_jornada
    maximo = 1440 - inicio.hour * 60 - inicio.minute - bool(inicio.second or inicio.microsecond)
    minutos, motivo = datos["minutos_disponibles"], datos["motivo"]
    if minutos > maximo:
        raise ValidationError({"minutos_disponibles": "La jornada debe terminar ese mismo día."})
    excepcion, creada = Calendario.objects.get_or_create(
        estacion=datos["estacion"],
        fecha=datos["fecha"],
        defaults={"minutos_disponibles": minutos, "motivo": motivo},
    )
    if creada or (excepcion.minutos_disponibles, excepcion.motivo) != (minutos, motivo):
        if not creada:
            excepcion.minutos_disponibles, excepcion.motivo = minutos, motivo
            excepcion.save(update_fields=["minutos_disponibles", "motivo"])
        registrar(usuario, "configurar_calendario", excepcion, f"{motivo}. {minutos} min")
    return excepcion


@transaction.atomic
def quitar_excepcion(usuario: Usuario, excepcion_id: int) -> bool:
    """Retira una excepción de hoy en adelante. Devuelve False si ya no estaba disponible."""
    bloquear_configuracion(usuario)
    excepcion = Calendario.objects.filter(pk=excepcion_id, fecha__gte=timezone.localdate()).first()
    if excepcion is None:
        return False
    alcance = excepcion.estacion_id or "taller"
    registrar(
        usuario,
        "quitar_excepcion",
        excepcion,
        f"{excepcion.fecha:%d-%m-%Y} · estación {alcance} · {excepcion.motivo}",
    )
    excepcion.delete()
    return True
