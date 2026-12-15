import rules

from apps.cuentas.rules import (
    es_dueno,
    es_finanzas,
    es_jefe_bodega,
    es_jefe_comercial,
    es_jefe_produccion,
)

rules.add_perm("notificaciones.configurar", es_dueno)
rules.add_perm("notificaciones.ver_historial", es_dueno)
rules.add_perm(
    "notificaciones.atender",
    es_dueno | es_finanzas | es_jefe_bodega | es_jefe_comercial | es_jefe_produccion,
)
