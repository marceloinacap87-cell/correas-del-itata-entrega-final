"""Piezas comunes de los paneles: tarjetas, filas y permisos."""

from dataclasses import dataclass
from typing import Any

from django.urls import reverse

MAX_FILAS = 5
DIAS_CONFLICTOS = 7  # Conflicto no tiene estado de resolución: se muestran los recientes.


@dataclass(frozen=True)
class Fila:
    """Un registro de la tarjeta con su enlace directo (pedido, orden, solicitud)."""

    texto: str
    url: str


@dataclass(frozen=True)
class Tarjeta:
    """Tarjeta del panel: un número, su estado en texto y el enlace a la pantalla que resuelve.

    `estado` es el sufijo de una clase `.estado-*` de estilos.css; `texto_estado` siempre se
    muestra, para que el estado no dependa solo del color.
    """

    clave: str
    titulo: str
    numero: int
    enlace: str
    texto_enlace: str
    detalle: str = ""
    filas: tuple[Fila, ...] = ()
    valor: str = ""
    estado: str = ""
    texto_estado: str = ""
    indicador: bool = False
    tendencia: str = ""

    @property
    def pendiente(self) -> bool:
        return self.numero > 0

    @property
    def mostrado(self) -> str:
        return self.valor or str(self.numero)


def _tarea(
    clave: str,
    titulo: str,
    numero: int,
    enlace: str,
    texto_enlace: str,
    *,
    detalle: str = "",
    filas: tuple[Fila, ...] = (),
    urgente: bool = False,
    texto_urgente: str = "Atrasado",
) -> Tarjeta:
    """Tarjeta de algo por hacer: «Nada pendiente» en 0, «Atrasado» si hay urgencia."""
    if numero == 0:
        estado, texto = "ok", "Nada pendiente"
        detalle, filas = "", ()
    elif urgente:
        estado, texto = "peligro", texto_urgente
    else:
        estado, texto = "alerta", "Pendiente"
    return Tarjeta(
        clave=clave,
        titulo=titulo,
        numero=numero,
        enlace=enlace,
        texto_enlace=texto_enlace,
        detalle=detalle,
        filas=filas,
        estado=estado,
        texto_estado=texto,
    )


def _puede(usuario: Any, *permisos: str) -> bool:
    return all(usuario.has_perm(permiso) for permiso in permisos)


def _plural(numero: int, singular: str, plural: str) -> str:
    return f"{numero} {singular if numero == 1 else plural}"


def _filas_pedidos(numeros: list[int], vista: str) -> tuple[Fila, ...]:
    return tuple(Fila(f"Pedido N° {n}", reverse(vista, args=[n])) for n in numeros)
