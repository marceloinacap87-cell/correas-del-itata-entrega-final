"""reservar_pt con una línea ya entregada completa (regresión de KeyError)."""

from datetime import date
from decimal import Decimal
from uuid import uuid4

import pytest
from django.db import transaction

from apps.catalogo.models import Variante
from apps.cuentas.models import Rol
from apps.inventario.models import StockProductoTerminado, TipoMovimientoPT
from apps.inventario.productos_terminados import registrar_movimiento_pt, reservar_pt
from apps.ventas.models import Canal, EstadoPedido, LineaPedido, Pedido

pytestmark = pytest.mark.django_db


def test_reserva_solo_las_lineas_con_saldo_pendiente(catalogo, variante, empresa, crear_usuario):
    entregada = Variante.objects.exclude(pk=variante.pk).first()
    bodega = crear_usuario(Rol.JEFE_BODEGA)
    registrar_movimiento_pt(
        usuario=bodega,
        variante=variante,
        tipo=TipoMovimientoPT.ENTRADA_INICIAL,
        cantidad=5,
        referencia="CARGA-PT",
        motivo="Stock inicial",
        clave=uuid4(),
    )
    pedido = Pedido.objects.create(
        numero=9101,
        cliente=empresa,
        canal=Canal.PORTAL,
        estado=EstadoPedido.CONFIRMADO,
        fecha_comprometida=date(2026, 12, 1),
    )
    # La variante de esta línea ya se entregó completa y no tiene stock registrado.
    LineaPedido.objects.create(
        pedido=pedido,
        variante=entregada,
        cantidad=2,
        precio_neto=Decimal("1000"),
        cantidad_entregada=2,
    )
    LineaPedido.objects.create(
        pedido=pedido, variante=variante, cantidad=3, precio_neto=Decimal("1000")
    )

    with transaction.atomic():
        reservas = reservar_pt(pedido)

    assert [(r.variante_id, r.cantidad) for r in reservas] == [(variante.pk, 3)]
    assert StockProductoTerminado.objects.get(variante=variante).stock_reservado == 3
