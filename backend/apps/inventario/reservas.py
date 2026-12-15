"""Cambios de reserva con el pedido ya bloqueado por ventas (HU-11)."""

from collections import defaultdict
from decimal import ROUND_CEILING, Decimal
from typing import TYPE_CHECKING
from uuid import NAMESPACE_URL, uuid5

from django.core.exceptions import ValidationError
from django.db.models import Q
from django.utils import timezone

from apps.catalogo.models import Material
from apps.catalogo.services import recetas_activas
from apps.cuentas.models import Usuario
from apps.cuentas.services import registrar
from apps.ventas.models import LineaPedido, Pedido

from .disponible import disponibles_reales
from .models import (
    ConciliacionFaltante,
    EstadoReserva,
    MovimientoInventario,
    Reserva,
    TipoMovimiento,
)

if TYPE_CHECKING:
    from django.db.models import QuerySet

CENTESIMA = Decimal("0.01")


def distribuir_reserva(
    lineas: list[tuple[LineaPedido, int]],
) -> tuple[dict[str, Decimal], dict[str, dict[str, tuple[int, str]]]]:
    """Reparte el redondeo por línea sin alterar el total reservado por material."""
    recetas = recetas_activas(linea.variante_id for linea, _ in lineas)
    if not lineas or any(not recetas.get(linea.variante_id) for linea, _ in lineas):
        raise ValidationError("El pedido necesita listas de materiales completas para reservar.")
    exactos: dict[str, Decimal] = defaultdict(Decimal)
    cantidades: dict[str, Decimal] = defaultdict(Decimal)
    distribucion: dict[str, dict[str, tuple[int, str]]] = defaultdict(dict)
    for linea, correas in lineas:
        for componente in recetas[linea.variante_id]:
            codigo = componente.material
            exactos[codigo] += correas * componente.por_correa_con_holgura()
            nuevo = exactos[codigo].quantize(CENTESIMA, rounding=ROUND_CEILING)
            distribucion[codigo][str(linea.pk)] = (correas, str(nuevo - cantidades[codigo]))
            cantidades[codigo] = nuevo
    return cantidades, distribucion


def reservar_materiales(pedido: Pedido, *, admitir_faltante: bool = False) -> dict[str, Decimal]:
    """Congela los requisitos vigentes. El llamador mantiene una transacción y el bloqueo.

    Devuelve lo que falta por código de material (vacío si alcanzó todo). Sin
    `admitir_faltante`, cualquier faltante lanza ValidationError y no reserva nada. Con
    `admitir_faltante` (un pago de la tienda ya autorizado, que no se puede deshacer) reserva
    lo disponible y deja el resto como `descontada`: es el mismo faltante de M5, visible en el
    pedido, con su alerta de compra y conciliable con una recepción, un ajuste o un conteo.
    Los errores de receta o de lista de materiales siempre lanzan ValidationError.
    """
    lineas = [
        (linea, linea.cantidad - linea.cantidad_entregada)
        for linea in pedido.lineas.order_by("pk")
        if linea.cantidad > linea.cantidad_entregada
    ]
    cantidades, distribucion = distribuir_reserva(lineas)
    materiales = list(
        Material.objects.select_for_update().filter(codigo__in=cantidades).order_by("pk")
    )
    if len(materiales) != len(cantidades):
        raise ValidationError("Cambió la lista de materiales. Vuelve a evaluar el pedido.")
    # Disponible real (con el valor real, aunque sea negativo): lo cortado sin existencia y aún
    # sin conciliar ya no está en bodega y no se puede volver a prometer.
    reales = disponibles_reales(materiales)
    faltantes = {
        m.codigo: cantidades[m.codigo] - max(reales[m.pk], Decimal(0))
        for m in materiales
        if reales[m.pk] < cantidades[m.codigo]
    }
    if faltantes and not admitir_faltante:
        raise ValidationError(
            f"Stock insuficiente para {', '.join(faltantes)}. Vuelve a evaluar el pedido."
        )
    for material in materiales:
        material.stock_reservado += cantidades[material.codigo] - faltantes.get(
            material.codigo, Decimal(0)
        )
    Material.objects.bulk_update(materiales, ["stock_reservado"])
    Reserva.objects.bulk_create(
        Reserva(
            pedido=pedido,
            material=m,
            cantidad=cantidades[m.codigo],
            descontada=faltantes.get(m.codigo, Decimal(0)),
            distribucion=distribucion[m.codigo],
        )
        for m in materiales
    )
    return faltantes


