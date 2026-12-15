"""Listas de materiales (HU-08) y materiales que exige un pedido (HU-09)."""

import uuid
from collections.abc import Iterable
from dataclasses import dataclass
from decimal import ROUND_CEILING, Decimal
from typing import Any

from django.core.exceptions import PermissionDenied, ValidationError
from django.db import IntegrityError, transaction
from django.utils import timezone

from apps.cuentas.services import MAX_MOTIVO, recortar_motivo, registrar
from apps.inventario.disponible import disponibles_reales, para_mostrar
from apps.inventario.models import EstadoReserva
from apps.ventas.models import EstadoPedido
from motores.materiales import Componente, necesidades

from .models import LineaLista, ListaMateriales, Material, TipoMaterial, Unidad, Variante


@dataclass(frozen=True)
class ComponenteSolicitado:
    """Un material con su cantidad por correa y su holgura, tal como lo ingresa el dueño."""

    material: Material
    cantidad: Decimal
    holgura_pct: Decimal


def _validar_componentes(variante: Variante, componentes: list[ComponenteSolicitado]) -> None:
    """Reglas de una lista: al menos un material, sin repetir, y cuero del color de la variante."""
    errores: list[str] = []
    if not componentes:
        errores.append("Agrega al menos un material a la lista.")
    codigos = [c.material.codigo for c in componentes]
    repetidos = sorted({codigo for codigo in codigos if codigos.count(codigo) > 1})
    if repetidos:
        errores.append(
            "Cada material va una sola vez; está repetido: " + ", ".join(repetidos) + "."
        )
    for componente in componentes:
        material = componente.material
        if componente.cantidad <= 0:
            errores.append(f"La cantidad de {material.codigo} debe ser mayor que cero.")
        if not 0 <= componente.holgura_pct <= 100:
            errores.append(f"La holgura de {material.codigo} debe estar entre 0 y 100 %.")
        # Una correa negra se corta de cuero negro: un cuero de otro color es un error de carga.
        es_cuero_de_otro_color = (
            material.tipo == TipoMaterial.CUERO
            and material.color
            and material.color != variante.color
        )
        if es_cuero_de_otro_color:
            errores.append(
                f"{material.codigo} es cuero {material.get_color_display().lower()} y la variante "
                f"es {variante.get_color_display().lower()}."
            )
    if errores:
        raise ValidationError(errores)


def _verificar_reintento_lista(existentes: list[ListaMateriales], variante: Variante) -> None:
    """Una clave repetida solo vale para la misma variante o sus hermanas de color (RN-06)."""
    ids = {lista.variante_id for lista in existentes}
    if variante.pk not in ids:
        raise ValidationError("Este formulario ya se usó para otra variante. Vuelve a abrirlo.")


def crear_version_lista(
    *,
    usuario: Any,
    variante: Variante,
    componentes: list[ComponenteSolicitado],
    motivo: str,
    clave_operacion: uuid.UUID,
    aplicar_a_color: bool = False,
) -> list[ListaMateriales]:
    """Crea una versión nueva de la lista de materiales, que rige desde hoy (HU-08).

    La versión anterior se desactiva, pero no se borra. Con `aplicar_a_color`, la misma receta se
    aplica a todos los largos del producto en ese color. Es idempotente por `clave_operacion`: un
    reintento devuelve las listas ya creadas (RN-06). Cada versión queda en la bitácora.
    """
    if not usuario.has_perm("catalogo.gestionar_listas"):
        raise PermissionDenied("Solo el dueño puede cambiar las listas de materiales.")
    existentes = list(ListaMateriales.objects.filter(clave_operacion=clave_operacion))
    if existentes:
        _verificar_reintento_lista(existentes, variante)
        return existentes
    motivo = (motivo or "").strip()
    if not motivo:
        raise ValidationError("Indica el motivo del cambio: queda en la bitácora.")
    if not variante.activa:
        # Una variante que no se vende no necesita receta; si se reactiva, se le crea una.
        raise ValidationError("La variante no está activa: actívala antes de cambiar su lista.")
    if aplicar_a_color:
        destinos = list(
            Variante.objects.filter(
                producto_id=variante.producto_id, color=variante.color, activa=True
            ).order_by("pk")
        )
    else:
        destinos = [variante]
    for destino in destinos:
        _validar_componentes(destino, componentes)
    hoy = timezone.localdate()
    creadas: list[ListaMateriales] = []
    try:
        with transaction.atomic():
            # Se bloquean las variantes en orden de id: dos cambios simultáneos no calculan el
            # mismo número de versión y el orden fijo evita interbloqueos.
            bloqueadas = (
                Variante.objects.select_for_update()
                .filter(pk__in=[d.pk for d in destinos])
                .order_by("pk")
            )
            for destino in bloqueadas:
                anterior = destino.listas.filter(activa=True).first()
                ultima = (
                    destino.listas.order_by("-version").values_list("version", flat=True).first()
                )
                if anterior is not None:
                    anterior.activa = False
                    anterior.save(update_fields=["activa"])
                lista = ListaMateriales.objects.create(
                    variante=destino,
                    version=(ultima or 0) + 1,
                    vigente_desde=hoy,
                    activa=True,
                    motivo=motivo[:MAX_MOTIVO],
                    creado_por=usuario,
                    clave_operacion=clave_operacion,
                )
                LineaLista.objects.bulk_create(
                    LineaLista(
                        lista=lista,
                        material=c.material,
                        cantidad=c.cantidad,
                        holgura_pct=c.holgura_pct,
                    )
                    for c in componentes
                )
                desde = f"v{anterior.version}" if anterior else "sin lista"
                registrar(
                    usuario,
                    "nueva_version_lista",
                    lista,
                    motivo=recortar_motivo(f"{motivo} ({destino}: {desde} a v{lista.version})"),
                )
                creadas.append(lista)
    except IntegrityError:
        # Dos envíos simultáneos con la misma clave: gana el primero (RN-06).
        existentes = list(ListaMateriales.objects.filter(clave_operacion=clave_operacion))
        if not existentes:
            raise
        _verificar_reintento_lista(existentes, variante)
        return existentes
    return creadas


