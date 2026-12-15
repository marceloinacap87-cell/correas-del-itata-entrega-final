"""CSRF_FAILURE_VIEW: JSON con `detalle` en /api/ y la página 403 habitual en el resto."""

import pytest
from django.conf import settings
from django.test import Client
from django.urls import reverse

from apps.cuentas.csrf import MENSAJE_API, MENSAJE_HTML
from apps.cuentas.models import Rol

pytestmark = pytest.mark.django_db


@pytest.fixture
def navegador(crear_usuario, con_totp):
    cliente = Client(enforce_csrf_checks=True)
    cliente.force_login(con_totp(crear_usuario(rol=Rol.DUENO)))
    return cliente


def test_configurada_en_settings():
    assert settings.CSRF_FAILURE_VIEW == "apps.cuentas.csrf.rechazo_csrf"


def test_api_sin_token_responde_json(navegador):
    respuesta = navegador.post(
        reverse("taller_sincronizar_api"), data="{}", content_type="application/json"
    )
    assert respuesta.status_code == 403
    assert respuesta["Content-Type"] == "application/json"
    assert respuesta.json() == {"detalle": MENSAJE_API}
    assert MENSAJE_API == "La página quedó desactualizada. Recárgala para continuar."


def test_api_anonima_sin_token_tambien_responde_json():
    respuesta = Client(enforce_csrf_checks=True).post(
        reverse("taller_sincronizar_api"), data="{}", content_type="application/json"
    )
    assert respuesta.status_code == 403
    assert respuesta.json() == {"detalle": MENSAJE_API}


def test_api_con_token_incorrecto_responde_json(navegador):
    navegador.get(reverse("inicio"))
    respuesta = navegador.post(
        reverse("taller_sincronizar_api"),
        data="{}",
        content_type="application/json",
        headers={"X-CSRFToken": "x" * 32},
    )
    assert respuesta.status_code == 403
    assert respuesta.json() == {"detalle": MENSAJE_API}


def test_api_con_token_valido_no_se_rechaza_por_csrf(navegador):
    navegador.get(reverse("inicio"))
    token = navegador.cookies[settings.CSRF_COOKIE_NAME].value
    respuesta = navegador.post(
        reverse("taller_sincronizar_api"),
        data="{}",
        content_type="application/json",
        headers={"X-CSRFToken": token},
    )
    assert respuesta.get("Content-Type", "").startswith("application/json")
    assert respuesta.json() != {"detalle": MENSAJE_API}


def test_pagina_html_sin_token_usa_la_plantilla_403(navegador):
    respuesta = navegador.post(reverse("ventas:evaluar", args=[1]))
    assert respuesta.status_code == 403
    assert respuesta["Content-Type"].startswith("text/html")
    assert "403.html" in [plantilla.name for plantilla in respuesta.templates]
    contenido = respuesta.content.decode()
    assert MENSAJE_HTML == "La página quedó desactualizada. Recárgala e intenta de nuevo."
    assert MENSAJE_HTML in contenido
    assert "Tu cuenta no tiene acceso a esta página" not in contenido


def test_403_por_permisos_conserva_su_texto(client, crear_usuario):
    """Un 403 que no viene de CSRF sigue hablando de permisos."""
    client.force_login(crear_usuario(rol=Rol.CLIENTE_EMPRESA))
    respuesta = client.get("/cuentas/email/")
    assert respuesta.status_code == 403
    contenido = respuesta.content.decode()
    assert "Tu cuenta no tiene acceso a esta página" in contenido
    assert MENSAJE_HTML not in contenido
