"""Permisos de configuración del taller."""

import rules

from apps.cuentas.rules import es_dueno, es_jefe_produccion

rules.add_perm("planificacion.configurar_taller", es_dueno | es_jefe_produccion)
rules.add_perm("planificacion.simular_urgencias", es_dueno | es_jefe_produccion)
# Aplicar una urgencia cambia compromisos con clientes: decide solo el dueño.
rules.add_perm("planificacion.aplicar_urgencias", es_dueno)
