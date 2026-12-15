"""Permisos del catálogo: precios, materiales y catálogo web."""

import rules

from apps.cuentas.rules import es_dueno, es_jefe_bodega, es_jefe_comercial

rules.add_perm("catalogo.ver_precios", es_dueno | es_jefe_comercial)
rules.add_perm("catalogo.gestionar_precios", es_dueno | es_jefe_comercial)
rules.add_perm("catalogo.ver_materiales", es_dueno | es_jefe_bodega)
rules.add_perm("catalogo.gestionar_listas", es_dueno)
rules.add_perm("catalogo.gestionar_catalogo_web", es_dueno | es_jefe_comercial)
