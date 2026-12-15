"""HU-73 (compra con sesión y carro conservado) y HU-74 (Mi cuenta)."""

import re
from unittest.mock import patch
from urllib.parse import parse_qs, urlencode, urlparse

import pytest
from allauth.account.models import EmailAddress
from django.core import mail
from django.test import Client
from django.urls import reverse

from apps.cuentas.models import Bitacora, Rol
from apps.tienda import checkout
from apps.tienda.models import EncargoTienda
from apps.tienda.views import CLAVE_SESION
from apps.ventas.models import Canal, Cliente, EstadoPedido, Pedido, TipoCliente
from tests.conftest import CLAVE

from .conftest import nueva_cuenta

pytestmark = pytest.mark.django_db

URL_CHECKOUT = "/tienda/checkout/"
ENTREGA = {
    "nombre": "Ana Compradora",
    "telefono": "912345678",
    "direccion": "Calle Uno 123",
    "ciudad": "Chillán",
    "opcion_pago": "abono",
}


def _carro(navegador, variante, cantidad=2):
    navegador.post(
        reverse("tienda:inicio"),
        {"accion": "agregar", "variante": variante.pk, "cantidad": cantidad},
    )
    return navegador.session[CLAVE_SESION]


def _pagar(navegador, **datos):
    respuesta = navegador.get(reverse("tienda:checkout"))
    clave = respuesta.context["formulario"]["clave"].value()
    return navegador.post(reverse("tienda:checkout"), {**ENTREGA, **datos, "clave": clave})


def _verificada(usuario):
    EmailAddress.objects.create(user=usuario, email=usuario.correo, verified=True, primary=True)
    return usuario


def test_sin_sesion_el_carro_es_publico_pero_pagar_pide_ingresar(client, variante, material):
    carro = _carro(client, variante)
    assert carro == {str(variante.pk): 2}
    respuesta = client.get(reverse("tienda:checkout"))
    assert respuesta.status_code == 302
    assert (
        respuesta["Location"]
        == f"{reverse('ingreso_clientes')}?{urlencode({'next': URL_CHECKOUT})}"
    )
    # Un POST directo tampoco crea nada.
    respuesta = client.post(reverse("tienda:checkout"), {**ENTREGA, "clave": "x"})
    assert respuesta.status_code == 302 and not Pedido.objects.exists()


def test_el_carro_se_conserva_al_ingresar(client, variante, material):
    usuario = _verificada(nueva_cuenta())
    carro = _carro(client, variante)
    destino = client.get(reverse("tienda:checkout"))["Location"]
    respuesta = client.post(destino, {"login": usuario.correo, "password": CLAVE})
    assert respuesta["Location"] == URL_CHECKOUT
    assert client.session[CLAVE_SESION] == carro
    assert client.get(URL_CHECKOUT).status_code == 200


def test_el_carro_se_conserva_al_crear_la_cuenta_con_codigo(client, variante, material):
    carro = _carro(client, variante)
    client.get(reverse("tienda:checkout"))
    registro = reverse("crear_cuenta_por_menor") + "?" + urlencode({"next": URL_CHECKOUT})
    clave = "una-clave-larga-y-segura-7"
    client.post(
        registro,
        {
            "nombre": "Ana",
            "email": "ana.nueva@example.test",
            "password1": clave,
            "password2": clave,
            "acepta_privacidad": "on",
            "declara_mayoria_edad": "on",
            "next": URL_CHECKOUT,
        },
    )
    codigo = re.search(r"\n\n([A-Z0-9-]{4,12})\s*(?:\n|$)", mail.outbox[-1].body).group(1)
    respuesta = client.post(reverse("account_email_verification_sent"), {"code": codigo})
    assert respuesta["Location"] == URL_CHECKOUT
    assert client.session[CLAVE_SESION] == carro
    assert _pagar(client).status_code == 200
    assert Pedido.objects.get().cliente.tipo == TipoCliente.CONSUMIDOR


