"""Conciliación con espera y revisión (A1), Webpay fuera de transacción (M1) y límites (A3)."""

from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from threading import Barrier
from unittest.mock import Mock
from uuid import uuid4

import pytest
import time_machine
from django.core.cache import cache
from django.core.exceptions import ValidationError
from django.db import connection, connections, transaction
from django.test import Client
from django.urls import reverse
from django.utils import timezone

from apps.cuentas.models import Bitacora, Rol
from apps.facturacion.models import EstadoPago, Pago
from apps.inventario.models import Reserva
from apps.tienda import checkout
from apps.tienda.models import EncargoTienda
from apps.tienda.tasks import conciliar_pagos_vencidos
from apps.tienda.webpay import DESTINOS, WebpayError
from apps.ventas.models import EstadoPedido, Pedido
from apps.ventas.services import ocupacion_consumidores

from .conftest import nueva_cuenta
from .test_checkout import _datos_checkout

pytestmark = pytest.mark.django_db


def _webpay_real(settings):
    settings.WEBPAY_MODO = "real"
    settings.WEBPAY_CODIGO_COMERCIO = "comercio-de-prueba"
    settings.WEBPAY_API_KEY = "solo-mock"


def _encargo(variante, usuario=None, telefono="912345678", ip="127.0.0.1"):
    """Crea un encargo por el checkout simulado, con un navegador nuevo.

    Sin `usuario`, cada encargo es de una cuenta de cliente nueva.
    """
    navegador = Client(REMOTE_ADDR=ip)
    url, datos = _datos_checkout(navegador, variante, usuario=usuario)
    datos.update(telefono=telefono)
    return navegador.post(url, datos), navegador


def _encargo_real_vencido(settings, variante):
    """Encargo con token de Webpay (integración) vencido hace más que el margen de conciliación."""
    _encargo(variante)
    _webpay_real(settings)
    encargo = EncargoTienda.objects.get()
    encargo.ambiente = "integracion"
    encargo.vence_en = timezone.now() - timedelta(minutes=3)
    encargo.save()
    Pago.objects.update(token="token-prueba")
    return encargo


# A1: conciliación que no se traba.


def test_conciliacion_posterga_con_espera_creciente_y_al_sexto_fallo_libera(
    settings, monkeypatch, variante, material, crear_usuario, con_totp
):
    encargo = _encargo_real_vencido(settings, variante)
    consultar = Mock(side_effect=WebpayError("No pudimos obtener respuesta de Webpay."))
    monkeypatch.setattr("apps.tienda.webpay.consultar", consultar)
    material.refresh_from_db()
    assert material.stock_reservado == 0  # Pendiente de pago: ocupa cupo, no reserva.
    semana = Pedido.objects.get().semana_consumidor
    assert ocupacion_consumidores(semana, semana)[semana] == 1

    inicio = timezone.now()
    with time_machine.travel(inicio, tick=False) as viaje:
        for intento, espera in enumerate((5, 10, 20, 40, 80), start=1):
            assert conciliar_pagos_vencidos() == 0
            encargo.refresh_from_db()
            assert encargo.intentos_conciliacion == intento
            assert encargo.proximo_intento == timezone.now() + timedelta(minutes=espera)
            # Antes del próximo intento el encargo no vuelve a la cola.
            conciliar_pagos_vencidos()
            assert consultar.call_count == intento
            viaje.move_to(encargo.proximo_intento)
        assert conciliar_pagos_vencidos() == 0
        assert timezone.now() - inicio == timedelta(minutes=155)

    encargo.refresh_from_db()
    pedido = Pedido.objects.get()
    assert encargo.requiere_revision and encargo.intentos_conciliacion == 6
    assert encargo.proximo_intento is None
    assert encargo.pago.estado == EstadoPago.PENDIENTE  # Webpay no confirmó nada.
    assert pedido.estado == EstadoPedido.CANCELADO
    assert not Reserva.objects.exists()
    material.refresh_from_db()
    assert material.stock_reservado == 0
    assert ocupacion_consumidores(semana, semana).get(semana, 0) == 0
    registro = Bitacora.objects.get(accion="revisar_conciliacion_webpay")
    assert "6 intentos" in registro.motivo and "No pudimos obtener respuesta" in registro.motivo
    # Sale de la cola: no se vuelve a consultar.
    conciliar_pagos_vencidos()
    assert consultar.call_count == 6
    # El detalle interno lo marca para conciliar a mano.
    navegador = Client()
    navegador.force_login(con_totp(crear_usuario(rol=Rol.JEFE_COMERCIAL)))
    respuesta = navegador.get(reverse("ventas:detalle", args=[pedido.numero]))
    assert "Requiere conciliación con Webpay" in respuesta.content.decode()


