"""Catálogo web administrable (HU-61 a HU-64): servicios del dueño.

Regla de venta en línea (HU-62, D-47): un producto solo se vende en línea si el taller puede
programarlo, es decir, si tiene variantes activas, precio vigente para consumidores, lista de
materiales activa en cada variante activa y tiempo estándar en todas las estaciones activas. La
regla se revisa al guardar (no se puede publicar en línea sin cumplirla) y también al leer el
catálogo: si un producto deja de cumplirla después, el sitio lo muestra para cotizar y la
tienda no debe ofrecerlo (`variantes_en_linea`). La parte de solo lectura vive en
`en_linea` y se re-exporta aquí.

Todos los cambios pasan por servicios con `transaction.atomic()` y quedan en la bitácora.
"""

from collections.abc import Iterable
from datetime import date
from typing import Any

from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction
from django.db.models import Max

from apps.cuentas.services import recortar_motivo, registrar
from apps.sitio.archivos import borrar_archivo, borrar_archivos, etiqueta, procesar_imagen

from .en_linea import (
    COTIZACION_PERSONALIZADA,
    PrecioMostrado,
    TarjetaProducto,
    catalogo_publico,
    categorias_publicas,
    cumple_en_linea,
    faltantes_en_linea,
    precio_a_mostrar,
    productos_en_linea,
    productos_publicos,
    variantes_en_linea,
)
from .models import Categoria, ColorCuero, FotoProducto, ModoVenta, Producto, Variante

__all__ = [
    "CAMPOS_PRODUCTO",
    "CARPETA_FOTOS",
    "COTIZACION_PERSONALIZADA",
    "MAX_FOTOS",
    "PERMISO",
    "PrecioMostrado",
    "TarjetaProducto",
    "cambiar_variante",
    "catalogo_publico",
    "categorias_publicas",
    "crear_variante",
    "cumple_en_linea",
    "editar_foto",
    "faltantes_en_linea",
    "guardar_categoria",
    "guardar_color",
    "guardar_producto",
    "precio_a_mostrar",
    "productos_en_linea",
    "productos_publicos",
    "publicar_producto",
    "quitar_foto",
    "subir_foto",
    "variantes_en_linea",
]

PERMISO = "catalogo.gestionar_catalogo_web"
CARPETA_FOTOS = "catalogo/fotos"
MAX_FOTOS = 8


def _exigir_permiso(usuario: Any) -> None:
    if not usuario.has_perm(PERMISO):
        raise PermissionDenied("Solo el dueño administra el catálogo web.")


def _exigir_motivo(motivo: str) -> str:
    motivo = (motivo or "").strip()
    if not motivo:
        raise ValidationError("Indica el motivo del cambio: queda en la bitácora.")
    return motivo


# --- Servicios del dueño (HU-61)

CAMPOS_PRODUCTO = (
    "codigo",
    "nombre",
    "ancho_cm",
    "categoria",
    "descripcion",
    "orden",
    "modo_venta",
    "precio_desde",
    "precio_hasta",
    "publicado_web",
    "activo",
)


def _validar_publicacion(producto: Producto, hoy: date) -> None:
    errores: list[str] = []
    desde, hasta = producto.precio_desde, producto.precio_hasta
    if desde is not None and hasta is not None and hasta < desde:
        errores.append("El precio hasta no puede ser menor que el precio desde.")
    if producto.publicado_web and producto.modo_venta == ModoVenta.EN_LINEA and producto.pk:
        faltan = faltantes_en_linea([producto], hoy)[producto.pk]
        if faltan:
            errores.append(
                "No se puede publicar para venta en línea: " + "; ".join(faltan) + ". "
                "Publícalo para cotizar o completa lo que falta."
            )
    elif producto.publicado_web and producto.modo_venta == ModoVenta.EN_LINEA:
        errores.append(
            "Un producto nuevo aún no tiene variantes, precio, lista ni tiempos: guárdalo sin "
            "publicar o para cotizar."
        )
    if errores:
        raise ValidationError(errores)


def _cambios(antes: dict[str, Any], despues: Producto, campos: Iterable[str]) -> list[str]:
    return [
        etiqueta(Producto, campo)
        for campo in campos
        if antes.get(campo) != getattr(despues, campo if campo != "categoria" else "categoria_id")
    ]


