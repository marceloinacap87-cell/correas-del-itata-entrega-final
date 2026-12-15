"""Pago autorizado tras el cierre, margen de conciliación, vigencia al iniciar y límite por IP."""

from datetime import timedelta
from unittest.mock import Mock

import pytest
import time_machine
from django.core.cache import cache
from django.db import transaction
from django.test import Client, RequestFactory
from django.utils import timezone
from django_ratelimit.core import get_usage

from apps.cuentas.models import Bitacora
from apps.facturacion.models import EstadoPago, Pago
from apps.inventario.models import Reserva
from apps.tienda import checkout
from apps.tienda.models import EncargoTienda
from apps.tienda.tasks import conciliar_pagos_vencidos
from apps.tienda.views_pago import GRUPO_LIMITE_CHECKOUT, _tasa_checkout
from apps.ventas.models import EstadoPedido, Pedido

from .conftest import nueva_cuenta
from .test_checkout import _datos_checkout
from .test_robustez_pago import _encargo, _respuesta, _webpay_real

pytestmark = pytest.mark.django_db


def _encargo_real(settings, variante, *, vence_en=None):
    """Encargo con token de Webpay (integración), vigente salvo que se indique otra cosa."""
    _encargo(variante)
    _webpay_real(settings)
    encargo = EncargoTienda.objects.select_related("pago__pedido").get()
    encargo.ambiente = "integracion"
    if vence_en is not None:
        encargo.vence_en = vence_en
    encargo.save()
    Pago.objects.update(token="token-prueba")
    encargo.pago.refresh_from_db()
    return encargo


# ALTO (a): Webpay autoriza cuando el encargo ya se cerró.


@pytest.mark.parametrize("cierre", ["rechazado", "en_revision"])
def test_autorizacion_tras_cierre_queda_a_revision_sin_reactivar(
    settings, monkeypatch, variante, material, cierre
):
    encargo = _encargo_real(settings, variante)
    respuesta = {
        **_respuesta(encargo),
        "authorization_code": "1213",
        "transaction_date": "2026-11-10T12:00:00Z",
    }

    def consultar(ambiente, token, *, confirmar):
        # Mientras el commit esperaba a Transbank, otro proceso cerró el encargo.
        with transaction.atomic():
            bloqueado = checkout._bloquear_encargo(encargo.pk)
            if cierre == "rechazado":
                checkout._rechazar(bloqueado, "Conciliación: INITIALIZED")
            else:
                checkout._enviar_a_revision(bloqueado, "revisar_pago_webpay", "Prueba")
        return respuesta

    monkeypatch.setattr("apps.tienda.webpay.consultar", consultar)
    resultado = checkout.resolver_pago(encargo.pk, confirmar=True)

    assert resultado.requiere_revision
    encargo.refresh_from_db()
    assert encargo.requiere_revision
    # No se reactiva nada: el pedido sigue cancelado y los materiales liberados.
    esperado = EstadoPago.RECHAZADO if cierre == "rechazado" else EstadoPago.PENDIENTE
    assert Pago.objects.get().estado == esperado
    assert Pedido.objects.get().estado == EstadoPedido.CANCELADO
    assert not Reserva.objects.exists()
    assert not Bitacora.objects.filter(accion="autorizar_pago_webpay").exists()
    registro = Bitacora.objects.get(accion=checkout.ACCION_AUTORIZADO_TRAS_CIERRE)
    assert registro.entidad == "facturacion.pago" and registro.entidad_id == encargo.pago_id
    assert encargo.orden_webpay in registro.motivo and "1213" in registro.motivo
    assert f"${int(encargo.pago.monto)}" in registro.motivo

    # Un segundo retorno no vuelve a llamar a Webpay ni duplica el registro.
    otra = Mock(return_value=respuesta)
    monkeypatch.setattr("apps.tienda.webpay.consultar", otra)
    checkout.resolver_pago(encargo.pk, confirmar=True)
    otra.assert_not_called()
    assert Bitacora.objects.filter(accion=checkout.ACCION_AUTORIZADO_TRAS_CIERRE).count() == 1


@pytest.mark.parametrize(
    "cambio",
    [
        {"response_code": -1},
        {"status": "FAILED"},
        {"amount": 1},
    ],
)
def test_respuesta_no_autorizada_tras_cierre_no_marca_revision(
    settings, monkeypatch, variante, material, cambio
):
    encargo = _encargo_real(settings, variante)

    def consultar(ambiente, token, *, confirmar):
        with transaction.atomic():
            checkout._rechazar(checkout._bloquear_encargo(encargo.pk), "Cierre concurrente")
        return {**_respuesta(encargo), **cambio}

    monkeypatch.setattr("apps.tienda.webpay.consultar", consultar)
    checkout.resolver_pago(encargo.pk, confirmar=True)
    encargo.refresh_from_db()
    assert not encargo.requiere_revision
    assert not Bitacora.objects.filter(accion=checkout.ACCION_AUTORIZADO_TRAS_CIERRE).exists()


def test_autorizacion_repetida_de_un_pago_ya_autorizado_no_es_anomalia(
    settings, monkeypatch, variante, material
):
    encargo = _encargo_real(settings, variante)

    def consultar(ambiente, token, *, confirmar):
        # Otro retorno del mismo pago lo autorizó primero.
        with transaction.atomic():
            checkout._autorizar(checkout._bloquear_encargo(encargo.pk))
        return _respuesta(encargo)

    monkeypatch.setattr("apps.tienda.webpay.consultar", consultar)
    checkout.resolver_pago(encargo.pk, confirmar=True)
    encargo.refresh_from_db()
    assert not encargo.requiere_revision
    assert Pago.objects.get().estado == EstadoPago.AUTORIZADO
    assert not Bitacora.objects.filter(accion=checkout.ACCION_AUTORIZADO_TRAS_CIERRE).exists()


