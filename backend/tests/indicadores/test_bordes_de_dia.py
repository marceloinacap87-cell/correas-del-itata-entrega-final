"""Bordes de día en los rangos aware de los indicadores (America/Santiago)."""

from datetime import date, datetime
from uuid import uuid4
from zoneinfo import ZoneInfo

import pytest

from apps.comun.fechas import limites_dias
from apps.cuentas.paneles.indicadores import _conteo_por_tramo
from apps.indicadores.consultas import entregados_del_mes, otif
from apps.ventas.models import (
    Canal,
    Despacho,
    EstadoDespacho,
    EstadoPedido,
    MedioDespacho,
    Pedido,
)

pytestmark = pytest.mark.django_db

SANTIAGO = ZoneInfo("America/Santiago")
ULTIMA_HORA = datetime(2026, 10, 31, 23, 30, tzinfo=SANTIAGO)  # 02:30 UTC del 1 de noviembre


def test_entrega_a_las_23_30_del_ultimo_dia_cuenta_en_ese_mes(empresa, crear_usuario):
    pedido = Pedido.objects.create(
        numero=1,
        cliente=empresa,
        canal=Canal.PRESENCIAL,
        estado=EstadoPedido.ENTREGADO,
        fecha_comprometida=date(2026, 10, 31),
    )
    Despacho.objects.create(
        pedido=pedido,
        fecha=date(2026, 10, 31),
        medio=MedioDespacho.RETIRO,
        estado=EstadoDespacho.ENTREGADO,
        bultos=1,
        clave_operacion=uuid4(),
        creado_por=crear_usuario(),
        resuelto_en=ULTIMA_HORA,
    )
    octubre = entregados_del_mes(date(2026, 10, 1), date(2026, 11, 1))
    assert [p.numero for p in octubre] == [1]
    assert otif(octubre) == 1  # entregado el mismo día comprometido, sin líneas pendientes
    assert entregados_del_mes(date(2026, 11, 1), date(2026, 12, 1)) == []


def test_pedido_ingresado_a_las_23_30_del_ultimo_dia_cuenta_en_ese_mes(empresa):
    Pedido.objects.create(
        numero=2, cliente=empresa, canal=Canal.PRESENCIAL, estado=EstadoPedido.EVALUADO
    )
    Pedido.objects.filter(numero=2).update(creado_en=ULTIMA_HORA)
    octubre = limites_dias(date(2026, 10, 1), date(2026, 10, 31))
    noviembre = limites_dias(date(2026, 11, 1), date(2026, 11, 30))
    septiembre = limites_dias(date(2026, 9, 1), date(2026, 9, 30))
    assert _conteo_por_tramo(Pedido.objects.all(), "creado_en", octubre, septiembre) == (1, 0)
    assert _conteo_por_tramo(Pedido.objects.all(), "creado_en", noviembre, octubre) == (0, 1)
