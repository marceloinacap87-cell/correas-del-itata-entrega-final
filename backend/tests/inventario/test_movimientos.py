"""HU-10: movimientos, reservas vigentes y aprobación de ajustes."""

from concurrent.futures import ThreadPoolExecutor
from decimal import Decimal
from threading import Barrier
from uuid import uuid4

import pytest
from django.core.exceptions import ValidationError
from django.db import connection, connections
from django.urls import reverse

from apps.catalogo.models import Material, TipoMaterial, Unidad
from apps.cuentas.models import Bitacora, Rol
from apps.inventario.models import MovimientoInventario
from apps.inventario.movimientos import registrar_movimiento

pytestmark = pytest.mark.django_db


@pytest.fixture
def material():
    return Material.objects.create(
        codigo="CU-10",
        nombre="Cuero para movimientos",
        tipo=TipoMaterial.CUERO,
        unidad=Unidad.PIEL,
        stock_fisico=Decimal("8"),
        stock_reservado=Decimal("3"),
    )


@pytest.fixture
def navegador(client, jefe_bodega, con_totp):
    client.force_login(con_totp(jefe_bodega))
    return client


def _datos(material, tipo, cantidad, motivo=""):
    return {
        "material": material.pk,
        "tipo": tipo,
        "cantidad": cantidad,
        "motivo": motivo,
        "clave": str(uuid4()),
    }


def test_entrada_consumo_y_reintento(navegador, material):
    url = reverse("inventario")
    entrada = _datos(material, "entrada", "2.50")
    assert navegador.post(url, entrada).status_code == 302
    assert navegador.post(url, entrada).status_code == 302
    consumo = _datos(material, "consumo", "-1.25")
    respuesta = navegador.post(url, consumo, follow=True)
    material.refresh_from_db()
    assert material.stock_fisico == Decimal("9.25")
    assert material.disponible == Decimal("6.25")
    assert MovimientoInventario.objects.count() == 2
    assert Bitacora.objects.filter(accion="registrar_movimiento").count() == 2
    assert "Historial de movimientos" in respuesta.content.decode()


@pytest.mark.parametrize(
    ("tipo", "cantidad", "mensaje"),
    [
        ("ajuste", "1", "Indica el motivo del ajuste"),
        ("entrada", "-1", "Las entradas son positivas"),
        ("consumo", "-6", "supera el stock disponible"),
        ("merma", "-6", "supera el stock disponible"),
    ],
)
def test_movimiento_invalido_no_cambia_stock(navegador, material, tipo, cantidad, mensaje):
    respuesta = navegador.post(reverse("inventario"), _datos(material, tipo, cantidad))
    assert mensaje in respuesta.content.decode()
    material.refresh_from_db()
    assert material.stock_fisico == 8
    assert not MovimientoInventario.objects.exists()
    assert not Bitacora.objects.exists()


def test_administracion_propone_y_solo_dueno_aplica(
    navegador, material, jefe_bodega, crear_usuario, con_totp
):
    respuesta = navegador.post(
        reverse("inventario"), _datos(material, "ajuste", "-2", "Recuento de bodega"), follow=True
    )
    assert "pendiente de aprobación" in respuesta.content.decode()
    ajuste = MovimientoInventario.objects.get()
    material.refresh_from_db()
    assert material.stock_fisico == 8 and ajuste.aplicado_en is None
    url = reverse("aprobar_ajuste", args=[ajuste.pk])
    assert navegador.post(url).status_code == 403
    dueno = con_totp(crear_usuario(rol=Rol.DUENO))
    navegador.force_login(dueno)
    assert navegador.get(url).status_code == 405
    assert navegador.post(url).status_code == 302
    assert navegador.post(url).status_code == 302
    ajuste.refresh_from_db()
    material.refresh_from_db()
    assert material.stock_fisico == 6
    assert ajuste.usuario == jefe_bodega and ajuste.aprobado_por == dueno
    assert Bitacora.objects.get(accion="aprobar_ajuste").motivo == "Recuento de bodega"


def test_al_aprobar_se_revisa_el_saldo_actual(navegador, material, crear_usuario, con_totp):
    url = reverse("inventario")
    navegador.post(url, _datos(material, "ajuste", "-5", "Recuento"))
    navegador.post(url, _datos(material, "consumo", "-2"))
    ajuste = MovimientoInventario.objects.get(tipo="ajuste")
    navegador.force_login(con_totp(crear_usuario(rol=Rol.DUENO)))
    respuesta = navegador.post(reverse("aprobar_ajuste", args=[ajuste.pk]), follow=True)
    assert "supera el stock disponible" in respuesta.content.decode()
    ajuste.refresh_from_db()
    material.refresh_from_db()
    assert ajuste.aplicado_en is None and material.stock_fisico == 6


@pytest.mark.parametrize("rol", [Rol.OPERARIO, Rol.CLIENTE_EMPRESA, Rol.CONSUMIDOR])
def test_roles_externos_no_ven_ni_modifican_inventario(client, crear_usuario, material, rol):
    client.force_login(crear_usuario(rol=rol))
    url = reverse("inventario")
    assert client.get(url).status_code == 403
    assert client.post(url, _datos(material, "entrada", "1")).status_code == 403


@pytest.mark.django_db(transaction=True)
@pytest.mark.skipif(connection.vendor != "postgresql", reason="Requiere bloqueo de filas real")
def test_consumos_simultaneos_respetan_reservas(jefe_bodega, material):
    barrera = Barrier(2, timeout=5)

    def consumir() -> bool:
        try:
            barrera.wait()
            registrar_movimiento(
                usuario=jefe_bodega,
                material_id=material.pk,
                tipo="consumo",
                cantidad=Decimal("-4"),
                clave=uuid4(),
            )
        except ValidationError as error:
            assert "stock disponible" in str(error)
            return False
        finally:
            connections.close_all()
        return True

    with ThreadPoolExecutor(max_workers=2) as hilos:
        envios = [hilos.submit(consumir) for _ in range(2)]
        assert sum(envio.result(timeout=10) for envio in envios) == 1
    material.refresh_from_db()
    assert material.stock_fisico == 4 and material.stock_reservado == 3
    assert MovimientoInventario.objects.count() == 1