def liberar_materiales(pedido: Pedido) -> None:
    """Libera únicamente las reservas vigentes con el pedido ya bloqueado."""
    # Materiales por pk y luego reservas por pk, ya bloqueadas: una conciliación concurrente
    # pudo reponer parte de la reserva (`repuesta`) y su saldo debe volver completo.
    candidatas = Reserva.objects.filter(pedido=pedido, estado=EstadoReserva.VIGENTE)
    materiales = list(
        Material.objects.select_for_update()
        .filter(pk__in=candidatas.values("material_id"))
        .order_by("pk")
    )
    vigentes = list(candidatas.select_for_update().order_by("pk"))
    por_material = {r.material_id: r for r in vigentes}
    for material in materiales:
        reserva = por_material[material.pk]
        saldo = reserva.pendiente
        material.stock_reservado -= saldo
        reserva.liberada += saldo
        reserva.estado = EstadoReserva.LIBERADA
    Material.objects.bulk_update(materiales, ["stock_reservado"])
    Reserva.objects.bulk_update(vigentes, ["estado", "liberada"])


def descontar_reserva_por_merma(
    material: Material, pedido_id: int | None, merma: Decimal
) -> tuple[Reserva, Decimal] | None:
    """M5: hace espacio para una merma real descontando la reserva vigente del propio pedido.

    El llamador mantiene la transacción y ya bloqueó `material`. Si el físico tras la merma
    quedaría bajo lo reservado, la diferencia sale solo de la reserva vigente del mismo
    material y del mismo pedido; nunca de reservas de otros pedidos. Devuelve la reserva y lo
    descontado, o None si no hizo falta descontar.
    """
    saldo = material.stock_fisico - merma
    exceso = material.stock_reservado - saldo
    if exceso <= 0:
        return None
    if saldo < 0:
        raise ValidationError("La merma supera el stock físico registrado del material.")
    reserva = (
        Reserva.objects.select_for_update()
        .filter(pedido_id=pedido_id, material=material, estado=EstadoReserva.VIGENTE)
        .first()
        if pedido_id is not None
        else None
    )
    if reserva is None or exceso > reserva.pendiente:
        raise ValidationError(
            "El movimiento supera el stock disponible y afectaría las reservas de otros pedidos."
        )
    reserva.descontada += exceso
    # Un descuento nuevo es un faltante nuevo: reabre una conciliación anterior.
    reserva.conciliada_en = None
    reserva.conciliada_por = None
    reserva.conciliada_referencia = ""
    reserva.save(
        update_fields=["descontada", "conciliada_en", "conciliada_por", "conciliada_referencia"]
    )
    material.stock_reservado -= exceso
    material.save(update_fields=["stock_reservado"])
    return reserva, exceso


def descontar_reservas_por_conteo(
    material: Material, exceso: Decimal, usuario: Usuario, referencia: str
) -> list[tuple[Reserva, Decimal]]:
    """Hace espacio para el ajuste de un conteo aprobado que deja el físico bajo lo reservado.

    El llamador mantiene la transacción y ya bloqueó `material`. El exceso se descuenta de las
    reservas vigentes del material, de la más reciente a la más antigua (pk descendente), con
    el mecanismo de D-40 (`descontada`, faltante visible y alerta). Como el reservado es la
    suma de los pendientes vigentes y el contado nunca es negativo, siempre alcanza. Solo lo
    usan los conteos aprobados: un ajuste directo o un consumo manual se siguen rechazando.
    """
    if exceso <= 0:
        return []
    afectadas = []
    for reserva in (
        Reserva.objects.select_for_update()
        .filter(material=material, estado=EstadoReserva.VIGENTE)
        .order_by("-pk")
    ):
        if exceso <= 0:
            break
        parte = min(exceso, max(reserva.pendiente, Decimal(0)))
        if not parte:
            continue
        exceso -= parte
        reserva.descontada += parte
        reserva.conciliada_en = None
        reserva.conciliada_por = None
        reserva.conciliada_referencia = ""
        reserva.save(
            update_fields=[
                "descontada",
                "conciliada_en",
                "conciliada_por",
                "conciliada_referencia",
            ]
        )
        material.stock_reservado -= parte
        afectadas.append((reserva, parte))
        registrar(
            usuario,
            "descontar_reserva_conteo",
            reserva,
            f"{material.codigo} · pedido {reserva.pedido_id} · descontado {parte} · "
            f"faltante {reserva.faltante} · {referencia}",
        )
    if exceso > 0:
        raise ValidationError("El conteo deja el físico bajo lo reservado y no alcanza a cubrirlo.")
    material.save(update_fields=["stock_reservado"])
    return afectadas