def guardar_producto(*, usuario: Any, producto: Producto, motivo: str, hoy: date) -> Producto:
    """Crea o actualiza la ficha web de un producto, con la regla de venta en línea."""
    _exigir_permiso(usuario)
    motivo = _exigir_motivo(motivo)
    with transaction.atomic():
        antes: dict[str, Any] = {}
        if producto.pk:
            anterior = Producto.objects.select_for_update().get(pk=producto.pk)
            antes = {
                c: getattr(anterior, c if c != "categoria" else "categoria_id")
                for c in CAMPOS_PRODUCTO
            }
        _validar_publicacion(producto, hoy)
        producto.full_clean()
        nuevo = not producto.pk
        producto.save()
        if nuevo:
            detalle = "producto nuevo"
        else:
            cambios = _cambios(antes, producto, CAMPOS_PRODUCTO)
            if not cambios:
                return producto
            detalle = "cambió " + ", ".join(cambios)
        estado = "publicado" if producto.publicado_web else "oculto"
        registrar(
            usuario,
            "guardar_producto_web",
            producto,
            recortar_motivo(
                f"{motivo} ({producto.codigo}: {detalle}; {producto.get_modo_venta_display()}, "
                f"{estado})"
            ),
        )
    return producto


def publicar_producto(
    *, usuario: Any, producto: Producto, publicar: bool, motivo: str, hoy: date
) -> Producto:
    """Publica u oculta un producto; publicarlo en línea exige la regla de HU-62."""
    _exigir_permiso(usuario)
    motivo = _exigir_motivo(motivo)
    with transaction.atomic():
        producto = Producto.objects.select_for_update().get(pk=producto.pk)
        if producto.publicado_web == publicar:
            return producto
        producto.publicado_web = publicar
        _validar_publicacion(producto, hoy)
        producto.save(update_fields=["publicado_web"])
        accion = "publicar_producto_web" if publicar else "ocultar_producto_web"
        registrar(usuario, accion, producto, recortar_motivo(f"{motivo} ({producto.codigo})"))
    return producto


def guardar_categoria(*, usuario: Any, categoria: Categoria, motivo: str) -> Categoria:
    """Crea o actualiza una categoría (nombre, slug, orden y visibilidad)."""
    _exigir_permiso(usuario)
    motivo = _exigir_motivo(motivo)
    campos = ("nombre", "slug", "orden", "activa")
    with transaction.atomic():
        antes = {}
        if categoria.pk:
            anterior = Categoria.objects.select_for_update().get(pk=categoria.pk)
            antes = {c: getattr(anterior, c) for c in campos}
        categoria.full_clean()
        nueva = not categoria.pk
        categoria.save()
        cambios = [etiqueta(Categoria, c) for c in campos if antes.get(c) != getattr(categoria, c)]
        if not nueva and not cambios:
            return categoria
        detalle = "categoría nueva" if nueva else "cambió " + ", ".join(cambios)
        registrar(
            usuario,
            "guardar_categoria_web",
            categoria,
            recortar_motivo(f"{motivo} ({categoria.nombre}: {detalle})"),
        )
    return categoria


def subir_foto(
    *,
    usuario: Any,
    producto: Producto,
    archivo: Any,
    texto_alternativo: str,
    motivo: str,
    es_prueba: bool = False,
) -> FotoProducto:
    """Agrega una foto al producto, ya validada, recodificada y con miniatura (HU-63)."""
    _exigir_permiso(usuario)
    motivo = _exigir_motivo(motivo)
    texto_alternativo = (texto_alternativo or "").strip()
    if not texto_alternativo:
        raise ValidationError("Escribe el texto alternativo: describe la foto para quien no la ve.")
    if producto.fotos.count() >= MAX_FOTOS:
        raise ValidationError(f"Un producto tiene como máximo {MAX_FOTOS} fotos.")
    procesada = procesar_imagen(archivo, CARPETA_FOTOS)
    try:
        with transaction.atomic():
            Producto.objects.select_for_update().get(pk=producto.pk)
            orden = (producto.fotos.aggregate(m=Max("orden"))["m"] or 0) + 1
            foto = FotoProducto.objects.create(
                producto=producto,
                imagen=procesada.imagen,
                miniatura=procesada.miniatura,
                ancho=procesada.ancho,
                alto=procesada.alto,
                texto_alternativo=texto_alternativo[:200],
                orden=orden,
                es_prueba=es_prueba,
            )
            registrar(
                usuario,
                "subir_foto_producto",
                foto,
                recortar_motivo(f"{motivo} ({producto.codigo}: {texto_alternativo})"),
            )
    except Exception:
        borrar_archivo(procesada.imagen)
        borrar_archivo(procesada.miniatura)
        raise
    return foto


