"""Predicados y permisos por objeto (django-rules). Ver la matriz de 01_DISENO.md §2."""

from typing import Any

import rules

from .models import Rol


def _rol(usuario: Any) -> str | None:
    """Rol del usuario, o None si es anónimo o está desactivado (así no cumple ningún permiso)."""
    if not getattr(usuario, "is_authenticated", False) or not usuario.is_active:
        return None
    return getattr(usuario, "rol", None)


@rules.predicate
def es_dueno(usuario: Any) -> bool:
    """El usuario activo tiene el rol de dueño."""
    return _rol(usuario) == Rol.DUENO


@rules.predicate
def es_administracion(usuario: Any) -> bool:
    """El usuario activo tiene el rol de administración."""
    return _rol(usuario) == Rol.ADMINISTRACION


@rules.predicate
def es_operario(usuario: Any) -> bool:
    """El usuario activo tiene el rol de operario."""
    return _rol(usuario) == Rol.OPERARIO


@rules.predicate
def es_cliente_empresa(usuario: Any) -> bool:
    """El usuario activo tiene el rol de cliente empresa."""
    return _rol(usuario) == Rol.CLIENTE_EMPRESA


@rules.predicate
def es_consumidor(usuario: Any) -> bool:
    """El usuario activo tiene el rol de consumidor."""
    return _rol(usuario) == Rol.CONSUMIDOR


@rules.predicate
def es_finanzas(usuario: Any) -> bool:
    return _rol(usuario) == Rol.FINANZAS


@rules.predicate
def es_jefe_produccion(usuario: Any) -> bool:
    return _rol(usuario) == Rol.JEFE_PRODUCCION


@rules.predicate
def es_jefe_bodega(usuario: Any) -> bool:
    return _rol(usuario) == Rol.JEFE_BODEGA


@rules.predicate
def es_jefe_comercial(usuario: Any) -> bool:
    return _rol(usuario) == Rol.JEFE_COMERCIAL


rules.add_perm("cuentas.administrar_usuarios", es_dueno | es_administracion)
rules.add_perm("privacidad.gestionar", es_dueno | es_administracion)
rules.add_perm("cuentas.ver_bitacora", es_dueno)
rules.add_perm("cuentas.ver_costos", es_dueno | es_finanzas)
es_cliente = es_consumidor | es_cliente_empresa

# Cuentas de clientes (HU-70, HU-71, HU-73, HU-74).
rules.add_perm("cuentas.decidir_solicitud_mayorista", es_dueno)
rules.add_perm("cuentas.revisar_solicitud_mayorista", es_jefe_comercial)
rules.add_perm("cuentas.solicitar_cuenta_mayorista", es_consumidor)
rules.add_perm("tienda.comprar", es_cliente)
rules.add_perm("tienda.ver_mi_cuenta", es_cliente)
