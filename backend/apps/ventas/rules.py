"""Permisos de ventas (matriz de 01_DISENO.md §2)."""

from typing import Any

import rules

from apps.cuentas.rules import (
    es_cliente_empresa,
    es_consumidor,
    es_dueno,
    es_finanzas,
    es_jefe_bodega,
    es_jefe_comercial,
    es_jefe_produccion,
)

from .models import TipoCliente


@rules.predicate
def es_cliente_del_pedido(usuario: Any, pedido: Any) -> bool:
    """El pedido es del cliente asociado al usuario."""
    if pedido is None:
        return False
    return bool(usuario.cliente_id) and pedido.cliente_id == usuario.cliente_id


@rules.predicate
def tiene_cliente_empresa(usuario: Any) -> bool:
    """El cliente asociado al usuario es una empresa.

    Se exige junto con el rol `cliente_empresa`: el rol solo dice qué pantallas ve la cuenta,
    y la cuenta podría quedar vinculada por error a un cliente consumidor.
    """
    cliente = getattr(usuario, "cliente", None)
    return cliente is not None and cliente.tipo == TipoCliente.EMPRESA


operacion_comercial = es_dueno | es_jefe_comercial
consulta_interna = operacion_comercial | es_finanzas

rules.add_perm("ventas.registrar_pedido", operacion_comercial)
rules.add_perm("ventas.evaluar_pedido", operacion_comercial)
rules.add_perm("ventas.registrar_despacho", operacion_comercial | es_jefe_bodega)
rules.add_perm("ventas.aprobar_pedido", es_dueno)
rules.add_perm("ventas.solicitar_pedido", es_cliente_empresa & tiene_cliente_empresa)
rules.add_perm("ventas.ver_mis_pedidos", es_cliente_empresa & tiene_cliente_empresa)
rules.add_perm("ventas.ver_bandeja", operacion_comercial)
rules.add_perm("ventas.ver_importes", consulta_interna)
rules.add_perm(
    "ventas.consultar_pedidos_internos",
    consulta_interna | es_jefe_produccion | es_jefe_bodega,
)
rules.add_perm("ventas.gestionar_cobranza", es_dueno | es_finanzas)
rules.add_perm("facturacion.gestionar_documentos", es_dueno | es_finanzas)
rules.add_perm("facturacion.emitir_periodo", es_dueno | es_finanzas)
rules.add_perm("indicadores.ver_costo_real", es_dueno | es_finanzas)
rules.add_perm(
    "ventas.ver_pedido",
    consulta_interna | ((es_cliente_empresa | es_consumidor) & es_cliente_del_pedido),
)
