"""Permisos del panel BI por área y rol activo (HU-102, T15.7)."""

import rules

from apps.cuentas.models import Rol
from apps.cuentas.rules import (
    es_dueno,
    es_finanzas,
    es_jefe_bodega,
    es_jefe_comercial,
    es_jefe_produccion,
)

from .models import CodigoAreaBI

AREAS_POR_ROL: dict[str, tuple[str, ...]] = {
    Rol.DUENO: (
        CodigoAreaBI.GENERAL,
        CodigoAreaBI.COMERCIAL,
        CodigoAreaBI.PRODUCCION,
        CodigoAreaBI.BODEGA,
        CodigoAreaBI.FINANZAS,
    ),
    Rol.JEFE_COMERCIAL: (CodigoAreaBI.COMERCIAL,),
    Rol.JEFE_PRODUCCION: (CodigoAreaBI.PRODUCCION,),
    Rol.JEFE_BODEGA: (CodigoAreaBI.BODEGA,),
    Rol.FINANZAS: (CodigoAreaBI.FINANZAS,),
}


@rules.predicate
def puede_ver_area_bi(usuario, area=None) -> bool:
    if not getattr(usuario, "is_active", False):
        return False
    permitidas = AREAS_POR_ROL.get(getattr(usuario, "rol", ""), ())
    if not permitidas:
        return False
    if area is None:
        return True
    codigo = getattr(area, "codigo", area)
    return str(codigo) in permitidas


es_usuario_bi = es_dueno | es_jefe_comercial | es_jefe_produccion | es_jefe_bodega | es_finanzas

rules.add_perm("bi.ver_panel", es_usuario_bi)
rules.add_perm("bi.ver_area", puede_ver_area_bi)
rules.add_perm("bi.ejecutar_carga", es_dueno)
