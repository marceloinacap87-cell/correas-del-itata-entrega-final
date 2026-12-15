from datetime import timedelta
from decimal import Decimal
from unittest.mock import Mock

import pytest
from django.test import Client
from django.urls import reverse
from django.utils import timezone
from requests.exceptions import Timeout

from apps.catalogo.models import Material
from apps.cuentas.models import Bitacora
from apps.facturacion.models import EstadoPago, Pago
from apps.inventario.models import EstadoReserva, Reserva
from apps.tienda.models import EncargoTienda
from apps.tienda.tasks import conciliar_pagos_vencidos
from apps.tienda.webpay import DESTINOS
from apps.ventas.models import EstadoPedido, Pedido

from .conftest import con_sesion

pytestmark = pytest.mark.django_db


def _datos_checkout(client, variante, opcion="abono", *, secure=False, usuario=None):
    """Carro con una correa y los datos de entrega, con una sesión de cliente (HU-73)."""
    con_sesion(client, usuario)
    client.post(
        reverse("tienda:inicio"),
        {"accion": "agregar", "variante": variante.pk, "cantidad": 1},
        secure=secure,
    )
    url = reverse("tienda:checkout")
    respuesta = client.get(url, secure=secure)
    return url, {
        "clave": respuesta.context["formulario"]["clave"].value(),
        "nombre": "Ana Compradora",
        "telefono": "912345678",
        "direccion": "Calle Uno 123",
        "ciudad": "Chillán",
        "opcion_pago": opcion,
    }


@pytest.mark.parametrize(
    ("opcion", "monto", "resultado"),
    [
        ("abono", 7500, "autorizar"),
        ("total", 15000, "rechazar"),
    ],
)
def test_checkout_simulado_reserva_y_resuelve_una_vez(
    client, variante, material, opcion, monto, resultado
):
    url, datos = _datos_checkout(client, variante, opcion)
    assert client.post(url, datos).status_code == 200
    assert client.post(url, datos).status_code == 200
    pago = Pago.objects.get()
    pedido = Pedido.objects.get()
    assert pedido.estado == EstadoPedido.PENDIENTE_PAGO and pago.monto == monto
    # El encargo pendiente ocupa cupo, pero no reserva materiales hasta el pago.
    assert not Reserva.objects.exists()
    encargo = EncargoTienda.objects.select_related("usuario").get()
    assert encargo.usuario is not None and encargo.correo == encargo.usuario.correo
    url_simular = reverse("tienda:simular")
    assert (
        Client(enforce_csrf_checks=True).post(url_simular, {"resultado": resultado}).status_code
        == 403
    )
    for _ in range(2):
        assert client.post(url_simular, {"resultado": resultado}).status_code == 200
    pago.refresh_from_db()
    pedido.refresh_from_db()
    material.refresh_from_db()
    if resultado == "autorizar":
        assert pago.estado == EstadoPago.AUTORIZADO and pago.pagado_en
        assert pedido.estado == EstadoPedido.CONFIRMADO
        assert material.stock_reservado == Decimal("0.10")
        reserva = Reserva.objects.get()
        assert reserva.cantidad == Decimal("0.10") and reserva.estado == EstadoReserva.VIGENTE
        assert not EncargoTienda.objects.get().sin_material
        assert client.get(reverse("tienda:inicio")).context["total_correas"] == 0
        assert Bitacora.objects.filter(accion="autorizar_pago_webpay").count() == 1
    else:
        assert pago.estado == EstadoPago.RECHAZADO and pedido.estado == EstadoPedido.CANCELADO
        assert not Reserva.objects.exists()
        assert material.stock_reservado == 0
        assert Bitacora.objects.filter(accion="rechazar_pago_webpay").count() == 1


