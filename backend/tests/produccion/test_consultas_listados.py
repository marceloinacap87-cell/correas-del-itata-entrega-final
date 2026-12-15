"""Tope de consultas de los listados de producción e inventario (sin N+1, CLAUDE.md).

Cada prueba compara una vista con 1 y con N filas: el número de consultas no debe crecer.
"""

from decimal import Decimal
from uuid import uuid4

import pytest
from django.db import connection
from django.test.utils import CaptureQueriesContext
from django.urls import reverse

from apps.catalogo.models import Material, TipoMaterial, Unidad
from apps.cuentas.models import Rol
from apps.inventario.models import TipoMovimiento
from apps.inventario.movimientos import registrar_movimiento
from apps.produccion.models import OrdenTrabajo
from apps.produccion.services import generar_orden
from apps.ventas.models import Canal, EstadoPedido, LineaPedido, Pedido

pytestmark = pytest.mark.django_db


@pytest.fixture
def dueno(crear_usuario, con_totp):
    return con_totp(crear_usuario(rol=Rol.DUENO))


def _orden(dueno, empresa, variante, numero: int, cantidad: int = 20) -> OrdenTrabajo:
    pedido = Pedido.objects.create(
        numero=numero,
        cliente=empresa,
        canal=Canal.PRESENCIAL,
        creado_por=dueno,
        estado=EstadoPedido.CONFIRMADO,
    )
    LineaPedido.objects.create(
        pedido=pedido, variante=variante, cantidad=cantidad, precio_neto=10000
    )
    return generar_orden(usuario=dueno, numero_pedido=numero, maximo=10, clave=uuid4())


def _consultas(client, url: str) -> int:
    client.get(url)
    with CaptureQueriesContext(connection) as capturadas:
        respuesta = client.get(url)
    assert respuesta.status_code == 200
    return len(capturadas)


def test_bandeja_de_produccion_no_crece_con_las_ordenes(client, dueno, empresa, variante):
    client.force_login(dueno)
    url = reverse("produccion:bandeja")
    _orden(dueno, empresa, variante, 1)
    una = _consultas(client, url)
    for numero in range(2, 7):
        _orden(dueno, empresa, variante, numero)
    assert _consultas(client, url) == una


def test_detalle_de_orden_no_crece_con_los_lotes(client, dueno, empresa, variante):
    client.force_login(dueno)
    corta = _orden(dueno, empresa, variante, 1, cantidad=10)
    larga = _orden(dueno, empresa, variante, 2, cantidad=60)
    assert corta.lotes.count() == 1
    assert larga.lotes.count() == 6
    una = _consultas(client, reverse("produccion:detalle", args=[corta.numero]))
    assert _consultas(client, reverse("produccion:detalle", args=[larga.numero])) == una


def test_inventario_no_crece_con_los_movimientos(client, dueno):
    client.force_login(dueno)
    url = reverse("inventario")
    material = Material.objects.create(
        codigo="REM-PAS", nombre="Remaches", tipo=TipoMaterial.REMACHE, unidad=Unidad.UNIDAD
    )

    def entrada() -> None:
        registrar_movimiento(
            usuario=dueno,
            material_id=material.pk,
            tipo=TipoMovimiento.ENTRADA,
            cantidad=Decimal(10),
            clave=uuid4(),
            referencia="Prueba",
        )

    entrada()
    una = _consultas(client, url)
    for _ in range(6):
        entrada()
    assert _consultas(client, url) == una
