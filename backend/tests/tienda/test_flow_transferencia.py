from datetime import timedelta
from decimal import Decimal
from unittest.mock import Mock

import pytest
from django.urls import reverse
from django.utils import timezone

from apps.cuentas.models import Bitacora
from apps.facturacion.models import EstadoPago, MedioPago, Pago
from apps.inventario.models import EstadoReserva, Reserva
from apps.tienda import flow
from apps.tienda.models import EncargoTienda
from apps.tienda.tasks import conciliar_pagos_vencidos
from apps.ventas.models import EstadoPedido, Pedido

from .test_checkout import _datos_checkout

pytestmark = pytest.mark.django_db


def _respuesta_http(datos: dict) -> Mock:
    resp = Mock()
    resp.raise_for_status = Mock()
    resp.json.return_value = datos
    return resp


def test_firma_flow_ordena_parametros():
    firma_a = flow.firmar({"b": "2", "a": "1", "s": "ignorar"}, "secreto")
    firma_b = flow.firmar({"a": "1", "b": "2"}, "secreto")
    assert firma_a == firma_b
    assert len(firma_a) == 64


@pytest.mark.parametrize("resultado", ["autorizar", "rechazar"])
def test_flow_simulado_local(client, variante, material, resultado):
    url, datos = _datos_checkout(client, variante, "abono")
    datos["medio_pago"] = MedioPago.FLOW
    resp = client.post(url, datos)
    assert resp.status_code == 200
    assert "Simulación local de Flow" in resp.content.decode()
    pago = Pago.objects.get()
    assert pago.medio == MedioPago.FLOW and pago.monto == 7500
    assert client.post(reverse("tienda:simular"), {"resultado": resultado}).status_code == 200
    pago.refresh_from_db()
    pedido = Pedido.objects.get()
    material.refresh_from_db()
    if resultado == "autorizar":
        assert pago.estado == EstadoPago.AUTORIZADO
        assert pedido.estado == EstadoPedido.CONFIRMADO
        assert material.stock_reservado == Decimal("0.10")
        assert Bitacora.objects.filter(accion="autorizar_pago_flow").count() == 1
    else:
        assert pago.estado == EstadoPago.RECHAZADO
        assert pedido.estado == EstadoPedido.CANCELADO
        assert not Reserva.objects.exists()
        assert Bitacora.objects.filter(accion="rechazar_pago_flow").count() == 1


def test_flow_sandbox_real_crea_y_confirma_por_webhook(
    client, variante, material, settings, monkeypatch
):
    settings.FLOW_MODO = "real"
    settings.FLOW_AMBIENTE = "sandbox"
    settings.FLOW_API_KEY = "api-sandbox"
    settings.FLOW_SECRET_KEY = "secret-sandbox"
    post_mock = Mock(
        return_value=_respuesta_http(
            {"url": flow.DESTINOS["sandbox"], "token": "tok-flow-123", "flowOrder": 9001}
        )
    )
    monkeypatch.setattr(flow.requests, "post", post_mock)

    url, datos = _datos_checkout(client, variante, "total", secure=True)
    datos["medio_pago"] = MedioPago.FLOW
    # Sin HTTPS se rechaza en modo real.
    sin_https = client.post(url, datos, secure=False)
    assert "HTTPS" in sin_https.content.decode()
    assert not Pago.objects.exists()

    # Con HTTPS crea la orden en sandbox.flow.cl y muestra formulario GET a pay.php.
    resp = client.post(url, datos, secure=True)
    assert resp.status_code == 200
    html = resp.content.decode()
    assert flow.DESTINOS["sandbox"] in html
    assert "tok-flow-123" in html
    assert post_mock.call_args.args[0] == "https://sandbox.flow.cl/api/payment/create"
    assert "s" in post_mock.call_args.kwargs["data"]

    encargo = EncargoTienda.objects.select_related("pago__pedido").get()
    assert encargo.ambiente == "sandbox" and encargo.pago.token == "tok-flow-123"

    get_mock = Mock(
        return_value=_respuesta_http(
            {
                "commerceOrder": encargo.orden_webpay,
                "amount": 15000,
                "status": flow.ESTADO_PAGADO,
                "paymentData": {"date": "2026-11-22T19:00:00-03:00"},
            }
        )
    )
    monkeypatch.setattr(flow.requests, "get", get_mock)

    webhook = client.post(reverse("tienda:confirmacion_flow"), {"token": "tok-flow-123"})
    assert webhook.status_code == 200
    encargo.pago.refresh_from_db()
    encargo.pago.pedido.refresh_from_db()
    material.refresh_from_db()
    assert encargo.pago.estado == EstadoPago.AUTORIZADO
    assert encargo.pago.pedido.estado == EstadoPedido.CONFIRMADO
    assert material.stock_reservado == Decimal("0.10")
    assert Reserva.objects.filter(estado=EstadoReserva.VIGENTE).count() == 1


