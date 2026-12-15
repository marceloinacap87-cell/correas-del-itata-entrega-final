"""Permisos para preparar las órdenes de fabricación."""

import rules

from apps.cuentas.rules import es_dueno, es_jefe_bodega, es_jefe_produccion, es_operario

rules.add_perm("produccion.generar_orden", es_dueno | es_jefe_produccion)
rules.add_perm("produccion.ver_ordenes", es_dueno | es_jefe_produccion)
rules.add_perm("produccion.registrar_avance", es_operario | es_dueno | es_jefe_produccion)
rules.add_perm("produccion.recibir_lote", es_dueno | es_jefe_bodega)