def _sin_conciliar() -> "QuerySet[Reserva]":
    """Reservas con descuento por merma o cortes sin cubrir que aún no se concilian (M5)."""
    return Reserva.objects.filter(conciliada_en__isnull=True).filter(
        Q(descontada__gt=0) | Q(sin_cubrir__gt=0)
    )


def faltantes_vigentes(material_id: int | None = None) -> dict[int, Decimal]:
    """Faltante sin conciliar por material, en cualquier estado de la reserva.

    Una reserva consumida con cortes sin cubrir sigue contando: la bodega real quedó bajo lo
    registrado y su alerta de compra no se cierra hasta conciliar.
    """
    reservas = _sin_conciliar()
    if material_id is not None:
        reservas = reservas.filter(material_id=material_id)
    totales: dict[int, Decimal] = defaultdict(Decimal)
    for reserva in reservas:
        if reserva.faltante > 0:
            totales[reserva.material_id] += reserva.faltante
    return dict(totales)


def reservas_con_faltante(pedido: Pedido | None = None) -> list[Reserva]:
    """Reservas con faltante real o con cortes sin existencia aún sin conciliar, aunque estén
    consumidas, para mostrarlas en el pedido y en inventario. Una reserva cancelada o cubierta
    con stock libre, sin faltante, no se muestra."""
    reservas = _sin_conciliar()
    if pedido is not None:
        reservas = reservas.filter(pedido=pedido)
    return [
        reserva
        for reserva in reservas.select_related("material", "pedido").order_by(
            "pedido__numero", "pk"
        )
        if reserva.faltante > 0 or reserva.sin_cubrir_pendiente > 0
    ]


def referencia_consumo_diferido(reserva_id: int) -> str:
    """Prefijo de la referencia del consumo diferido de una reserva (liga el costo al pedido)."""
    return f"Consumo diferido · reserva {reserva_id} · "


def _consumo_diferido(
    material: Material,
    usuario: Usuario,
    referencia: str,
    origen: str,
    reserva: Reserva,
    cantidad: Decimal,
) -> None:
    """Registra el consumo de lo que se cortó sin existencia y ahora concilia una entrada.

    El corte ya ocurrió y no bajó el físico (RN-02); al entrar material se descuenta, con un
    movimiento de consumo por reserva cuya clave deriva del origen de la conciliación, así el
    físico queda igual al real sin esperar un conteo y el consumo queda ligado al pedido. Un
    conteo no lo genera: ya fija el físico al contado.
    """
    clave = uuid5(NAMESPACE_URL, f"consumo-diferido:{origen}:reserva:{reserva.pk}")
    if MovimientoInventario.objects.filter(clave_operacion=clave).exists():
        return
    if material.stock_fisico - cantidad < material.stock_reservado:
        raise ValidationError("El consumo diferido dejaría el físico bajo lo reservado.")
    movimiento = MovimientoInventario.objects.create(
        material=material,
        usuario=usuario,
        tipo=TipoMovimiento.CONSUMO,
        cantidad=-cantidad,
        referencia=f"{referencia_consumo_diferido(reserva.pk)}{referencia}"[:60],
        motivo="Corte sin existencia conciliado con la entrada",
        clave_operacion=clave,
        aplicado_en=timezone.now(),
    )
    material.stock_fisico -= cantidad
    material.save(update_fields=["stock_fisico"])
    registrar(
        usuario,
        "consumo_diferido",
        movimiento,
        f"{material.codigo} · pedido {reserva.pedido_id} · reserva {reserva.pk} · {cantidad} "
        f"cortado sin existencia · {referencia}",
    )


