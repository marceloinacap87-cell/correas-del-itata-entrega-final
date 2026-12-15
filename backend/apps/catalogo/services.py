"""Fachada de los servicios del catálogo: precios (HU-06), listas de materiales (HU-08) y
materiales de un pedido (HU-09).

La lógica vive en `montos`, `precios` y `listas_materiales`; este módulo re-exporta sus
nombres para que los imports existentes (`apps.catalogo.services`) no cambien.
"""

from apps.comun.montos import pesos

from .listas_materiales import (
    ESTADOS_CON_MATERIALES,
    ComponenteSolicitado,
    LineaMaterialPedido,
    MaterialesPedido,
    crear_version_lista,
    materiales_de_pedido,
    recetas_activas,
)
from .montos import (
    CENTAVOS,
    FACTOR_MAYORISTA,
    IVA,
    TipoMonto,
    con_iva,
    neto_desde,
    neto_desde_total,
    total_consumidor,
)
from .precios import (
    FilaPrecios,
    SinPrecioVigenteError,
    anular_precio,
    canal_de_precio,
    precio_vigente,
    precios_vigentes,
    puede_anularse,
    registrar_precio,
    resumen_precios,
)

__all__ = [
    "CENTAVOS",
    "ComponenteSolicitado",
    "ESTADOS_CON_MATERIALES",
    "FACTOR_MAYORISTA",
    "FilaPrecios",
    "IVA",
    "LineaMaterialPedido",
    "MaterialesPedido",
    "SinPrecioVigenteError",
    "TipoMonto",
    "anular_precio",
    "canal_de_precio",
    "con_iva",
    "crear_version_lista",
    "materiales_de_pedido",
    "neto_desde",
    "neto_desde_total",
    "pesos",
    "precio_vigente",
    "precios_vigentes",
    "puede_anularse",
    "recetas_activas",
    "registrar_precio",
    "resumen_precios",
    "total_consumidor",
]
