"""RUT chileno (módulo 11, con propiedades de Hypothesis) y datos tributarios (HU-07)."""

import pytest
from django.core.exceptions import ValidationError
from hypothesis import given
from hypothesis import strategies as st

from apps.ventas.models import Cliente, TipoCliente
from apps.ventas.rut import (
    digito_verificador,
    formatear_rut,
    normalizar_rut,
    rut_es_valido,
    validar_rut,
)


@pytest.mark.parametrize(
    ("rut", "valido"),
    [
        ("11.111.111-1", True),
        ("76.086.428-5", True),
        ("12.345.678-5", True),
        ("12345678-K", False),
        ("10.000.013-k", True),
        ("abc", False),
        ("", False),
    ],
)
def test_rut_conocidos(rut, valido):
    assert rut_es_valido(rut) is valido


def test_normalizar_rut():
    assert normalizar_rut(" 10.000.013-k ") == "10000013-K"
    assert normalizar_rut("100000137") == "10000013-7"


@given(st.integers(min_value=1, max_value=99_999_999))
def test_propiedad_todo_rut_formateado_es_valido(cuerpo):
    assert rut_es_valido(formatear_rut(cuerpo))


@given(st.integers(min_value=1, max_value=99_999_999))
def test_propiedad_cambiar_el_digito_lo_invalida(cuerpo):
    correcto = digito_verificador(cuerpo)
    otro = "0" if correcto != "0" else "1"
    assert not rut_es_valido(f"{cuerpo}-{otro}")


def test_validar_rut_lanza_error_en_espanol():
    with pytest.raises(ValidationError, match="RUT no es válido"):
        validar_rut("12345678-0")


@pytest.mark.django_db
def test_cliente_normaliza_rut_y_guarda_datos_tributarios():
    cliente = Cliente.objects.create(
        codigo="CL-99",
        rut="76.100.001-2" if rut_es_valido("76.100.001-2") else formatear_rut(76_100_001),
        razon_social="Agroferretería de prueba",
        giro="Venta de artículos de ferretería",
        direccion="Av. Libertad 100",
        ciudad="Chillán",
        tipo=TipoCliente.EMPRESA,
    )
    assert "." not in cliente.rut
    assert str(cliente) == "CL-99 Agroferretería de prueba"
    sin_rut = Cliente.objects.create(razon_social="Consumidor", tipo=TipoCliente.CONSUMIDOR, rut="")
    assert sin_rut.rut is None
    assert str(sin_rut) == "Consumidor"


def test_rut_cero_no_es_valido():
    assert not rut_es_valido("0-0")


@pytest.mark.django_db
def test_rut_duplicado_con_otro_formato_se_rechaza_en_la_validacion():
    Cliente.objects.create(
        razon_social="A", tipo=TipoCliente.EMPRESA, rut=formatear_rut(76_100_001)
    )
    otro = Cliente(
        razon_social="B", tipo=TipoCliente.EMPRESA, rut=formatear_rut(76_100_001).lower()
    )
    with pytest.raises(ValidationError) as error:
        otro.full_clean()
    assert "rut" in error.value.message_dict