def test_el_carro_se_conserva_con_google(client, variante, material, settings):
    settings.GOOGLE_CLIENT_ID, settings.GOOGLE_CLIENT_SECRET = "id", "secreto"
    settings.SOCIALACCOUNT_PROVIDERS = {
        "google": {
            **settings.SOCIALACCOUNT_PROVIDERS["google"],
            "APPS": [{"client_id": "id", "secret": "secreto", "key": ""}],
        }
    }
    carro = _carro(client, variante)
    respuesta = client.post(reverse("google_login") + "?" + urlencode({"next": URL_CHECKOUT}))
    estado = parse_qs(urlparse(respuesta["Location"]).query)["state"][0]
    with (
        patch(
            "allauth.socialaccount.providers.oauth2.client.OAuth2Client.get_access_token",
            return_value={"access_token": "t", "expires_in": 3600},
        ),
        patch(
            "allauth.socialaccount.providers.google.views.GoogleOAuth2Adapter._fetch_user_info",
            return_value={"id": "g-5", "email": "g@gmail.test", "verified_email": True},
        ),
    ):
        respuesta = client.get(reverse("google_callback"), {"code": "c", "state": estado})
    respuesta = client.post(
        respuesta["Location"],
        {"nombre": "G", "acepta_privacidad": "on", "declara_mayoria_edad": "on"},
    )
    assert respuesta["Location"] == URL_CHECKOUT
    assert client.session[CLAVE_SESION] == carro


@pytest.mark.parametrize("rol", [Rol.OPERARIO, Rol.ADMINISTRACION, Rol.DUENO])
def test_trabajador_no_compra_en_la_tienda(client, crear_usuario, con_totp, variante, rol):
    client.force_login(con_totp(crear_usuario(rol=rol)))
    _carro(client, variante)
    assert client.get(reverse("tienda:checkout")).status_code == 403


def test_encargo_queda_en_el_cliente_de_la_cuenta_y_guarda_la_entrega(client, variante, material):
    usuario = nueva_cuenta()
    client.force_login(usuario)
    _carro(client, variante)
    _pagar(client)
    usuario.refresh_from_db()
    cliente = usuario.cliente_tienda
    assert cliente is not None and usuario.cliente == cliente
    assert (cliente.razon_social, cliente.telefono, cliente.direccion, cliente.ciudad) == (
        "Ana Compradora",
        "912345678",
        "Calle Uno 123",
        "Chillán",
    )
    encargo = EncargoTienda.objects.get()
    assert encargo.usuario == usuario and encargo.correo == usuario.correo
    assert encargo.pago.pedido.cliente == cliente
    assert Bitacora.objects.filter(accion="crear_cliente_tienda").count() == 1
    # El segundo encargo reutiliza el cliente y precarga los datos guardados.
    client.post(reverse("tienda:simular"), {"resultado": "rechazar"})
    _carro(client, variante, 1)
    inicial = client.get(reverse("tienda:checkout")).context["formulario"].initial
    assert inicial["direccion"] == "Calle Uno 123" and inicial["telefono"] == "912345678"
    _pagar(client, direccion="Calle Dos 456")
    assert Cliente.objects.filter(tipo=TipoCliente.CONSUMIDOR).count() == 1
    cliente.refresh_from_db()
    assert cliente.direccion == "Calle Dos 456"
    assert Pedido.objects.filter(cliente=cliente).count() == 2


def test_cliente_empresa_aprobado_compra_al_por_menor_con_otro_cliente(
    client, crear_usuario, variante, material
):
    usuario = crear_usuario(rol=Rol.CLIENTE_EMPRESA)
    empresa = usuario.cliente
    client.force_login(usuario)
    _carro(client, variante)
    assert _pagar(client).status_code == 200
    usuario.refresh_from_db()
    assert usuario.cliente == empresa and usuario.cliente_tienda.tipo == TipoCliente.CONSUMIDOR
    assert Pedido.objects.get().cliente == usuario.cliente_tienda


def test_tope_por_ip_se_mantiene_con_cuentas(settings, variante, material):
    from django.core.cache import cache

    settings.RATELIMIT_ENABLE = True
    settings.TIENDA_CHECKOUT_TASA = "1/h"
    cache.clear()
    estados = []
    for _ in range(2):
        navegador = Client()
        navegador.force_login(nueva_cuenta())
        _carro(navegador, variante, 1)
        estados.append(_pagar(navegador).status_code)
    assert estados == [200, 429]
    cache.clear()


