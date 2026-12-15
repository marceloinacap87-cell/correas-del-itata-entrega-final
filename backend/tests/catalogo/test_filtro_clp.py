"""Filtro `clp`: montos en pesos chilenos con el signo antes del peso."""

from datetime import timedelta
from decimal import Decimal
from io import StringIO
from uuid import uuid4

import pytest
from django.core.management import call_command
from django.template import Context, Template
from django.urls import reverse
from django.utils import timezone

from apps.catalogo.models import Variante
from apps.catalogo.templatetags.montos import clp
from apps.ventas.models import Canal, Cliente, EstadoPedido, LineaPedido, Pedido


@pytest.mark.parametrize(
    ("valor", "esperado"),
    [
        (Decimal("12345"), "$12.345"),
        (Decimal("-12345"), "-$12.345"),
        (-12345, "-$12.345"),
        (Decimal("-1234567.50"), "-$1.234.568"),
        (Decimal("1234567.49"), "$1.234.567"),
        (Decimal("-0.4"), "$0"),
        (0, "$0"),
        (Decimal("999"), "$999"),
        ("-2500", "-$2.500"),
    ],
)
def test_formato_clp(valor, esperado):
    assert clp(valor) == esperado


def test_decimales_opcionales_y_valores_no_numericos():
    assert clp(Decimal("-1100.256"), 2) == "-$1.100,26"
    assert clp(None) is None
    assert clp("por conciliar") == "por conciliar"
    assert clp(True) is True


def test_en_plantilla_se_encadena_con_default_if_none():
    plantilla = Template('{% load montos %}{{ a|clp }} · {{ b|clp|default_if_none:"—" }}')
    assert plantilla.render(Context({"a": Decimal("-12345"), "b": None})) == "-$12.345 · —"


@pytest.mark.django_db
def test_alternativas_muestra_el_margen_negativo_como_monto_chileno(
    client, crear_usuario, con_totp, monkeypatch
):
    dueno = con_totp(crear_usuario(rol="dueno"))
    monkeypatch.delenv("CLAVE_DEMO", raising=False)
    call_command("cargar_caso", forzar=True, stdout=StringIO())
    Pedido.objects.update(estado=EstadoPedido.CANCELADO)
    pedido = Pedido.objects.create(
        numero=998,
        cliente=Cliente.objects.get(codigo="CL-04"),
        creado_por=dueno,
        canal=Canal.PRESENCIAL,
        fecha_solicitada=timezone.localdate() + timedelta(days=30),
        clave_operacion=uuid4(),
    )
    # Un precio de $1 por correa deja el margen sobre materiales bajo cero.
    LineaPedido.objects.create(
        pedido=pedido,
        variante=Variante.objects.get(producto__codigo="C4-L", color="negro", largo_cm=100),
        cantidad=50,
        precio_neto=1,
    )
    client.force_login(dueno)

    respuesta = client.get(reverse("ventas:alternativas", args=[pedido.numero]))

    margen = respuesta.context["comparacion"].margen
    assert margen is not None and margen < 0
    html = respuesta.content.decode()
    assert f"Margen sobre materiales: {clp(margen)}." in html
    assert clp(margen).startswith("-$")
    assert "$-" not in html
    assert "Ingreso neto pendiente: $50." in html