def editar_foto(
    *, usuario: Any, foto: FotoProducto, texto_alternativo: str, orden: int, motivo: str
) -> FotoProducto:
    """Cambia el texto alternativo o el orden de una foto."""
    _exigir_permiso(usuario)
    motivo = _exigir_motivo(motivo)
    texto_alternativo = (texto_alternativo or "").strip()
    if not texto_alternativo:
        raise ValidationError("El texto alternativo es obligatorio.")
    with transaction.atomic():
        foto = FotoProducto.objects.select_for_update().get(pk=foto.pk)
        if (foto.texto_alternativo, foto.orden) == (texto_alternativo, orden):
            return foto
        foto.texto_alternativo, foto.orden = texto_alternativo[:200], orden
        foto.save(update_fields=["texto_alternativo", "orden"])
        registrar(
            usuario, "editar_foto_producto", foto, recortar_motivo(f"{motivo} (orden {orden})")
        )
    return foto


def quitar_foto(*, usuario: Any, foto: FotoProducto, motivo: str) -> None:
    """Quita una foto del producto y borra sus archivos después de confirmar la transacción.

    Las fotos no son documentos ni movimientos: se pueden quitar, y queda la bitácora.
    """
    _exigir_permiso(usuario)
    motivo = _exigir_motivo(motivo)
    with transaction.atomic():
        foto = FotoProducto.objects.select_for_update().select_related("producto").get(pk=foto.pk)
        rutas = (foto.imagen.name, foto.miniatura.name)
        registrar(
            usuario,
            "quitar_foto_producto",
            foto,
            recortar_motivo(f"{motivo} ({foto.producto.codigo}: {foto.texto_alternativo})"),
        )
        foto.delete()
        transaction.on_commit(lambda: borrar_archivos(rutas))


# --- Variantes y colores (HU-64)


def crear_variante(
    *, usuario: Any, producto: Producto, color: str, largo_cm: int, motivo: str
) -> Variante:
    """Crea una variante con un color activo. Su lista de materiales se crea en /materiales/."""
    _exigir_permiso(usuario)
    motivo = _exigir_motivo(motivo)
    if not ColorCuero.objects.filter(codigo=color, activo=True).exists():
        raise ValidationError("Elige un color disponible.")
    if largo_cm <= 0:
        raise ValidationError("El largo debe ser mayor que cero.")
    with transaction.atomic():
        Producto.objects.select_for_update().get(pk=producto.pk)
        if Variante.objects.filter(producto=producto, color=color, largo_cm=largo_cm).exists():
            raise ValidationError("Esa variante ya existe: actívala si estaba inactiva.")
        variante = Variante(producto=producto, color=color, largo_cm=largo_cm)
        variante.full_clean()
        variante.save()
        registrar(usuario, "crear_variante", variante, recortar_motivo(f"{motivo} ({variante})"))
    return variante


def cambiar_variante(*, usuario: Any, variante: Variante, activa: bool, motivo: str) -> Variante:
    """Activa o desactiva una variante (no se borra: puede tener pedidos)."""
    _exigir_permiso(usuario)
    motivo = _exigir_motivo(motivo)
    with transaction.atomic():
        variante = (
            Variante.objects.select_for_update().select_related("producto").get(pk=variante.pk)
        )
        if variante.activa == activa:
            return variante
        if activa and not ColorCuero.objects.filter(codigo=variante.color, activo=True).exists():
            raise ValidationError("El color de esta variante está inactivo: actívalo primero.")
        variante.activa = activa
        variante.save(update_fields=["activa"])
        accion = "activar_variante" if activa else "desactivar_variante"
        registrar(usuario, accion, variante, recortar_motivo(f"{motivo} ({variante})"))
    return variante


def guardar_color(*, usuario: Any, color: ColorCuero, motivo: str) -> ColorCuero:
    """Crea un color o cambia su nombre, orden o disponibilidad. El código no cambia."""
    _exigir_permiso(usuario)
    motivo = _exigir_motivo(motivo)
    campos = ("nombre", "orden", "activo")
    with transaction.atomic():
        antes = {}
        if color.pk:
            anterior = ColorCuero.objects.select_for_update().get(pk=color.pk)
            if anterior.codigo != color.codigo:
                raise ValidationError("El código de un color no cambia: lo usan las variantes.")
            antes = {c: getattr(anterior, c) for c in campos}
        color.full_clean()
        nuevo = not color.pk
        color.save()
        cambios = [etiqueta(ColorCuero, c) for c in campos if antes.get(c) != getattr(color, c)]
        if not nuevo and not cambios:
            return color
        detalle = "color nuevo" if nuevo else "cambió " + ", ".join(cambios)
        registrar(
            usuario,
            "guardar_color_cuero",
            color,
            recortar_motivo(f"{motivo} ({color.codigo}: {detalle})"),
        )
    return color