def conciliar_faltantes(
    material: Material,
    usuario: Usuario,
    referencia: str,
    *,
    origen: str,
    entrada: Decimal = Decimal(0),
    conteo: bool = False,
) -> list[Reserva]:
    """Concilia los faltantes del material solo hasta lo que la operación aporta.

    El llamador mantiene la transacción y ya bloqueó `material` (siempre antes que las
    reservas) y ya aplicó el movimiento al físico. Reglas:

    - `entrada` es lo que entró: lo aceptado en una recepción de compra o la cantidad de un
      ajuste positivo aprobado (de un conteo, la diferencia positiva). Se reparte entre las
      reservas con faltante en orden de antigüedad (pk). En cada reserva cubre primero lo que
      piden sus cortes pendientes (`por_cortar`), que vuelve a la reserva (`repuesta`, sube el
      reservado), y luego lo ya cortado sin existencia (`sin_cubrir`), que se descuenta del
      físico con un consumo diferido.
    - `conteo=True` (conteo sin diferencia, o el ajuste de un conteo al aprobarse): tras el
      conteo el físico registrado es el real, así que lo cortado sin existencia ya quedó
      reflejado en lo contado y se concilia completo, sin gastar la entrada. Los cortes
      pendientes no se concilian con un conteo: no entró material.
    - Una reserva cuyo faltante queda en 0 se marca conciliada (`conciliada_en`), incluidas
      las que ya no tenían faltante (lo cubrió stock libre). Un faltante parcial sigue
      abierto, visible y con su alerta.
    - Idempotente por `origen` (`recepcion:<pk>`, `ajuste:<pk>`, `conteo:<pk>`): la misma
      operación nunca concilia dos veces.

    Cada conciliación queda en la bitácora con sus cantidades.
    """
    if ConciliacionFaltante.objects.filter(origen=origen).exists():
        return []
    reservas = list(_sin_conciliar().select_for_update().filter(material=material).order_by("pk"))
    if not reservas:
        return []
    # El llamador pudo aplicar la entrada sobre otra instancia del mismo material bloqueado.
    material.refresh_from_db(fields=["stock_fisico", "stock_reservado"])
    resto = max(entrada, Decimal(0))
    ahora = timezone.now()
    detalle: dict[str, str] = {}
    repuesto_total = Decimal(0)
    diferidos: list[tuple[Reserva, Decimal]] = []
    tocadas = []
    for reserva in reservas:
        antes = reserva.faltante
        absorbida = reserva.sin_cubrir_pendiente if conteo else Decimal(0)
        repuesta = min(resto, reserva.por_cortar)
        resto -= repuesta
        cubierta = min(resto, reserva.sin_cubrir_pendiente - absorbida)
        resto -= cubierta
        cantidad = absorbida + repuesta + cubierta
        reserva.conciliada_cantidad += cantidad
        reserva.repuesta += repuesta
        repuesto_total += repuesta
        if cubierta:
            diferidos.append((reserva, cubierta))
        cerrada = reserva.faltante == 0
        if cerrada:
            reserva.conciliada_en = ahora
            reserva.conciliada_por = usuario
            reserva.conciliada_referencia = referencia[:60]
        if not cantidad and not cerrada:
            continue
        tocadas.append(reserva)
        detalle[str(reserva.pk)] = str(cantidad.quantize(CENTESIMA))
        registrar(
            usuario,
            "conciliar_faltante",
            reserva,
            f"{material.codigo} · pedido {reserva.pedido_id} · faltante {antes} · conciliado "
            f"{cantidad} (repuesto a la reserva {repuesta}, consumo diferido {cubierta}) · "
            f"queda {reserva.faltante} · sin cubrir {reserva.sin_cubrir} · {referencia}",
        )
    if repuesto_total:
        # Cabe siempre: lo repuesto más lo consumido no supera la entrada, ya sumada al físico.
        material.stock_reservado += repuesto_total
        material.save(update_fields=["stock_reservado"])
    for reserva, cubierta in diferidos:
        _consumo_diferido(material, usuario, referencia, origen, reserva, cubierta)
    Reserva.objects.bulk_update(
        tocadas,
        [
            "conciliada_cantidad",
            "repuesta",
            "conciliada_en",
            "conciliada_por",
            "conciliada_referencia",
        ],
    )
    if tocadas:
        ConciliacionFaltante.objects.create(
            origen=origen,
            material=material,
            usuario=usuario,
            referencia=referencia[:60],
            entrada=max(entrada, Decimal(0)),
            conciliada=sum((Decimal(c) for c in detalle.values()), Decimal(0)),
            detalle=detalle,
        )
    return tocadas
