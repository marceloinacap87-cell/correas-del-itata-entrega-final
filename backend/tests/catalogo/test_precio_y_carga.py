"""Precio vigente por cliente y canal, reparto por largo y carga del catálogo del caso."""

from datetime import date
from decimal import Decimal
from io import StringIO

import pytest
from django.core.management import call_command
from hypothesis import given
from hypothesis import strategies as st

from apps.catalogo.models import CanalPrecio, PrecioCliente, Producto, Variante
from apps.catalogo.services import SinPrecioVigenteError, precio_vigente
from apps.cuentas.management.commands.cargar_caso import repartir_por_largo
from apps.ventas.models import Cliente, EstadoPedido, Pedido, TipoCliente


@pytest.fixture
def producto(db):
    """C4-F, sin precios."""
    return Producto.objects.create(codigo="C4-F", nombre="4 cm con hebilla de fragua", ancho_cm=4)


@pytest.fixture
def cliente(db):
    """Cliente empresa CL-07."""
    return Cliente.objects.create(
        codigo="CL-07", razon_social="Tienda huasa", tipo=TipoCliente.EMPRESA
    )


def _precio(producto, valor, desde, cliente=None, canal=CanalPrecio.EMPRESA):
    """Crea un precio neto directamente en la base, sin pasar por el servicio."""
    return PrecioCliente.objects.create(
        producto=producto,
        cliente=cliente,
        canal=canal,
        precio_neto=Decimal(valor),
        vigente_desde=desde,
    )


@pytest.mark.django_db
def test_precio_vigente_elige_el_mas_reciente_no_futuro(producto, cliente):
    _precio(producto, "13000", date(2026, 1, 1))
    _precio(producto, "13500", date(2026, 6, 1))
    _precio(producto, "14000", date(2027, 1, 1))
    assert precio_vigente(producto, cliente, date(2026, 11, 9)) == Decimal("13500")
    assert precio_vigente(producto, cliente, date(2026, 3, 1)) == Decimal("13000")


@pytest.mark.django_db
def test_precio_especial_del_cliente_gana_al_general(producto, cliente):
    _precio(producto, "13500", date(2026, 6, 1))
    _precio(producto, "12800", date(2026, 1, 1), cliente=cliente)
    otro = Cliente.objects.create(razon_social="Otro", tipo=TipoCliente.EMPRESA)
    assert precio_vigente(producto, cliente, date(2026, 11, 9)) == Decimal("12800")
    assert precio_vigente(producto, otro, date(2026, 11, 9)) == Decimal("13500")


@pytest.mark.django_db
def test_el_canal_lo_define_el_tipo_de_cliente(producto, cliente):
    _precio(producto, "13500", date(2026, 1, 1))
    _precio(producto, "16806.72", date(2026, 1, 1), canal=CanalPrecio.CONSUMIDOR)
    persona = Cliente.objects.create(razon_social="Ana", tipo=TipoCliente.CONSUMIDOR)
    assert precio_vigente(producto, persona, date(2026, 11, 9)) == Decimal("16806.72")


@pytest.mark.django_db
def test_sin_precio_vigente_lanza_error(producto, cliente):
    _precio(producto, "14000", date(2027, 1, 1))
    with pytest.raises(SinPrecioVigenteError, match="C4-F"):
        precio_vigente(producto, cliente, date(2026, 11, 9))
    assert "C4-F" in str(PrecioCliente.objects.get())


@given(st.integers(min_value=0, max_value=5000))
def test_propiedad_reparto_por_largo_es_exacto(cantidad):
    partes = repartir_por_largo(cantidad)
    assert sum(partes) == cantidad
    assert all(parte >= 0 for parte in partes)
    esperados = [cantidad * porcentaje / 100 for porcentaje in (15, 35, 30, 20)]
    assert all(abs(parte - esperado) < 1 for parte, esperado in zip(partes, esperados, strict=True))


def test_reparto_de_150_correas():
    assert repartir_por_largo(150) == [23, 52, 45, 30]


@pytest.mark.django_db
def test_cargar_caso_crea_catalogo_y_pedidos_en_curso(monkeypatch):
    monkeypatch.delenv("CLAVE_DEMO", raising=False)
    call_command("cargar_caso", forzar=True, stdout=StringIO())
    call_command("cargar_caso", forzar=True, stdout=StringIO())
    assert Producto.objects.count() == 4
    assert Variante.objects.count() == 48
    assert PrecioCliente.objects.count() == 8
    c3l_persona = PrecioCliente.objects.get(producto__codigo="C3-L", canal=CanalPrecio.CONSUMIDOR)
    assert c3l_persona.precio_neto == Decimal("10924.37")  # $13.000 con IVA
    pedidos = Pedido.objects.order_by("numero")
    assert [pedido.numero for pedido in pedidos] == [1, 2, 3, 4, 5, 6]
    assert all(pedido.estado == EstadoPedido.CONFIRMADO for pedido in pedidos)
    total = sum(linea.cantidad for pedido in pedidos for linea in pedido.lineas.all())
    assert total == 530  # Tabla B.11
    cl01 = pedidos.get(cliente__codigo="CL-01")
    assert sorted(cl01.lineas.values_list("cantidad", flat=True)) == [23, 30, 45, 52]
    assert cl01.fecha_comprometida == date(2026, 11, 16)


@pytest.mark.django_db
def test_precio_general_duplicado_se_rechaza_tambien_en_sqlite(producto):
    from django.db import IntegrityError, transaction

    _precio(producto, "13500", date(2026, 1, 1))
    with pytest.raises(IntegrityError), transaction.atomic():
        _precio(producto, "13600", date(2026, 1, 1))


@pytest.mark.django_db
def test_precio_especial_debe_calzar_con_el_tipo_de_cliente(producto, cliente):
    from django.core.exceptions import ValidationError

    precio = PrecioCliente(
        producto=producto,
        cliente=cliente,
        canal=CanalPrecio.CONSUMIDOR,
        precio_neto=Decimal("1"),
        vigente_desde=date(2026, 1, 1),
    )
    with pytest.raises(ValidationError, match="canal empresa"):
        precio.full_clean()
    precio.canal = CanalPrecio.EMPRESA
    precio.full_clean()


def test_mayorista_descuenta_10_por_ciento_del_neto_minorista_si_no_hay_precio(producto, cliente):
    desde = date(2026, 1, 1)
    fecha = date(2026, 6, 1)
    _precio(producto, "10000.05", desde, canal=CanalPrecio.CONSUMIDOR)
    _precio(producto, "12000", date(2027, 1, 1), canal=CanalPrecio.CONSUMIDOR)
    persona = Cliente.objects.create(razon_social="Persona", tipo=TipoCliente.CONSUMIDOR)
    _precio(producto, "8000", desde, cliente=persona, canal=CanalPrecio.CONSUMIDOR)
    assert precio_vigente(producto, cliente, fecha) == Decimal("9000.05")
    assert precio_vigente(producto, persona, fecha) == Decimal("8000")
    _precio(producto, "9500", desde)
    assert precio_vigente(producto, cliente, fecha) == Decimal("9500")
    _precio(producto, "9400", desde, cliente=cliente)
    assert precio_vigente(producto, cliente, fecha) == Decimal("9400")
