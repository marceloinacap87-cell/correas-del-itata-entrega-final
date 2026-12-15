"""Permisos para cambiar contacto, textos y portada del sitio público."""

import rules

from apps.cuentas.rules import es_administracion, es_dueno

rules.add_perm("sitio.configurar_sitio", es_dueno | es_administracion)
