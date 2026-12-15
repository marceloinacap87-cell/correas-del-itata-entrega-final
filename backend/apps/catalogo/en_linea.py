"""Catálogo público de solo lectura (HU-62): regla de venta en línea y precio a mostrar.

Regla de venta en línea (HU-62, D-47): un producto solo se vende en línea si el taller puede
programarlo, es decir, si tiene variantes activas, precio vigente para consumidores, lista de
materiales activa en cada variante activa y tiempo estándar en todas las estaciones activas. La
regla se revisa al guardar (no se puede publicar en línea sin cumplirla) y también al leer el
catálogo: si un producto deja de cumplirla después, el sitio lo muestra para cotizar y la
tienda no debe ofrecerlo (`variantes_en_linea`).
"""

from collections import defaultdict
from collections.abc import Iterable
from dataclasses import dataclass, field
from datetime import date
from typing import Any

from django.db.models import Prefetch, Q, QuerySet

from apps.comun.montos import pesos
from apps.planificacion.models import Estacion, TiempoEstandar

from .models import Categoria, FotoProducto, ListaMateriales, ModoVenta, Producto, Variante
from .montos import con_iva
from .precios import precios_vigentes

# --- Regla de venta en línea (HU-62)


def faltantes_en_linea(productos: Iterable[Producto], hoy: date) -> dict[int, list[str]]:
    """Lo que le falta a cada producto para venderse en línea; lista vacía si cumple.

    Usa una consulta por requisito, no por producto, para que el listado no crezca en consultas.
    """
    productos = list(productos)
    ids = [p.pk for p in productos]
    faltan: dict[int, list[str]] = {p.pk: [] for p in productos}
    if not ids:
        return faltan
    variantes: dict[int, set[int]] = defaultdict(set)
    for variante_id, producto_id in Variante.objects.filter(
        producto_id__in=ids, activa=True
    ).values_list("pk", "producto_id"):
        variantes[producto_id].add(variante_id)
    con_lista = set(
        ListaMateriales.objects.filter(
            variante__producto_id__in=ids, activa=True, vigente_desde__lte=hoy
        ).values_list("variante_id", flat=True)
    )
    precios = precios_vigentes(ids, None, hoy)
    activas = set(Estacion.objects.filter(activa=True).values_list("pk", flat=True))
    tiempos: dict[int, set[int]] = defaultdict(set)
    for producto_id, estacion_id in TiempoEstandar.objects.filter(
        producto_id__in=ids, estacion_id__in=activas, vigente_desde__lte=hoy
    ).values_list("producto_id", "estacion_id"):
        tiempos[producto_id].add(estacion_id)
    for producto in productos:
        lista = faltan[producto.pk]
        if not producto.activo:
            lista.append("el producto no está activo")
        propias = variantes.get(producto.pk, set())
        if not propias:
            lista.append("no tiene variantes activas")
        elif not propias <= con_lista:
            lista.append(
                f"{len(propias - con_lista)} variante(s) activa(s) sin lista de materiales vigente"
            )
        if producto.pk not in precios:
            lista.append("no tiene precio vigente para consumidores")
        if not activas or not activas <= tiempos.get(producto.pk, set()):
            lista.append("faltan tiempos estándar en alguna estación activa")
    return faltan


def cumple_en_linea(producto: Producto, hoy: date) -> bool:
    """Indica si el producto cumple hoy la regla de venta en línea."""
    return not faltantes_en_linea([producto], hoy)[producto.pk]


def productos_en_linea(hoy: date) -> set[int]:
    """Ids de los productos publicados, en modo en línea, que cumplen la regla hoy."""
    candidatos = list(
        Producto.objects.filter(
            publicado_web=True, activo=True, modo_venta=ModoVenta.EN_LINEA
        ).filter(Q(categoria__isnull=True) | Q(categoria__activa=True))
    )
    return {pk for pk, faltan in faltantes_en_linea(candidatos, hoy).items() if not faltan}


def variantes_en_linea(hoy: date) -> QuerySet[Variante]:
    """Variantes que la tienda puede ofrecer hoy: solo de productos que cumplen la regla.

    Cada variante debe tener además su lista de materiales vigente (la regla ya lo exige para
    todo el producto; el filtro protege si la lista se desactiva entre dos lecturas).
    """
    return (
        Variante.objects.filter(
            activa=True,
            producto_id__in=productos_en_linea(hoy),
            listas__activa=True,
            listas__vigente_desde__lte=hoy,
        )
        .select_related("producto")
        .distinct()
    )