def test_servicio_rechaza_una_cuenta_sin_permiso_de_compra(crear_usuario, variante, material):
    from uuid import uuid4

    from django.core.exceptions import ValidationError
    from django.utils import timezone

    cantidades = {str(variante.pk): 1}
    resumen = checkout.cotizar(cantidades, timezone.localdate()).resumen()
    with pytest.raises(ValidationError, match="cuenta de cliente"):
        checkout.preparar_encargo(
            uuid4(), cantidades, resumen, ENTREGA, crear_usuario(rol=Rol.OPERARIO)
        )
    assert not Pedido.objects.exists()


# --- HU-74: Mi cuenta


def test_mi_cuenta_muestra_los_encargos_con_el_estado_del_portal(client, variante, material):
    usuario = nueva_cuenta()
    client.force_login(usuario)
    _carro(client, variante)
    _pagar(client)
    client.post(reverse("tienda:simular"), {"resultado": "autorizar"})
    pedido = Pedido.objects.get()
    texto = client.get(reverse("mi_cuenta")).content.decode()
    assert f"Encargo N° {pedido.numero}" in texto and "Confirmado" in texto
    detalle = client.get(reverse("mi_encargo", args=[pedido.numero]))
    assert detalle.status_code == 200 and "espera su turno en el taller" in detalle.content.decode()
    assert reverse("tienda:inicio") in texto


def test_mi_cuenta_edita_los_datos_de_entrega(client):
    usuario = nueva_cuenta()
    client.force_login(usuario)
    respuesta = client.post(
        reverse("mi_cuenta"),
        {"nombre": "Ana P.", "telefono": "999", "direccion": "Nueva 1", "ciudad": "Chillán Viejo"},
    )
    assert respuesta["Location"] == reverse("mi_cuenta")
    usuario.refresh_from_db()
    assert usuario.cliente_tienda.direccion == "Nueva 1"
    client.post(
        reverse("mi_cuenta"),
        {"nombre": "Ana P.", "telefono": "999", "direccion": "Otra 2", "ciudad": "Chillán Viejo"},
    )
    usuario.cliente_tienda.refresh_from_db()
    assert usuario.cliente_tienda.direccion == "Otra 2"
    assert Bitacora.objects.filter(accion="modificar_datos_entrega").count() == 1


def test_encargo_ajeno_responde_404_y_queda_en_la_bitacora(client, variante, material):
    duena = nueva_cuenta()
    navegador = Client()
    navegador.force_login(duena)
    _carro(navegador, variante)
    _pagar(navegador)
    ajeno = Pedido.objects.get()
    intrusa = nueva_cuenta()
    client.force_login(intrusa)
    assert client.get(reverse("mi_encargo", args=[ajeno.numero])).status_code == 404
    assert client.get(reverse("mi_encargo", args=[999999])).status_code == 404
    assert f"N° {ajeno.numero}" not in client.get(reverse("mi_cuenta")).content.decode()
    assert Bitacora.objects.filter(
        usuario=intrusa, accion="acceso_denegado", entidad_id=ajeno.pk
    ).exists()


def test_mi_cuenta_no_muestra_pedidos_de_otros_canales(client, crear_usuario):
    usuario = nueva_cuenta()
    cliente = Cliente.objects.create(razon_social="Ana", tipo=TipoCliente.CONSUMIDOR)
    usuario.cliente_tienda = usuario.cliente = cliente
    usuario.save()
    Pedido.objects.create(
        numero=4242, cliente=cliente, canal=Canal.TELEFONO, estado=EstadoPedido.CONFIRMADO
    )
    client.force_login(usuario)
    assert "4242" not in client.get(reverse("mi_cuenta")).content.decode()


@pytest.mark.parametrize("rol", [Rol.OPERARIO, Rol.ADMINISTRACION, Rol.DUENO])
def test_mi_cuenta_es_solo_de_clientes(client, crear_usuario, con_totp, rol):
    client.force_login(con_totp(crear_usuario(rol=rol)))
    assert client.get(reverse("mi_cuenta")).status_code == 403


def test_mi_cuenta_exige_sesion(client):
    respuesta = client.get(reverse("mi_cuenta"))
    assert respuesta.status_code == 302
    seguir = client.get(respuesta["Location"])
    assert seguir["Location"].startswith(reverse("ingreso_clientes"))
