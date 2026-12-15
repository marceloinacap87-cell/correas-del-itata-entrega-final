"""Seguridad del ingreso: límite por IP real tras Nginx, eventos en `correas.seguridad`,
correo de restablecimiento sin revelar cuentas y ajustes de producción."""

import logging
import re

import pytest
from allauth.mfa.totp.internal.auth import TOTP, generate_totp_secret
from django.core import mail
from django.core.cache import cache
from django.urls import reverse

from apps.cuentas.models import Rol
from tests.conftest import CLAVE

pytestmark = pytest.mark.django_db

IP_NGINX = "172.18.0.5"


@pytest.fixture
def limites_de_produccion(settings):
    """Los límites de base.py y la cabecera de IP de prod.py (las pruebas los apagan)."""
    settings.ACCOUNT_RATE_LIMITS = {"login_failed": "5/5m/ip,5/5m/key"}
    settings.ALLAUTH_TRUSTED_CLIENT_IP_HEADER = "X-Real-IP"
    settings.RATELIMIT_IP_META_KEY = "HTTP_X_REAL_IP"
    cache.clear()
    yield settings
    cache.clear()


@pytest.fixture
def log_seguridad(caplog, monkeypatch):
    """`correas.seguridad` no se propaga a la raíz (base.py); aquí sí, para que caplog lo vea."""
    monkeypatch.setattr(logging.getLogger("correas.seguridad"), "propagate", True)
    caplog.set_level(logging.INFO, logger="correas.seguridad")
    return caplog


def _eventos(caplog, evento):
    return [
        r.getMessage()
        for r in caplog.records
        if r.name == "correas.seguridad" and f"evento={evento} " in r.getMessage()
    ]


def _ingresar(client, correo, clave, ip):
    return client.post(
        reverse("account_login"),
        {"login": correo, "password": clave},
        REMOTE_ADDR=IP_NGINX,
        HTTP_X_REAL_IP=ip,
    )


# --- ALTO 1: el límite de ingresos fallidos se cuenta por la IP del cliente, no la de Nginx


def test_prod_toma_la_ip_de_x_real_ip_para_allauth(monkeypatch):
    from config.settings import base

    monkeypatch.setattr(base, "EMAIL_BACKEND", "django.core.mail.backends.smtp.EmailBackend")
    from config.settings import prod

    assert prod.ALLAUTH_TRUSTED_CLIENT_IP_HEADER == "X-Real-IP"
    assert prod.RATELIMIT_IP_META_KEY == "HTTP_X_REAL_IP"


def test_fallos_de_una_ip_no_bloquean_a_otra_tras_el_proxy(
    client, crear_usuario, limites_de_produccion
):
    operario = crear_usuario(rol=Rol.OPERARIO)
    for numero in range(5):
        _ingresar(client, f"atacante{numero}@ejemplo.test", "clave-mala-123", "203.0.113.7")

    # La IP que falló cinco veces queda bloqueada, incluso con la clave correcta.
    respuesta = _ingresar(client, operario.correo, CLAVE, "203.0.113.7")
    assert "_auth_user_id" not in client.session
    assert respuesta.status_code == 200

    # Otra persona detrás del mismo Nginx (misma REMOTE_ADDR) sigue pudiendo entrar.
    _ingresar(client, operario.correo, CLAVE, "198.51.100.20")
    assert client.session["_auth_user_id"] == str(operario.pk)


def test_sin_la_cabecera_confiable_todo_el_personal_compartiria_el_limite(
    client, crear_usuario, limites_de_produccion
):
    """Regresión del hallazgo: con REMOTE_ADDR (la de Nginx), la segunda IP también cae."""
    limites_de_produccion.ALLAUTH_TRUSTED_CLIENT_IP_HEADER = None
    operario = crear_usuario(rol=Rol.OPERARIO)
    for numero in range(5):
        _ingresar(client, f"atacante{numero}@ejemplo.test", "clave-mala-123", "203.0.113.7")
    _ingresar(client, operario.correo, CLAVE, "198.51.100.20")
    assert "_auth_user_id" not in client.session


# --- MEDIO 4: eventos de autenticación en `correas.seguridad`, sin correo, clave ni código


def _sin_secretos(mensajes, *secretos):
    for mensaje in mensajes:
        assert "\n" not in mensaje
        for secreto in secretos:
            assert secreto.lower() not in mensaje.lower()


