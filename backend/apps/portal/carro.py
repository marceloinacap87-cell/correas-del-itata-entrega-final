"""Carro del portal (HU-03, D-17): vive en la sesión del servidor; el navegador no guarda nada.

Se guarda solo {id de variante: cantidad}. Al leerlo se descartan las variantes que ya no se
ofrecen (inactivas o sin precio vigente para el cliente), y la solicitud final vuelve a validar
todo en el servicio.
"""

from dataclasses import dataclass

from django.contrib.sessions.backends.base import SessionBase
from django.utils import timezone

from apps.catalogo.models import Variante
from apps.catalogo.services import precios_vigentes
from apps.ventas.models import Cliente
from apps.ventas.services import MAX_LINEAS, LineaSolicitada

CLAVE_SESION = "carro_portal"
# Topes de diseño, no del caso: el carro admite tantos productos distintos como líneas admite
# un pedido (MAX_LINEAS) y una cantidad por línea que ningún pedido real alcanza. La tienda
# pública pasa su propio `maximo` (el tope por encargo de ParametrosTienda, bajo 50).
MAX_CANTIDAD = 10_000


class CarroLlenoError(Exception):
    """El carro ya tiene MAX_LINEAS productos distintos."""


@dataclass(frozen=True)
class LineaCarro:
    """Una variante del carro con su cantidad."""

    variante: Variante
    cantidad: int


def leer(sesion: SessionBase, clave_sesion: str = CLAVE_SESION) -> dict[str, int]:
    """Carro guardado en la sesión, descartando entradas mal formadas o fuera de rango.

    La sesión vive en el servidor, pero se valida igual: así un dato corrupto o de una versión
    anterior nunca llega al pedido.
    """
    crudo = sesion.get(clave_sesion)
    if not isinstance(crudo, dict):
        return {}
    limpio: dict[str, int] = {}
    for llave, cantidad in crudo.items():
        if str(llave).isdigit() and isinstance(cantidad, int) and 0 < cantidad <= MAX_CANTIDAD:
            limpio[str(llave)] = cantidad
    return limpio


def guardar(sesion: SessionBase, carro: dict[str, int], clave_sesion: str = CLAVE_SESION) -> None:
    """Guarda el carro y marca la sesión como modificada.

    `modified = True` asegura que Django la guarde aunque se reasigne el mismo diccionario.
    """
    sesion[clave_sesion] = carro
    sesion.modified = True


def agregar(
    sesion: SessionBase,
    variante_id: int,
    cantidad: int,
    *,
    clave_sesion: str = CLAVE_SESION,
    maximo: int = MAX_CANTIDAD,
) -> int:
    """Suma la cantidad a la variante, sin pasar de `maximo`; devuelve la cantidad resultante."""
    carro = leer(sesion, clave_sesion)
    llave = str(variante_id)
    if llave not in carro and len(carro) >= MAX_LINEAS:
        raise CarroLlenoError(f"El carro admite hasta {MAX_LINEAS} productos distintos.")
    carro[llave] = min(carro.get(llave, 0) + cantidad, maximo, MAX_CANTIDAD)
    guardar(sesion, carro, clave_sesion)
    return carro[llave]


def actualizar(
    sesion: SessionBase,
    variante_id: int,
    cantidad: int,
    *,
    clave_sesion: str = CLAVE_SESION,
    maximo: int = MAX_CANTIDAD,
) -> None:
    """Fija la cantidad, sin pasar de `maximo`; 0 quita el producto."""
    carro = leer(sesion, clave_sesion)
    llave = str(variante_id)
    if llave not in carro:
        return
    if cantidad <= 0:
        carro.pop(llave)
    else:
        carro[llave] = min(cantidad, maximo, MAX_CANTIDAD)
    guardar(sesion, carro, clave_sesion)


def quitar(sesion: SessionBase, variante_id: int) -> None:
    """Quita la variante del carro."""
    actualizar(sesion, variante_id, 0)


def vaciar(sesion: SessionBase) -> None:
    """Borra el carro completo de la sesión."""
    sesion.pop(CLAVE_SESION, None)


def lineas(sesion: SessionBase, cliente: Cliente) -> tuple[list[LineaCarro], int]:
    """Líneas vigentes del carro y cuántas se descartaron por dejar de estar disponibles.

    Efecto lateral: si descarta alguna, reescribe el carro en la sesión sin ellas, para que el
    aviso al cliente aparezca una sola vez.
    """
    carro = leer(sesion)
    if not carro:
        return [], 0
    variantes = (
        Variante.objects.filter(
            pk__in=[int(llave) for llave in carro], activa=True, producto__activo=True
        )
        .select_related("producto")
        .order_by("producto__codigo", "color", "largo_cm")
    )
    con_precio = precios_vigentes(
        {variante.producto_id for variante in variantes}, cliente, timezone.localdate()
    )
    vigentes = [
        LineaCarro(variante, carro[str(variante.pk)])
        for variante in variantes
        if variante.producto_id in con_precio
    ]
    descartados = len(carro) - len(vigentes)
    if descartados:
        guardar(sesion, {str(linea.variante.pk): linea.cantidad for linea in vigentes})
    return vigentes, descartados


def como_lineas(lista: list[LineaCarro]) -> list[LineaSolicitada]:
    """Convierte el carro en las líneas que recibe el servicio; el precio lo pone el servicio."""
    return [LineaSolicitada(variante=linea.variante, cantidad=linea.cantidad) for linea in lista]