def test_cotizacion_cambiada_requiere_revision_y_sin_stock_no_bloquea_el_encargo(
    client, variante, material
):
    url, datos = _datos_checkout(client, variante)
    variante.producto.precios.filter(canal="consumidor").update(precio_neto=20000)
    respuesta = client.post(url, datos)
    assert "Cambió el precio o el plazo" in respuesta.content.decode()
    assert not Pedido.objects.exists()
    datos["clave"] = respuesta.context["formulario"]["clave"].value()
    Material.objects.filter(pk=material.pk).update(stock_fisico=0)
    respuesta = client.post(url, datos)
    # Sin reserva al crear: el stock se revisa al autorizar el pago.
    assert "Stock insuficiente" not in respuesta.content.decode()
    assert Pedido.objects.get().estado == EstadoPedido.PENDIENTE_PAGO
    assert Pago.objects.exists() and not Reserva.objects.exists()


@pytest.mark.parametrize(
    ("estado_webpay", "monto", "estado_pedido"),
    [
        ("AUTHORIZED", 7500, EstadoPedido.CONFIRMADO),
        # Monto distinto: a revisión, con materiales y cupo liberados.
        ("AUTHORIZED", 1, EstadoPedido.CANCELADO),
        ("FAILED", 7500, EstadoPedido.CANCELADO),
    ],
)
def test_retorno_webpay_sin_cookie_verifica_identidad_y_recupera_respuesta_perdida(
    client, variante, material, settings, monkeypatch, estado_webpay, monto, estado_pedido
):
    settings.WEBPAY_MODO = "real"
    settings.WEBPAY_CODIGO_COMERCIO = "comercio-de-prueba"
    settings.WEBPAY_API_KEY = "solo-mock"
    sdk = Mock()
    sdk.create.return_value = {"token": "token-prueba", "url": DESTINOS["integracion"]}
    monkeypatch.setattr("apps.tienda.webpay.Transaction.build_for_integration", lambda *_: sdk)
    url, datos = _datos_checkout(client, variante, secure=True)
    respuesta = client.post(url, datos, secure=True)
    assert DESTINOS["integracion"] in respuesta.content.decode()
    encargo = EncargoTienda.objects.get()
    url_retorno = reverse("tienda:retorno") + f"?encargo={encargo.pago.pedido.clave_operacion}"
    assert sdk.create.call_args.args == (
        encargo.orden_webpay,
        encargo.sesion_webpay,
        7500,
        f"https://testserver{url_retorno}",
    )
    navegador = Client(enforce_csrf_checks=True)
    navegador.post(url_retorno, {"token_ws": "inventado"}, secure=True)
    sdk.commit.assert_not_called()
    sdk.commit.side_effect = Timeout()
    pagado_en = timezone.now() - timedelta(minutes=1)
    sdk.status.return_value = {
        "status": estado_webpay,
        "buy_order": encargo.orden_webpay,
        "session_id": encargo.sesion_webpay,
        "response_code": 0 if estado_webpay == "AUTHORIZED" else -1,
        "amount": monto,
        "transaction_date": pagado_en.isoformat(),
    }
    for _ in range(2):
        respuesta = navegador.post(url_retorno, {"token_ws": "token-prueba"}, secure=True)
        assert respuesta.status_code == 200
        assert datos["direccion"] not in respuesta.content.decode()
    sdk.commit.assert_called_once_with("token-prueba")
    sdk.status.assert_called_once_with("token-prueba")
    encargo.refresh_from_db()
    assert encargo.requiere_revision is (monto == 1)
    assert Pedido.objects.get().estado == estado_pedido
    if estado_pedido == EstadoPedido.CONFIRMADO:
        assert Pago.objects.get().pagado_en == pagado_en
        assert Reserva.objects.get().estado == EstadoReserva.VIGENTE
    if estado_pedido == EstadoPedido.CANCELADO:
        assert not Reserva.objects.exists()


def test_vencimiento_de_checkout_libera_cupo_y_stock(client, variante, material):
    url, datos = _datos_checkout(client, variante)
    client.post(url, datos)
    # Vencido hace más que el margen de conciliación (2 minutos por defecto).
    EncargoTienda.objects.update(vence_en=timezone.now() - timedelta(minutes=3))
    assert conciliar_pagos_vencidos() == 1
    assert conciliar_pagos_vencidos() == 0
    assert Pedido.objects.get().estado == EstadoPedido.CANCELADO
    material.refresh_from_db()
    assert material.stock_reservado == 0
