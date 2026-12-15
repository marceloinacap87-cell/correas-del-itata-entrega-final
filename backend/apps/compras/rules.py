"""Permisos para aprobar y tramitar órdenes de compra."""

import rules

from apps.cuentas.rules import es_dueno, es_finanzas, es_jefe_bodega

rules.add_perm("compras.aprobar_orden", es_dueno)
rules.add_perm("compras.tramitar_orden", es_dueno | es_jefe_bodega)
rules.add_perm("compras.gestionar_cuentas", es_dueno | es_finanzas)
