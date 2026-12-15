"""Servicios de mezcla de colores y deuda vigente de proveedores."""

from decimal import Decimal

import pytest
from django.core.exceptions import PermissionDenied

from apps.compras.cuentas import confirmar_deuda
from apps.compras.models import MezclaColores, Proveedor
from apps.compras.ordenes import configurar_mezcla
from apps.cuentas.models import Bitacora, Rol

pytestmark = pytest.mark.django_db


@pytest.fixture
def proveedor():
    return Proveedor.objects.create(
        nombre="Curtiembre de prueba", condicion_pago="Crédito", cupo_credito=1_000_000
    )


def test_configurar_mezcla_crea_actualiza_y_registra_solo_cambios(crear_usuario):
    dueno = crear_usuario(rol=Rol.DUENO)
    configurar_mezcla(dueno, {"negro": 50, "cafe": 30, "miel": 20})
    configurar_mezcla(dueno, {"negro": 50, "cafe": 30, "miel": 20})
    assert Bitacora.objects.filter(accion="configurar_mezcla_compras").count() == 1
    mezcla = configurar_mezcla(dueno, {"negro": 0, "cafe": 100, "miel": 0})
    assert (mezcla.negro, mezcla.cafe, mezcla.miel) == (0, 100, 0)
    assert MezclaColores.objects.get(pk=1).cafe == 100
    assert Bitacora.objects.filter(accion="configurar_mezcla_compras").count() == 2


def test_confirmar_deuda_registra_el_cambio(crear_usuario, proveedor):
    dueno = crear_usuario(rol=Rol.DUENO)
    confirmar_deuda(dueno, proveedor.pk, Decimal(80000), "Estado de cuenta")
    confirmar_deuda(dueno, proveedor.pk, Decimal(80000), "Estado de cuenta")
    proveedor.refresh_from_db()
    assert proveedor.deuda_vigente == Decimal(80000)
    registro = Bitacora.objects.get(accion="confirmar_deuda_proveedor")
    assert "sin confirmar a 80000" in registro.motivo
    with pytest.raises(Proveedor.DoesNotExist):
        confirmar_deuda(dueno, proveedor.pk + 999, Decimal(1), "Otro")


def test_servicios_niegan_a_quien_no_aprueba_ordenes(crear_usuario, proveedor):
    finanzas = crear_usuario(rol=Rol.FINANZAS)
    with pytest.raises(PermissionDenied):
        configurar_mezcla(finanzas, {"negro": 100, "cafe": 0, "miel": 0})
    with pytest.raises(PermissionDenied):
        confirmar_deuda(finanzas, proveedor.pk, Decimal(1), "Sin permiso")
    proveedor.refresh_from_db()
    assert proveedor.deuda_vigente is None
    assert not MezclaColores.objects.exists()
    assert not Bitacora.objects.exists()