# --- Precio a mostrar


@dataclass(frozen=True)
class PrecioMostrado:
    """Texto del precio de una tarjeta; `desde` y `hasta` en pesos enteros con IVA."""

    texto: str
    desde: int | None = None
    hasta: int | None = None


COTIZACION_PERSONALIZADA = "Cotización personalizada"


def precio_a_mostrar(
    producto: Producto, en_linea: bool, precios_netos: dict[int, Any]
) -> PrecioMostrado:
    """Precio de la tarjeta del catálogo.

    En línea: "Desde $X con IVA" con el menor precio vigente para consumidores, con IVA y al
    peso, igual que lo cobra la tienda (`con_iva`, el mismo de `total_consumidor`). El precio es
    por producto, así que todas sus variantes cuestan lo mismo. Para cotizar: el rango manual,
    "Desde $X" si solo hay mínimo, o "Cotización personalizada".
    """
    neto = precios_netos.get(producto.pk)
    if en_linea and neto is not None:
        total = int(con_iva(neto))
        return PrecioMostrado(f"Desde {pesos(con_iva(neto))} con IVA", total, None)
    desde, hasta = producto.precio_desde, producto.precio_hasta
    if desde is not None and hasta is not None and hasta != desde:
        return PrecioMostrado(f"{pesos(desde)} a {pesos(hasta)} con IVA", desde, hasta)
    if desde is not None:
        return PrecioMostrado(f"Desde {pesos(desde)} con IVA", desde, None)
    if hasta is not None:
        return PrecioMostrado(f"Hasta {pesos(hasta)} con IVA", None, hasta)
    return PrecioMostrado(COTIZACION_PERSONALIZADA)


# --- Catálogo público (lo usan las plantillas públicas)


@dataclass
class TarjetaProducto:
    """Un producto del catálogo público, listo para la plantilla."""

    producto: Producto
    categoria: Categoria | None
    en_linea: bool
    precio: PrecioMostrado
    fotos: list[FotoProducto] = field(default_factory=list)

    @property
    def foto(self) -> FotoProducto | None:
        return self.fotos[0] if self.fotos else None


def categorias_publicas() -> list[Categoria]:
    """Categorías visibles que tienen al menos un producto publicado."""
    return list(
        Categoria.objects.filter(
            activa=True, productos__publicado_web=True, productos__activo=True
        ).distinct()
    )


def productos_publicos() -> QuerySet[Producto]:
    return Producto.objects.filter(publicado_web=True, activo=True).filter(
        Q(categoria__isnull=True) | Q(categoria__activa=True)
    )


def catalogo_publico(
    hoy: date, categoria: Categoria | None = None, *, slug: str | None = None
) -> list[TarjetaProducto]:
    """Productos publicados, por categoría y orden, con su precio a mostrar y sus fotos.

    Un producto en modo en línea que hoy no cumple la regla se muestra para cotizar: sigue en
    el catálogo, pero `en_linea` es falso y la tienda no lo ofrece.
    """
    productos = (
        productos_publicos()
        .select_related("categoria")
        .prefetch_related(Prefetch("fotos", queryset=FotoProducto.objects.order_by("orden", "pk")))
        .order_by("categoria__orden", "categoria__nombre", "orden", "nombre")
    )
    if categoria is not None:
        productos = productos.filter(categoria=categoria)
    if slug is not None:
        productos = productos.filter(slug=slug)
    lista = list(productos)
    en_linea_ids = {
        pk
        for pk, faltan in faltantes_en_linea(
            [p for p in lista if p.modo_venta == ModoVenta.EN_LINEA], hoy
        ).items()
        if not faltan
    }
    netos = precios_vigentes(en_linea_ids, None, hoy)
    return [
        TarjetaProducto(
            producto=p,
            categoria=p.categoria,
            en_linea=p.pk in en_linea_ids,
            precio=precio_a_mostrar(p, p.pk in en_linea_ids, netos),
            fotos=list(p.fotos.all()),
        )
        for p in lista
    ]