# ALTO (b): la conciliación espera un margen tras el vencimiento.


def test_conciliacion_respeta_margen_tras_vencimiento(settings, monkeypatch, variante, material):
    inicio = timezone.now()
    encargo = _encargo_real(settings, variante, vence_en=inicio)
    consultar = Mock(return_value=_respuesta(encargo, "INITIALIZED"))
    monkeypatch.setattr("apps.tienda.webpay.consultar", consultar)
    assert settings.TIENDA_MARGEN_CONCILIACION_SEGUNDOS == 120

    with time_machine.travel(inicio, tick=False) as viaje:
        # Recién vencido: un retorno puede estar todavía en su commit.
        viaje.move_to(inicio + timedelta(seconds=119))
        assert conciliar_pagos_vencidos() == 0
        consultar.assert_not_called()
        assert Pedido.objects.get().estado == EstadoPedido.PENDIENTE_PAGO
        viaje.move_to(inicio + timedelta(seconds=120))
        assert conciliar_pagos_vencidos() == 1
    consultar.assert_called_once_with("integracion", "token-prueba", confirmar=False)
    assert Pago.objects.get().estado == EstadoPago.RECHAZADO
    assert Pedido.objects.get().estado == EstadoPedido.CANCELADO


def test_margen_de_conciliacion_es_configurable(settings, monkeypatch, variante, material):
    settings.TIENDA_MARGEN_CONCILIACION_SEGUNDOS = 600
    encargo = _encargo_real(settings, variante, vence_en=timezone.now() - timedelta(minutes=5))
    consultar = Mock(return_value=_respuesta(encargo, "INITIALIZED"))
    monkeypatch.setattr("apps.tienda.webpay.consultar", consultar)
    assert conciliar_pagos_vencidos() == 0
    settings.TIENDA_MARGEN_CONCILIACION_SEGUNDOS = 60
    assert conciliar_pagos_vencidos() == 1


# BAJO 5: el token no se guarda si el encargo venció mientras se creaba.


def test_iniciar_pago_no_extiende_un_encargo_que_vencio_durante_crear(
    settings, monkeypatch, variante, material
):
    _encargo(variante)
    _webpay_real(settings)
    encargo = EncargoTienda.objects.get()
    encargo.ambiente = "integracion"
    encargo.save()
    Pago.objects.update(token=None)

    def crear(*_):
        EncargoTienda.objects.update(vence_en=timezone.now() - timedelta(seconds=1))
        return "token-tardio"

    monkeypatch.setattr("apps.tienda.webpay.crear", crear)
    resultado = checkout.iniciar_pago(encargo.pk, "https://testserver/retorno")
    assert resultado.pago.token is None
    encargo.refresh_from_db()
    assert encargo.vence_en < timezone.now()  # No recibió 20 minutos más.
    assert Pago.objects.get().estado == EstadoPago.RECHAZADO
    assert Pedido.objects.get().estado == EstadoPedido.CANCELADO
    assert not Reserva.objects.exists()


# BAJO 4: el límite por IP cuenta solo los encargos creados.


def _uso_ip(ip="127.0.0.1"):
    peticion = RequestFactory().post("/", REMOTE_ADDR=ip)
    uso = get_usage(
        peticion, group=GRUPO_LIMITE_CHECKOUT, key="ip", rate=_tasa_checkout, method="POST"
    )
    return uso["count"]


def test_doble_clic_descuenta_un_solo_encargo(settings, monkeypatch, variante, material):
    settings.RATELIMIT_ENABLE = True
    cache.clear()
    navegador = Client()
    url, datos = _datos_checkout(navegador, variante)
    assert navegador.post(url, datos).status_code == 200
    assert _uso_ip() == 1
    # Segundo clic secuencial: continúa el encargo existente.
    assert navegador.post(url, datos).status_code == 200
    # Segundo clic simultáneo: la vista aún no ve el encargo y llega a preparar_encargo,
    # que devuelve el existente.
    monkeypatch.setattr("apps.tienda.views_pago.encargo_por_clave", lambda clave: None)
    assert navegador.post(url, datos).status_code == 200
    assert EncargoTienda.objects.count() == 1
    assert _uso_ip() == 1


def test_envio_rechazado_por_validacion_no_descuenta(settings, variante, material):
    settings.RATELIMIT_ENABLE = True
    settings.TIENDA_CHECKOUT_TASA = "1/h"
    cache.clear()
    # Desde otras IP, la misma cuenta deja dos encargos pendientes.
    cuenta = nueva_cuenta()
    for ip in ("10.0.0.8", "10.0.0.9"):
        respuesta, _ = _encargo(variante, usuario=cuenta, ip=ip)
        assert respuesta.status_code == 200
    respuesta, _ = _encargo(variante, usuario=cuenta)
    assert "Ya tienes encargos esperando pago" in respuesta.content.decode()
    assert _uso_ip() == 0
    # Con otra cuenta, la misma IP todavía puede crear su único encargo de la hora.
    respuesta, _ = _encargo(variante, telefono="933333333")
    assert respuesta.status_code == 200 and _uso_ip() == 1
    respuesta, _ = _encargo(variante, telefono="944444444")
    assert respuesta.status_code == 429
    assert EncargoTienda.objects.count() == 3


def test_falta_de_https_no_descuenta(settings, variante, material):
    settings.RATELIMIT_ENABLE = True
    cache.clear()
    navegador = Client()
    url, datos = _datos_checkout(navegador, variante)
    _webpay_real(settings)
    respuesta = navegador.post(url, datos)
    assert "requiere una conexión HTTPS" in respuesta.content.decode()
    assert EncargoTienda.objects.count() == 0 and _uso_ip() == 0