def test_error_de_dominio_en_un_encargo_no_tumba_la_tarea(monkeypatch, variante, material):
    _encargo(variante, telefono="911111111")
    _encargo(variante, telefono="922222222")
    EncargoTienda.objects.update(vence_en=timezone.now() - timedelta(minutes=3))
    primero, segundo = EncargoTienda.objects.order_by("pk")
    real = checkout.resolver_pago

    def resolver(encargo_id, **opciones):
        if encargo_id == primero.pk:
            raise ValidationError("Dato inconsistente")
        return real(encargo_id, **opciones)

    monkeypatch.setattr("apps.tienda.tasks.resolver_pago", resolver)
    assert conciliar_pagos_vencidos() == 1
    primero.refresh_from_db()
    segundo.refresh_from_db()
    assert primero.intentos_conciliacion == 1 and primero.proximo_intento
    assert primero.pago.estado == EstadoPago.PENDIENTE
    assert segundo.pago.estado == EstadoPago.RECHAZADO


def test_respuesta_incompatible_pasa_a_revision_y_libera(settings, monkeypatch, variante, material):
    encargo = _encargo_real_vencido(settings, variante)
    semana = Pedido.objects.get().semana_consumidor
    monkeypatch.setattr(
        "apps.tienda.webpay.consultar", Mock(return_value={"status": "AUTHORIZED", "amount": 1})
    )
    conciliar_pagos_vencidos()
    encargo.refresh_from_db()
    assert encargo.requiere_revision and encargo.intentos_conciliacion == 0
    assert encargo.proximo_intento is None
    # Igual que tras agotar los intentos: no retiene materiales ni cupo para siempre.
    assert encargo.pago.estado == EstadoPago.PENDIENTE
    assert Pedido.objects.get().estado == EstadoPedido.CANCELADO
    assert not Reserva.objects.exists()
    material.refresh_from_db()
    assert material.stock_reservado == 0
    assert ocupacion_consumidores(semana, semana).get(semana, 0) == 0
    registro = Bitacora.objects.get(accion="revisar_pago_webpay")
    assert "Respuesta incompatible" in registro.motivo and "monto 1" in registro.motivo
    assert registro.entidad_id == encargo.pago_id


# M1: Transbank nunca se llama con filas bloqueadas.


def _respuesta(encargo, estado="AUTHORIZED"):
    return {
        "status": estado,
        "buy_order": encargo.orden_webpay,
        "session_id": encargo.sesion_webpay,
        "response_code": 0,
        "amount": int(encargo.pago.monto),
    }


@pytest.mark.django_db(transaction=True)
def test_webpay_se_llama_fuera_de_transaccion(settings, monkeypatch, variante, material):
    _webpay_real(settings)
    llamadas = []

    def crear(ambiente, orden, sesion, monto, retorno):
        llamadas.append(("crear", connection.in_atomic_block))
        return "token-prueba"

    def consultar(ambiente, token, *, confirmar):
        llamadas.append(("consultar", connection.in_atomic_block))
        return _respuesta(EncargoTienda.objects.select_related("pago__pedido").get())

    monkeypatch.setattr("apps.tienda.webpay.crear", crear)
    monkeypatch.setattr("apps.tienda.webpay.consultar", consultar)
    navegador = Client()
    url, datos = _datos_checkout(navegador, variante, secure=True)
    respuesta = navegador.post(url, datos, secure=True)
    assert DESTINOS["integracion"] in respuesta.content.decode()
    encargo = EncargoTienda.objects.get()
    assert encargo.pago.token == "token-prueba"
    url_retorno = reverse("tienda:retorno") + f"?encargo={encargo.pago.pedido.clave_operacion}"
    Client().post(url_retorno, {"token_ws": "token-prueba"}, secure=True)
    assert llamadas == [("crear", False), ("consultar", False)]
    assert Pago.objects.get().estado == EstadoPago.AUTORIZADO


@pytest.mark.django_db(transaction=True)
def test_cambio_entre_fases_no_se_pisa(settings, monkeypatch, variante, material):
    _webpay_real(settings)

    def crear(*_):
        # Otra petición guardó su token mientras esta esperaba a Webpay.
        Pago.objects.update(token="token-ganador")
        return "token-perdedor"

    monkeypatch.setattr("apps.tienda.webpay.crear", crear)
    navegador = Client()
    url, datos = _datos_checkout(navegador, variante, secure=True)
    respuesta = navegador.post(url, datos, secure=True)
    assert respuesta.status_code == 200 and "token-ganador" in respuesta.content.decode()
    assert Pago.objects.get().token == "token-ganador"

    encargo = EncargoTienda.objects.select_related("pago__pedido").get()

    def consultar(ambiente, token, *, confirmar):
        # La conciliación rechazó el pago mientras esta petición esperaba a Webpay.
        with transaction.atomic():
            checkout._rechazar(checkout._bloquear_encargo(encargo.pk), "Rechazo concurrente")
        return _respuesta(encargo)

    monkeypatch.setattr("apps.tienda.webpay.consultar", consultar)
    resultado = checkout.resolver_pago(encargo.pk, confirmar=True)
    assert resultado.pago.estado == EstadoPago.RECHAZADO
    assert Pago.objects.get().estado == EstadoPago.RECHAZADO
    assert not Bitacora.objects.filter(accion="autorizar_pago_webpay").exists()


