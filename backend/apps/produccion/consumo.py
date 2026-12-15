"""Liquida la reserva de materiales al procesar unidades en corte."""

from decimal import ROUND_DOWN, Decimal
from uuid import NAMESPACE_URL, uuid4, uuid5

from django.core.exceptions import ValidationError
from django.db.models import Sum
from django.utils import timezone

from apps.catalogo.models import Material
from apps.compras.alertas import alertar_faltante_reserva
from apps.cuentas.services import registrar
from apps.inventario.disponible import disponible_real, para_mostrar
from apps.inventario.models import EstadoReserva, MovimientoInventario, Reserva, TipoMovimiento
from apps.inventario.reservas import CENTESIMA, distribuir_reserva

from .models import Defecto, Lote, RegistroAvance, ResolucionDefecto, TipoAvance


def liquidar_corte(lote: Lote, avance: RegistroAvance, primera_estacion_id: int) -> None:
    """El pedido está bloqueado y el término de corte acaba de registrarse en la transacción.

    Solo los términos de corte consumen material. Un descarte no libera la reserva: la correa
    descartada se vuelve a cortar (su material sigue siendo necesidad del pedido) y la merma
    medida ya registró la pérdida real. Por eso las correas cortadas de un lote pueden superar
    la distribución original: cada correa adicional pide su parte como cualquier otra.
    """
    orden = lote.orden
    if avance.estacion_id != (orden.estacion_corte_id or primera_estacion_id):
        return
    # Bloqueos en el orden de todo el sistema: pedido (ya tomado), materiales por pk y luego
    # reservas por pk. Las reservas se leen recién bloqueadas: una recepción concurrente pudo
    # reponerlas (`conciliar_faltantes` bloquea material y reservas, no el pedido).
    estados = (EstadoReserva.VIGENTE, EstadoReserva.CONSUMIDA)
    candidatas = Reserva.objects.filter(pedido_id=orden.pedido_id, estado__in=estados)
    bloqueados = {
        material.pk: material
        for material in Material.objects.select_for_update()
        .filter(pk__in=candidatas.values("material_id"))
        .order_by("pk")
    }
    # La reserva vigente del material; si ya se consumió entera, la última consumida, para
    # que un recorte posterior use la misma regla (stock libre y luego `sin_cubrir`).
    por_material: dict[int, Reserva] = {}
    for reserva in candidatas.select_for_update().order_by("pk"):
        reserva.material = bloqueados[reserva.material_id]
        actual = por_material.get(reserva.material_id)
        if actual is None or actual.estado != EstadoReserva.VIGENTE:
            por_material[reserva.material_id] = reserva
    reservas = list(por_material.values())
    if not reservas:
        return
    if orden.estacion_corte_id is None:
        orden.estacion_corte_id = primera_estacion_id
        orden.save(update_fields=["estacion_corte"])
    if any(not reserva.distribucion for reserva in reservas):
        _recuperar_distribucion(lote, reservas)

    lotes = orden.lotes.filter(linea_pedido_id=lote.linea_pedido_id)
    procesadas = RegistroAvance.objects.filter(
        lote__in=lotes, estacion_id=avance.estacion_id, tipo=TipoAvance.TERMINO
    ).aggregate(total=Sum("cantidad", default=0))["total"]
    reposiciones = Defecto.objects.filter(
        lote__in=lotes, resolucion=ResolucionDefecto.DESCARTAR
    ).aggregate(total=Sum("cantidad", default=0))["total"]
    # M5: el requerimiento de cada término sale de la distribución original. La reserva cubre
    # hasta su saldo pendiente. Lo que no alcanza (porque una merma descontó parte de la
    # reserva o porque se recortan correas descartadas) se corta con stock libre real del
    # material, si lo hay, y solo el resto se acumula en `sin_cubrir`; nunca se baja el
    # reservado de otros pedidos ni se bloquea al operario.
    cambios: dict[int, tuple[Reserva, Decimal, Decimal]] = {}
    for reserva in reservas:
        asignacion = reserva.distribucion.get(str(lote.linea_pedido_id))
        if asignacion is None:
            continue
        correas, asignada = asignacion
        if procesadas > correas + reposiciones:
            raise ValidationError("La cantidad procesada supera la distribución de la reserva.")
        total_linea = Decimal(asignada)
        despues = (total_linea * procesadas / correas).quantize(CENTESIMA, rounding=ROUND_DOWN)
        antes = (total_linea * (procesadas - avance.cantidad) / correas).quantize(
            CENTESIMA, rounding=ROUND_DOWN
        )
        requerido = despues - antes
        if requerido:
            cubierto = min(requerido, max(reserva.pendiente, Decimal(0)))
            cambios[reserva.material_id] = (reserva, cubierto, requerido - cubierto)
    con_faltante_nuevo: list[Material] = []
    for material in (bloqueados[pk] for pk in sorted(cambios)):
        reserva, cantidad, excedente = cambios[material.pk]
        if cantidad:
            _liquidar_reserva(material, reserva, avance, cantidad)
        campos = ["consumida", "sin_cubrir", "recuperada", "estado"]
        if excedente and _cubrir_excedente(material, reserva, avance, excedente):
            con_faltante_nuevo.append(material)
            # Solo se escribe la conciliación al reabrirla: otra transacción pudo conciliar
            # esta reserva mientras se esperaba el bloqueo del material.
            campos += ["conciliada_en", "conciliada_por", "conciliada_referencia"]
        if not reserva.pendiente and not reserva.por_cortar:
            reserva.estado = (
                EstadoReserva.CONSUMIDA
                if reserva.consumida or reserva.descontada
                else EstadoReserva.LIBERADA
            )
        reserva.save(update_fields=campos)
    for material in con_faltante_nuevo:
        alertar_faltante_reserva(material)


