"""Fixtures comunes de las pruebas: usuarios, segundo factor, catálogo y clientes del caso.

Las de catálogo y clientes las usan las pruebas de ventas y del portal; un módulo puede
redefinir una fixture con el mismo nombre para su propio caso.
"""

from collections.abc import Callable
from datetime import date
from decimal import Decimal
from typing import Any

import pytest
from allauth.mfa.models import Authenticator
from django.db import connection
from django.db.migrations.executor import MigrationExecutor

from apps.catalogo.models import CanalPrecio, Color, PrecioCliente, Producto, Variante
from apps.cuentas.models import Rol, Usuario
from apps.ventas.models import Cliente, TipoCliente

CLAVE = "clave-de-prueba-larga"  # noqa: S105


@pytest.fixture
def crear_usuario(db: Any) -> Callable[..., Usuario]:
    """Fábrica de usuarios con correo y nombre únicos y la clave CLAVE.

    Un cliente empresa sin `cliente` recibe uno nuevo, porque la base exige que lo tenga.
    """
    contador = {"creados": 0}

    def _crear(rol: str = Rol.DUENO, **campos: Any) -> Usuario:
        contador["creados"] += 1
        numero = contador["creados"]
        if rol == Rol.CLIENTE_EMPRESA and "cliente" not in campos:
            campos["cliente"] = Cliente.objects.create(
                razon_social=f"Cliente {numero}", tipo=TipoCliente.EMPRESA
            )
        return Usuario.objects.create_user(
            correo=campos.pop("correo", f"u{numero}@talabarteriachillan.test"),
            password=CLAVE,
            nombre=campos.pop("nombre", f"Usuario {numero}"),
            rol=rol,
            **campos,
        )

    return _crear


@pytest.fixture
def con_totp() -> Callable[[Usuario], Usuario]:
    """Activa un TOTP de prueba al usuario, para pasar el middleware de segundo factor."""

    def _activar(usuario: Usuario) -> Usuario:
        Authenticator.objects.create(
            user=usuario, type=Authenticator.Type.TOTP, data={"secret": "x"}
        )
        return usuario

    return _activar


@pytest.fixture
def catalogo(db: Any) -> dict[str, Any]:
    """C4-L y C3-L con sus 12 variantes cada uno y precios generales por canal."""
    productos = {}
    for codigo, ancho, empresa, persona in (
        ("C4-L", 4, "10000", "12605.04"),
        ("C3-L", 3, "9000", "10924.37"),
    ):
        producto = Producto.objects.create(codigo=codigo, nombre=f"{ancho} cm lisa", ancho_cm=ancho)
        for color in Color.values:
            for largo in (90, 100, 110, 120):
                Variante.objects.create(producto=producto, color=color, largo_cm=largo)
        for canal, precio in ((CanalPrecio.EMPRESA, empresa), (CanalPrecio.CONSUMIDOR, persona)):
            PrecioCliente.objects.create(
                producto=producto,
                canal=canal,
                precio_neto=Decimal(precio),
                vigente_desde=date(2026, 1, 1),
            )
        productos[codigo] = producto
    return productos


@pytest.fixture
def variante(catalogo: dict[str, Any]) -> Variante:
    """C4-L negra de 100 cm."""
    return Variante.objects.get(producto=catalogo["C4-L"], color=Color.NEGRO, largo_cm=100)


@pytest.fixture
def empresa(db: Any) -> Cliente:
    """Cliente empresa CL-04 del caso."""
    return Cliente.objects.create(
        codigo="CL-04", razon_social="Agroferretería Chillán", tipo=TipoCliente.EMPRESA
    )


@pytest.fixture
def consumidor(db: Any) -> Cliente:
    """Cliente consumidor, sin pedido mínimo."""
    return Cliente.objects.create(razon_social="Ana Pérez", tipo=TipoCliente.CONSUMIDOR)


@pytest.fixture
def administracion(crear_usuario: Any) -> Any:
    """Usuaria con rol de administración."""
    return crear_usuario(rol=Rol.ADMINISTRACION, nombre="Carolina Riquelme")


@pytest.fixture
def jefe_comercial(crear_usuario: Any) -> Any:
    return crear_usuario(rol=Rol.JEFE_COMERCIAL, nombre="Carolina Riquelme")


@pytest.fixture
def jefe_bodega(crear_usuario: Any) -> Any:
    return crear_usuario(rol=Rol.JEFE_BODEGA, nombre="Jefe de bodega")


@pytest.fixture
def restaurar_migraciones(transactional_db: Any) -> Any:
    """Deja el esquema completo después de una prueba que revierte migraciones, pase o falle.

    Revertir una app también revierte las migraciones de otras apps que dependen de ella; volver
    a avanzar solo esa app no las reaplica. Sin esto, las pruebas siguientes heredan una base a
    medias (en PostgreSQL faltaba `ventas_pedido.origen_atencion` y fallaban las de concurrencia).
    """
    yield
    ejecutor = MigrationExecutor(connection)
    ejecutor.migrate(ejecutor.loader.graph.leaf_nodes())
    pendientes = MigrationExecutor(connection).migration_plan(ejecutor.loader.graph.leaf_nodes())
    assert not pendientes, f"Quedaron migraciones sin aplicar: {pendientes}"
