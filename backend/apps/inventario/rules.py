"""Permisos de inventario: la carga inicial la hacen dueño y administración (HU-13)."""

import rules

from apps.cuentas.rules import es_administracion, es_dueno, es_jefe_bodega

rules.add_perm("inventario.cargar_datos", es_dueno | es_administracion)
rules.add_perm("inventario.registrar_movimiento", es_dueno | es_jefe_bodega)
rules.add_perm("inventario.revisar_materiales", es_dueno | es_jefe_bodega)
rules.add_perm("inventario.aprobar_ajuste", es_dueno)
