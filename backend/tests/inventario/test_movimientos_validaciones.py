"""HU-10 y RN-06: validaciones del servicio de movimientos que no pasan por la pantalla.

Cada caso comprueba que el rechazo no deja movimiento, no cambia el stock y no escribe
en la bitácora.
"""

from decimal import Decimal
from uuid import uuid4

import pytest
from django.core.exceptions import PermissionDenied, ValidationError

from apps.catalogo.models import Material, TipoMaterial, Unidad
from apps.cuentas.models import Bitacora, Rol
from apps.inventario.models import MovimientoInventario, TipoMovimiento
from apps.inventario.movimientos import (
    MAX_STOCK,
    aprobar_ajuste,
    registrar_merma_taller,
    registrar_movimiento,
)

pytestmark = pytest.mark.django_db


@pytest.fixture
def material():
    return Material.objects.create(
        codigo="CU-VAL",
        nombre="Cuero para validaciones",
        tipo=TipoMaterial.CUERO,
        unidad=Unidad.PIEL,
        stock_fisico=Decimal("8"),
        stock_reservado=Decimal("3"),
    )


@pytest.fixture
def dueno(crear_usuario):
    return crear_usuario(rol=Rol.DUENO)


def _sin_efecto(material, stock=Decimal("8")):
    material.refresh_from_db()
    assert material.stock_fisico == stock
    assert not MovimientoInventario.objects.exists()
    assert not Bitacora.objects.filter(
        accion__in=["registrar_movimiento", "proponer_ajuste"]
    ).exists()


@pytest.mark.parametrize(
    ("tipo", "cantidad", "motivo", "mensaje"),
    [
        (TipoMovimiento.ENTRADA, Decimal("NaN"), "", "finita"),
        (TipoMovimiento.ENTRADA, Decimal("Infinity"), "", "finita"),
        ("regalo", Decimal("1"), "", "tipo de movimiento"),
        (TipoMovimiento.ENTRADA, Decimal("0"), "", "distinta de cero"),
        (TipoMovimiento.ENTRADA, Decimal("-1"), "", "positivas"),
        (TipoMovimiento.CONSUMO, Decimal("1"), "", "negativos"),
        (TipoMovimiento.MERMA, Decimal("2"), "", "negativos"),
        (TipoMovimiento.AJUSTE, Decimal("1"), "   ", "motivo del ajuste"),
        (TipoMovimiento.AJUSTE, Decimal("1"), "x" * 201, "largo permitido"),
        (TipoMovimiento.CONSUMO, Decimal("-6"), "", "afectaría las reservas"),
        (TipoMovimiento.ENTRADA, MAX_STOCK, "", "máximo permitido"),
    ],
    ids=[
        "nan",
        "infinito",
        "tipo",
        "cero",
        "entrada_negativa",
        "consumo_positivo",
        "merma_positiva",
        "ajuste_sin_motivo",
        "motivo_largo",
        "invade_reserva",
        "tope",
    ],
)
def test_movimiento_invalido_no_cambia_nada(dueno, material, tipo, cantidad, motivo, mensaje):
    with pytest.raises(ValidationError) as error:
        registrar_movimiento(
            usuario=dueno,
            material_id=material.pk,
            tipo=tipo,
            cantidad=cantidad,
            clave=uuid4(),
            motivo=motivo,
        )
    assert mensaje in " ".join(error.value.messages)
    _sin_efecto(material)


def test_mas_de_dos_decimales_se_rechaza(dueno, material):
    with pytest.raises(ValidationError):
        registrar_movimiento(
            usuario=dueno,
            material_id=material.pk,
            tipo=TipoMovimiento.ENTRADA,
            cantidad=Decimal("1.005"),
            clave=uuid4(),
        )
    _sin_efecto(material)


@pytest.mark.parametrize(
    "rol",
    [Rol.OPERARIO, Rol.CLIENTE_EMPRESA, Rol.CONSUMIDOR],
    ids=["operario", "cliente_empresa", "consumidor"],
)
def test_roles_sin_permiso_no_registran_ni_aprueban(crear_usuario, material, rol):
    usuario = crear_usuario(rol=rol)
    with pytest.raises(PermissionDenied):
        registrar_movimiento(
            usuario=usuario,
            material_id=material.pk,
            tipo=TipoMovimiento.ENTRADA,
            cantidad=Decimal("1"),
            clave=uuid4(),
        )
    with pytest.raises(PermissionDenied):
        aprobar_ajuste(usuario=usuario, movimiento_id=1)
    _sin_efecto(material)


def test_administracion_propone_pero_no_aprueba_ajustes(jefe_bodega, dueno, material):
    propuesta = registrar_movimiento(
        usuario=jefe_bodega,
        material_id=material.pk,
        tipo=TipoMovimiento.AJUSTE,
        cantidad=Decimal("-1"),
        clave=uuid4(),
        motivo="Diferencia de conteo",
    )
    assert propuesta.aplicado_en is None
    with pytest.raises(PermissionDenied):
        aprobar_ajuste(usuario=jefe_bodega, movimiento_id=propuesta.pk)
    material.refresh_from_db()
    assert material.stock_fisico == Decimal("8")
    aprobar_ajuste(usuario=dueno, movimiento_id=propuesta.pk)
    aprobar_ajuste(usuario=dueno, movimiento_id=propuesta.pk)
    material.refresh_from_db()
    assert material.stock_fisico == Decimal("7")
    assert Bitacora.objects.filter(accion="aprobar_ajuste").count() == 1


def test_clave_reutilizada_con_otros_datos_se_rechaza(dueno, jefe_bodega, material):
    clave = uuid4()
    datos = {
        "material_id": material.pk,
        "tipo": TipoMovimiento.ENTRADA,
        "cantidad": Decimal("2"),
        "clave": clave,
    }
    primero = registrar_movimiento(usuario=dueno, **datos)
    assert registrar_movimiento(usuario=dueno, **datos) == primero
    with pytest.raises(ValidationError, match="ya se usó"):
        registrar_movimiento(usuario=dueno, **{**datos, "cantidad": Decimal("3")})
    with pytest.raises(ValidationError, match="ya se usó"):
        registrar_movimiento(usuario=jefe_bodega, **datos)
    material.refresh_from_db()
    assert material.stock_fisico == Decimal("10")
    assert MovimientoInventario.objects.count() == 1


def test_merma_de_taller_exige_permiso_y_cantidad_positiva(crear_usuario, material):
    operario = crear_usuario(rol=Rol.OPERARIO)
    cliente = crear_usuario(rol=Rol.CLIENTE_EMPRESA)
    with pytest.raises(PermissionDenied):
        registrar_merma_taller(
            usuario=cliente,
            material_id=material.pk,
            cantidad=Decimal("1"),
            defecto_id=1,
            motivo="x",
        )
    for cantidad in (Decimal("0"), Decimal("-1"), Decimal("NaN")):
        with pytest.raises(ValidationError):
            registrar_merma_taller(
                usuario=operario,
                material_id=material.pk,
                cantidad=cantidad,
                defecto_id=1,
                motivo="x",
            )
    _sin_efecto(material)
    merma = registrar_merma_taller(
        usuario=operario,
        material_id=material.pk,
        cantidad=Decimal("0.5"),
        defecto_id=7,
        motivo="Corte desviado",
    )
    material.refresh_from_db()
    assert merma.cantidad == Decimal("-0.5") and merma.referencia == "Defecto 7"
    assert material.stock_fisico == Decimal("7.5")
    assert Bitacora.objects.filter(accion="registrar_movimiento", usuario=operario).count() == 1