def test_ingreso_correcto_y_fallido_se_registran(client, crear_usuario, log_seguridad, settings):
    settings.RATELIMIT_IP_META_KEY = "HTTP_X_REAL_IP"
    operario = crear_usuario(rol=Rol.OPERARIO)
    _ingresar(client, operario.correo, "clave-equivocada-1", "198.51.100.20")
    _ingresar(client, "nadie@ejemplo.test", "clave-equivocada-2", "198.51.100.21")
    _ingresar(client, operario.correo, CLAVE, "198.51.100.20")

    fallidos = _eventos(log_seguridad, "ingreso_fallido")
    assert len(fallidos) == 2
    assert f"usuario={operario.pk} " in fallidos[0] and "ip=198.51.100.20 " in fallidos[0]
    assert "usuario=- " in fallidos[1] and "ip=198.51.100.21 " in fallidos[1]
    (correcto,) = _eventos(log_seguridad, "ingreso_correcto")
    assert f"usuario={operario.pk} " in correcto
    assert re.search(r"hora=\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}", correcto)
    _sin_secretos(
        [*fallidos, correcto],
        operario.correo,
        "nadie@ejemplo.test",
        CLAVE,
        "clave-equivocada-1",
        "clave-equivocada-2",
    )


def test_en_desarrollo_la_ip_es_remote_addr_y_no_se_confia_en_la_cabecera(
    client, crear_usuario, log_seguridad, settings
):
    settings.RATELIMIT_IP_META_KEY = None
    operario = crear_usuario(rol=Rol.OPERARIO)
    _ingresar(client, operario.correo, "clave-equivocada-1", "198.51.100.20")
    (fallido,) = _eventos(log_seguridad, "ingreso_fallido")
    assert f"ip={IP_NGINX} " in fallido


def test_bloqueo_por_limite_se_registra(
    client, crear_usuario, log_seguridad, limites_de_produccion
):
    for numero in range(6):
        _ingresar(client, f"atacante{numero}@ejemplo.test", "clave-mala-123", "203.0.113.7")
    (bloqueo,) = _eventos(log_seguridad, "ingreso_bloqueado_por_limite")
    assert "ip=203.0.113.7 " in bloqueo
    _sin_secretos([bloqueo], "atacante5@ejemplo.test", "clave-mala-123")


def test_fallo_del_segundo_factor_se_registra_sin_el_codigo(client, crear_usuario, log_seguridad):
    dueno = crear_usuario(rol=Rol.DUENO)
    TOTP.activate(dueno, generate_totp_secret())
    _ingresar(client, dueno.correo, CLAVE, "198.51.100.20")
    respuesta = client.post(reverse("mfa_authenticate"), {"code": "123456"})
    assert respuesta.status_code == 200
    assert "_auth_user_id" not in client.session
    (fallo,) = _eventos(log_seguridad, "segundo_factor_fallido")
    assert f"usuario={dueno.pk} " in fallo
    _sin_secretos([fallo], "123456", dueno.correo)


def _pedir_restablecimiento(client, correo):
    return client.post(reverse("account_reset_password"), {"email": correo})


def test_restablecimiento_de_clave_se_registra(client, crear_usuario, log_seguridad):
    operario = crear_usuario(rol=Rol.OPERARIO)
    _pedir_restablecimiento(client, operario.correo)
    (correo,) = mail.outbox
    enlace = re.search(r"https?://[^/\s]+(/cuentas/password/reset/key/\S+)", correo.body)
    assert enlace
    respuesta = client.get(enlace.group(1))
    assert respuesta.status_code == 302
    nueva = "otra-clave-larga-segura-9"
    client.post(respuesta["Location"], {"password1": nueva, "password2": nueva})
    operario.refresh_from_db()
    assert operario.check_password(nueva)
    (evento,) = _eventos(log_seguridad, "clave_restablecida")
    assert f"usuario={operario.pk} " in evento
    _sin_secretos([evento], nueva, operario.correo)


# --- BAJO 12: el restablecimiento no revela qué correos tienen cuenta


def test_restablecer_correo_sin_cuenta_no_envia_correo_y_responde_igual(client, crear_usuario):
    operario = crear_usuario(rol=Rol.OPERARIO)
    con_cuenta = _pedir_restablecimiento(client, operario.correo)
    assert len(mail.outbox) == 1
    sin_cuenta = _pedir_restablecimiento(client, "nadie@ejemplo.test")
    assert len(mail.outbox) == 1
    assert mail.outbox[0].to == [operario.correo]
    assert (sin_cuenta.status_code, sin_cuenta.get("Location")) == (
        con_cuenta.status_code,
        con_cuenta.get("Location"),
    )
    assert _sin_aleatorios(client.get(sin_cuenta["Location"])) == _sin_aleatorios(
        client.get(con_cuenta["Location"])
    )


def _sin_aleatorios(respuesta):
    """La página sin los valores que cambian en cada respuesta (nonce de CSP y token CSRF)."""
    texto = respuesta.content.decode()
    texto = re.sub(r'nonce="[^"]*"', 'nonce=""', texto)
    return re.sub(r'name="csrfmiddlewaretoken" value="[^"]*"', "", texto)