def _liquidar_reserva(
    material: Material, reserva: Reserva, avance: RegistroAvance, cantidad: Decimal
) -> None:
    """Consume la parte del término de corte que cubre la reserva del pedido."""
    if material.stock_reservado < cantidad:
        raise ValidationError(f"El stock reservado de {material.codigo} es insuficiente.")
    material.stock_reservado -= cantidad
    reserva.consumida += cantidad
    material.stock_fisico -= cantidad
    MovimientoInventario.objects.create(
        material=material,
        usuario=avance.usuario,
        tipo=TipoMovimiento.CONSUMO,
        cantidad=-cantidad,
        referencia=f"Avance de corte {avance.pk}",
        clave_operacion=uuid4(),
        aplicado_en=timezone.now(),
    )
    material.save(update_fields=["stock_reservado", "stock_fisico"])
    registrar(
        avance.usuario,
        "consumir_reserva",
        reserva,
        f"{material.codigo} · {cantidad} · evento {avance.pk}",
    )


def _cubrir_excedente(
    material: Material, reserva: Reserva, avance: RegistroAvance, excedente: Decimal
) -> bool:
    """Resuelve el requerimiento que la reserva ya no cubre. Devuelve True si quedó sin cubrir.

    Se consume del stock libre real del material (disponible real: físico menos reservado
    menos lo ya cortado sin existencia) con un movimiento de consumo cuya clave deriva del
    avance; lo que ni así alcanza se acumula en `sin_cubrir`, sin bajar el físico, y reabre
    una conciliación anterior.
    """
    libre = min(excedente, para_mostrar(disponible_real(material)))
    if libre:
        clave = uuid5(NAMESPACE_URL, f"consumo-libre:avance:{avance.pk}:material:{material.pk}")
        if not MovimientoInventario.objects.filter(clave_operacion=clave).exists():
            MovimientoInventario.objects.create(
                material=material,
                usuario=avance.usuario,
                tipo=TipoMovimiento.CONSUMO,
                cantidad=-libre,
                referencia=f"Avance de corte {avance.pk} (stock libre)",
                motivo="Corte sin reserva cubierto con stock libre",
                clave_operacion=clave,
                aplicado_en=timezone.now(),
            )
            material.stock_fisico -= libre
            material.save(update_fields=["stock_fisico"])
            reserva.recuperada += libre
            registrar(
                avance.usuario,
                "consumir_stock_libre",
                reserva,
                f"{material.codigo} · {libre} de stock libre · evento {avance.pk}",
            )
    sin_cubrir = excedente - libre
    if not sin_cubrir:
        return False
    reserva.sin_cubrir += sin_cubrir
    reserva.conciliada_en = None
    reserva.conciliada_por = None
    reserva.conciliada_referencia = ""
    registrar(
        avance.usuario,
        "corte_sin_reserva",
        reserva,
        f"{material.codigo} · {sin_cubrir} sin reserva ni stock libre · faltante "
        f"{reserva.faltante} · evento {avance.pk}",
    )
    return True


def _recuperar_distribucion(lote: Lote, reservas: list[Reserva]) -> None:
    cantidades = dict(
        lote.orden.lotes.order_by()
        .values("linea_pedido_id")
        .annotate(total=Sum("cantidad"))
        .values_list("linea_pedido_id", "total")
    )
    lineas = lote.orden.pedido.lineas.filter(pk__in=cantidades).order_by("pk")
    totales, distribucion = distribuir_reserva([(linea, cantidades[linea.pk]) for linea in lineas])
    originales = {reserva.material.codigo: reserva.cantidad for reserva in reservas}
    if originales != totales:
        raise ValidationError(
            "La reserva histórica requiere conciliación antes de continuar el corte."
        )
    for reserva in reservas:
        reserva.distribucion = distribucion[reserva.material.codigo]
    Reserva.objects.bulk_update(reservas, ["distribucion"])