def test_flow_retorno_rechazado_y_conciliacion(client, variante, settings, monkeypatch):
    settings.FLOW_MODO = "real"
    settings.FLOW_AMBIENTE = "sandbox"
    settings.FLOW_API_KEY = "api-sandbox"
    settings.FLOW_SECRET_KEY = "secret-sandbox"
    monkeypatch.setattr(
        flow.requests,
        "post",
        Mock(
            return_value=_respuesta_http({"url": flow.DESTINOS["sandbox"], "token": "tok-flow-2"})
        ),
    )

    url, datos = _datos_checkout(client, variante, "abono", secure=True)
    datos["medio_pago"] = MedioPago.FLOW
    assert client.post(url, datos, secure=True).status_code == 200
    encargo = EncargoTienda.objects.select_related("pago__pedido").get()

    monkeypatch.setattr(
        flow.requests,
        "get",
        Mock(
            return_value=_respuesta_http(
                {
                    "commerceOrder": encargo.orden_webpay,
                    "amount": 7500,
                    "status": flow.ESTADO_PENDIENTE,
                }
            )
        ),
    )
    # Vence el encargo y Celery lo concilia como rechazado.
    encargo.vence_en = timezone.now() - timedelta(minutes=10)
    encargo.save(update_fields=["vence_en"])
    assert conciliar_pagos_vencidos() == 1
    encargo.pago.refresh_from_db()
    assert encargo.pago.estado == EstadoPago.RECHAZADO

    retorno = client.get(
        f"{reverse('tienda:retorno_flow')}?encargo={encargo.pago.pedido.clave_operacion}&token=tok-flow-2"
    )
    assert retorno.status_code == 200
    assert "Pago sin autorización" in retorno.content.decode()


@pytest.mark.parametrize("resultado", ["autorizar", "rechazar"])
def test_transferencia_sandbox_inmediata(client, variante, material, resultado):
    url, datos = _datos_checkout(client, variante, "total")
    datos["medio_pago"] = MedioPago.TRANSFERENCIA
    resp = client.post(url, datos)
    assert resp.status_code == 200
    html = resp.content.decode()
    assert "Simulación sandbox de transferencia bancaria" in html
    assert "Banco Sandbox Chile" in html
    pago = Pago.objects.get()
    assert pago.medio == MedioPago.TRANSFERENCIA and pago.monto == 15000

    res = client.post(reverse("tienda:simular"), {"resultado": resultado})
    assert res.status_code == 200
    pago.refresh_from_db()
    pedido = Pedido.objects.get()
    material.refresh_from_db()
    if resultado == "autorizar":
        assert pago.estado == EstadoPago.AUTORIZADO
        assert pedido.estado == EstadoPedido.CONFIRMADO
        assert material.stock_reservado == Decimal("0.10")
        assert Bitacora.objects.filter(accion="autorizar_pago_transferencia").count() == 1
    else:
        assert pago.estado == EstadoPago.RECHAZADO
        assert pedido.estado == EstadoPedido.CANCELADO
        assert not Reserva.objects.exists()


def test_transferencia_bloqueada_sin_sandbox(client, variante, settings):
    settings.TRANSFERENCIA_SIMULACION_HABILITADA = False
    url, datos = _datos_checkout(client, variante, "abono")
    datos["medio_pago"] = MedioPago.TRANSFERENCIA
    resp = client.post(url, datos)
    assert resp.status_code == 200
    assert not Pago.objects.exists()


def test_transferencia_khipu_via_flow_sandbox(client, variante, material, settings, monkeypatch):
    settings.FLOW_MODO = "real"
    settings.FLOW_AMBIENTE = "sandbox"
    settings.FLOW_API_KEY = "api-sandbox"
    settings.FLOW_SECRET_KEY = "secret-sandbox"
    post_mock = Mock(
        return_value=_respuesta_http(
            {"url": flow.DESTINOS["sandbox"], "token": "tok-khipu-456", "flowOrder": 9002}
        )
    )
    monkeypatch.setattr(flow.requests, "post", post_mock)

    url, datos = _datos_checkout(client, variante, "total", secure=True)
    datos["medio_pago"] = MedioPago.TRANSFERENCIA
    resp = client.post(url, datos, secure=True)
    assert resp.status_code == 200
    html = resp.content.decode()
    assert flow.DESTINOS["sandbox"] in html
    assert "tok-khipu-456" in html
    assert "Ir a Khipu (Transferencia)" in html
    assert post_mock.call_args.kwargs["data"]["paymentMethod"] == flow.METODO_KHIPU

    encargo = EncargoTienda.objects.select_related("pago__pedido").get()
    assert encargo.ambiente == "sandbox" and encargo.pago.medio == MedioPago.TRANSFERENCIA

    get_mock = Mock(
        return_value=_respuesta_http(
            {
                "commerceOrder": encargo.orden_webpay,
                "amount": 15000,
                "status": flow.ESTADO_PAGADO,
                "paymentData": {"date": "2026-11-22T22:00:00-03:00"},
            }
        )
    )
    monkeypatch.setattr(flow.requests, "get", get_mock)

    webhook = client.post(reverse("tienda:confirmacion_flow"), {"token": "tok-khipu-456"})
    assert webhook.status_code == 200
    encargo.pago.refresh_from_db()
    assert encargo.pago.estado == EstadoPago.AUTORIZADO
