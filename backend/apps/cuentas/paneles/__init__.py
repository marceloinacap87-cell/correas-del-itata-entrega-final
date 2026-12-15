"""Paneles por rol que se abren al ingresar (HU-76, HU-77, D-47).

Cada tarjeta cuenta lo que espera una acción y enlaza a la pantalla donde se resuelve. Las
reglas no se repiten aquí: los filtros salen de los servicios de cada app (conciliación de la
tienda, faltantes de reserva, solicitudes mayoristas, programación del taller). El vencimiento
de la cobranza vive en apps/ventas/cobranza.py y la consulta OTIF en apps/indicadores/consultas.py,
compartida con el tablero.

Cada tarjeta exige los permisos de la pantalla a la que enlaza: si el usuario no los tiene, la
tarjeta no se arma (ni se consulta). El número de consultas no depende de cuántos registros
haya: cada tarjeta hace un conteo y, cuando enlaza a una pantalla por pedido, una lista corta.
"""

from apps.ventas.cobranza import cobranza_vencida

from .base import DIAS_CONFLICTOS, MAX_FILAS, Fila, Tarjeta, _filas_pedidos, _plural, _puede, _tarea
from .dia import tarjetas_del_dia
from .dueno import tarjetas_por_decidir
from .indicadores import (
    ESTADO_UMBRAL,
    _tarjeta_flujo,
    indicadores_del_mes,
    otif_del_mes,
    ventas_netas,
)

__all__ = [
    "DIAS_CONFLICTOS",
    "ESTADO_UMBRAL",
    "MAX_FILAS",
    "Fila",
    "Tarjeta",
    "_filas_pedidos",
    "_plural",
    "_puede",
    "_tarea",
    "_tarjeta_flujo",
    "cobranza_vencida",
    "indicadores_del_mes",
    "otif_del_mes",
    "tarjetas_del_dia",
    "tarjetas_por_decidir",
    "ventas_netas",
]