def recetas_activas(variantes_ids: Iterable[int]) -> dict[int, list[Componente]]:
    """Componentes de la lista activa de cada variante, en una consulta, para el motor."""
    recetas: dict[int, list[Componente]] = {}
    lineas = (
        LineaLista.objects.filter(lista__activa=True, lista__variante_id__in=set(variantes_ids))
        .select_related("material", "lista")
        .order_by("lista__variante_id", "material__codigo")
    )
    for linea in lineas:
        recetas.setdefault(linea.lista.variante_id, []).append(
            Componente(linea.material.codigo, linea.cantidad, linea.holgura_pct)
        )
    return recetas


@dataclass(frozen=True)
class LineaMaterialPedido:
    """Una fila de "materiales que exige el pedido": requerido frente a disponible."""

    material: Material
    requerido: Decimal
    disponible: Decimal

    @property
    def faltante(self) -> Decimal:
        """Lo que falta para cubrir el pedido con el stock actual (0 si alcanza)."""
        return max(self.requerido - self.disponible, Decimal(0))

    @property
    def a_comprar(self) -> int:
        """Faltante redondeado hacia arriba: pieles y unidades se compran enteras."""
        return int(self.faltante.to_integral_value(rounding=ROUND_CEILING))

    @property
    def supera_tope_mensual(self) -> bool:
        tope = self.material.tope_mensual
        return tope is not None and self.requerido > tope

    @property
    def formato(self) -> str:
        """Formato para floatformat: pieles con 2 decimales; unidades sin decimales si son enteras.

        "-2g" muestra 0,11 de hilo y tinte en vez de redondearlo a 0, que haría creer que el
        pedido no lo necesita.
        """
        return "2g" if self.material.unidad == Unidad.PIEL else "-2g"


@dataclass(frozen=True)
class MaterialesPedido:
    """Resultado de HU-09 para la pantalla del pedido."""

    lineas: list[LineaMaterialPedido]
    sin_lista: list[str]

    @property
    def hay_faltantes(self) -> bool:
        """Indica si algún material no alcanza con lo disponible."""
        return any(linea.faltante > 0 for linea in self.lineas)


# Estados en que el pedido aún necesita material: después ya se fabricó, se entregó o se cerró.
ESTADOS_CON_MATERIALES = (
    EstadoPedido.PENDIENTE_REVISION,
    EstadoPedido.EVALUADO,
    EstadoPedido.APROBADO,
    EstadoPedido.CONFIRMADO,
)


def materiales_de_pedido(pedido: Any) -> MaterialesPedido | None:
    """Materiales que exige un pedido según las listas activas, frente al stock (HU-09, CU-04).

    Devuelve None si el pedido ya no necesita material (en producción, despachado, entregado,
    cancelado o rechazado). Solo informa: no reserva ni cambia el stock (la reserva es al
    aprobar, HU-11). Considera lo
    pendiente de entregar de cada línea. El requerido incluye la holgura de cada material
    (RN-04: 5 % en el cuero). Lo disponible es el disponible real
    (`apps.inventario.disponible`): físico − reservado − lo cortado sin existencia aún sin
    conciliar, sin bajar de cero. Ese hueco ya cuenta en la alerta del pedido que lo cortó,
    así que no se suma de nuevo al faltante de este pedido.
    """
    if pedido.estado not in ESTADOS_CON_MATERIALES:
        return None
    if pedido.estado in (EstadoPedido.APROBADO, EstadoPedido.CONFIRMADO):
        reservas = (
            pedido.reservas.filter(estado=EstadoReserva.VIGENTE)
            .select_related("material")
            .order_by("material__tipo", "material__codigo")
        )
        reservas = list(reservas)
        reales = disponibles_reales(r.material for r in reservas)
        # Se suma el real sin recortar y solo se recorta el resultado: si el real es negativo,
        # parte de lo reservado ya no está en bodega (se cortó sin existencia) y el pedido lo
        # muestra como faltante en vez de ocultarlo.
        reservadas = [
            LineaMaterialPedido(
                r.material, r.pendiente, para_mostrar(reales[r.material_id] + r.pendiente)
            )
            for r in reservas
        ]
        if reservadas:
            return MaterialesPedido(lineas=reservadas, sin_lista=[])
    lineas_pedido = list(pedido.lineas.select_related("variante__producto"))
    pendientes = [
        (linea.variante_id, linea.cantidad - linea.cantidad_entregada)
        for linea in lineas_pedido
        if linea.cantidad > linea.cantidad_entregada
    ]
    recetas = recetas_activas(variante for variante, _ in pendientes)
    requerido, sin_receta = necesidades(pendientes, recetas)
    materiales = Material.objects.in_bulk(list(requerido), field_name="codigo")
    reales = disponibles_reales(materiales.values())
    filas = [
        LineaMaterialPedido(
            materiales[codigo], cantidad, para_mostrar(reales[materiales[codigo].pk])
        )
        for codigo, cantidad in requerido.items()
    ]
    filas.sort(key=lambda fila: (fila.material.tipo, fila.material.codigo))
    variantes = {linea.variante_id: linea.variante for linea in lineas_pedido}
    return MaterialesPedido(lineas=filas, sin_lista=[str(variantes[clave]) for clave in sin_receta])
