"""Permisos de la app flujo (bandeja de traspasos, trazabilidad y trabajos, HU-108 a HU-113)."""

from typing import Any

import rules

from apps.cuentas.rules import (
    es_administracion,
    es_dueno,
    es_finanzas,
    es_jefe_bodega,
    es_jefe_comercial,
    es_jefe_produccion,
    es_operario,
)

es_interno_flujo = (
    es_dueno
    | es_administracion
    | es_finanzas
    | es_jefe_produccion
    | es_jefe_bodega
    | es_jefe_comercial
)

es_trabajador_flujo = es_interno_flujo | es_operario

es_supervision_flujo = (
    es_dueno | es_finanzas | es_jefe_produccion | es_jefe_bodega | es_jefe_comercial
)


@rules.predicate
def es_trabajo_del_operario(usuario: Any, pedido: Any) -> bool:
    """True si el pedido tiene lotes asignados a las estaciones del operario o avances propios."""
    if pedido is None or not getattr(usuario, "is_authenticated", False) or not usuario.is_active:
        return False
    from .trabajos import pedido_asignado_a_operario

    return pedido_asignado_a_operario(usuario, pedido)


rules.add_perm("flujo.ver_bandeja", es_trabajador_flujo)
rules.add_perm("flujo.ver_trazabilidad", es_supervision_flujo)
rules.add_perm("flujo.ver_tablero", es_supervision_flujo)
rules.add_perm("flujo.configurar_tiempos", es_dueno)

# HU-112: lista y ficha compartida de trabajos (separado de ventas.consultar_pedidos_internos).
rules.add_perm("flujo.ver_trabajos", es_trabajador_flujo)
rules.add_perm(
    "flujo.ver_ficha_trabajo", es_interno_flujo | (es_operario & es_trabajo_del_operario)
)

# HU-113: documentos operativos imprimibles (permiso por documento).
rules.add_perm(
    "flujo.ver_ficha_operativa",
    (es_dueno | es_jefe_comercial | es_jefe_produccion | es_jefe_bodega)
    | (es_operario & es_trabajo_del_operario),
)
rules.add_perm(
    "flujo.ver_boleta_operativa",
    es_dueno | es_jefe_comercial | es_jefe_bodega | es_finanzas,
)
rules.add_perm(
    "flujo.ver_datos_envio",
    es_dueno | es_jefe_comercial | es_jefe_bodega,
)