@pytest.mark.django_db(transaction=True)
@pytest.mark.skipif(connection.vendor != "postgresql", reason="Requiere bloqueo de filas real")
def test_dos_inicios_simultaneos_guardan_un_solo_token(settings, monkeypatch, variante, material):
    # Primero el encargo en modo simulado: en modo real el checkout exige HTTPS.
    _encargo(variante)
    _webpay_real(settings)
    encargo = EncargoTienda.objects.get()
    encargo.ambiente = "integracion"
    encargo.save()
    Pago.objects.update(token=None)
    barrera = Barrier(2, timeout=15)

    def crear(ambiente, orden, sesion, monto, retorno):
        barrera.wait()  # Ambas peticiones llegan a Webpay sin token guardado.
        return f"token-{uuid4().hex}"

    monkeypatch.setattr("apps.tienda.webpay.crear", crear)

    def iniciar(_):
        try:
            return checkout.iniciar_pago(encargo.pk, "https://testserver/retorno").pago.token
        finally:
            connections.close_all()

    with ThreadPoolExecutor(max_workers=2) as hilos:
        tokens = list(hilos.map(iniciar, range(2), timeout=30))
    guardado = Pago.objects.get().token
    assert tokens == [guardado, guardado]


# A3: límites del checkout público.


def test_sexto_encargo_por_ip_recibe_429_sin_crear_nada(settings, variante, material):
    settings.RATELIMIT_ENABLE = True
    cache.clear()
    for numero in range(5):
        respuesta, _ = _encargo(variante, telefono=f"90000000{numero}")
        assert respuesta.status_code == 200
    assert Pedido.objects.count() == 5
    respuesta, _ = _encargo(variante, telefono="900000006")
    assert respuesta.status_code == 429
    assert respuesta.templates[0].name == "tienda/checkout.html"
    assert "muchos encargos desde tu conexión" in respuesta.content.decode()
    assert Pedido.objects.count() == 5 and not Reserva.objects.exists()
    assert EncargoTienda.objects.count() == 5
    # Otra IP no comparte el límite.
    respuesta, _ = _encargo(variante, telefono="900000007", ip="10.0.0.2")
    assert respuesta.status_code == 200 and Pedido.objects.count() == 6


def test_tasa_e_ip_detras_de_nginx_son_configurables(settings, variante, material):
    settings.RATELIMIT_ENABLE = True
    settings.TIENDA_CHECKOUT_TASA = "1/h"
    settings.RATELIMIT_IP_META_KEY = "HTTP_X_REAL_IP"
    cache.clear()

    def enviar(ip_real, numero):
        navegador = Client(HTTP_X_REAL_IP=ip_real)
        url, datos = _datos_checkout(navegador, variante)
        datos.update(telefono=f"95555555{numero}")
        return navegador.post(url, datos).status_code

    assert enviar("200.1.1.1", 1) == 200
    assert enviar("200.1.1.1", 2) == 429
    assert enviar("200.1.1.2", 3) == 200


def test_tercer_encargo_pendiente_de_la_misma_cuenta_se_rechaza(variante, material):
    """D-44 contado por cuenta (D-47): dos encargos esperando pago por cuenta."""
    cuenta = nueva_cuenta()
    for numero in range(2):
        respuesta, _ = _encargo(variante, usuario=cuenta, telefono=f"91000000{numero}")
        assert respuesta.status_code == 200
    respuesta, _ = _encargo(variante, usuario=cuenta, telefono="919999999")
    assert checkout.MENSAJE_PENDIENTES_CUENTA in respuesta.content.decode()
    assert Pedido.objects.count() == 2 and not Reserva.objects.exists()
    # Otra cuenta con el mismo teléfono no comparte el límite.
    respuesta, _ = _encargo(variante, telefono="912345678")
    assert checkout.MENSAJE_PENDIENTES_CUENTA not in respuesta.content.decode()
    assert Pedido.objects.count() == 3


def test_encargo_vencido_no_cuenta_para_el_limite_de_la_cuenta(variante, material):
    cuenta = nueva_cuenta()
    for _ in range(2):
        _encargo(variante, usuario=cuenta)
    EncargoTienda.objects.filter(pk=EncargoTienda.objects.first().pk).update(
        vence_en=timezone.now() - timedelta(minutes=1)
    )
    respuesta, _ = _encargo(variante, usuario=cuenta)
    assert "Ya tienes encargos" not in respuesta.content.decode()
    assert Pedido.objects.count() == 3
