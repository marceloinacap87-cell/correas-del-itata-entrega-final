"""Expiración de la sesión del personal por inactividad y por duración máxima (BAJO 10)."""

import logging

import pytest
import time_machine
from django.urls import reverse

from apps.cuentas.models import Rol
from tests.conftest import CLAVE

pytestmark = pytest.mark.django_db

INICIO = 1_800_000_000  # una hora fija cualquiera, en segundos desde la época
MINUTO = 60


@pytest.fixture
def log_seguridad(caplog, monkeypatch):
    monkeypatch.setattr(logging.getLogger("correas.seguridad"), "propagate", True)
    caplog.set_level(logging.INFO, logger="correas.seguridad")
    return caplog


@pytest.fixture
def ingresar(client, crear_usuario, con_totp):
    def _ingresar(rol):
        usuario = crear_usuario(rol=rol)
        if rol in (Rol.DUENO, Rol.ADMINISTRACION):
            con_totp(usuario)
        client.force_login(usuario)
        return usuario

    return _ingresar


def _sigue_dentro(client):
    respuesta = client.get(reverse("inicio"), follow=True)
    return respuesta.wsgi_request.user.is_authenticated


def test_valores_por_defecto(settings):
    assert settings.SESION_INACTIVIDAD_MINUTOS == 30
    assert settings.SESION_INACTIVIDAD_MINUTOS_OPERARIO == 120
    assert settings.SESION_HORAS_OPERARIO == 12
    assert "apps.cuentas.middleware.ExpirarSesionInactivaMiddleware" in settings.MIDDLEWARE


@pytest.mark.parametrize("rol", [Rol.DUENO, Rol.ADMINISTRACION])
def test_interno_expira_tras_30_minutos_sin_actividad(client, ingresar, rol, log_seguridad):
    with time_machine.travel(INICIO, tick=False) as reloj:
        usuario = ingresar(rol)
        reloj.shift(29 * MINUTO)
        assert _sigue_dentro(client)
        # La actividad renueva el plazo: 29 minutos más siguen dentro.
        reloj.shift(29 * MINUTO)
        assert _sigue_dentro(client)
        reloj.shift(30 * MINUTO + 1)
        respuesta = client.get(reverse("produccion:escanear"))
    assert respuesta.status_code == 302
    assert reverse("account_login") in respuesta["Location"]
    assert "_auth_user_id" not in client.session
    (evento,) = [
        r.getMessage() for r in log_seguridad.records if "sesion_expirada" in r.getMessage()
    ]
    assert f"usuario={usuario.pk} " in evento and "motivo=inactividad" in evento


def test_interno_expira_al_superar_8_horas_aunque_este_activo(client, ingresar, log_seguridad):
    with time_machine.travel(INICIO, tick=False) as reloj:
        ingresar(Rol.DUENO)
        for _ in range(16):  # actividad cada 29 minutos durante 7 h 44 min
            reloj.shift(29 * MINUTO)
            assert _sigue_dentro(client)
        reloj.shift(17 * MINUTO)  # 8 h 1 min desde el ingreso
        assert not _sigue_dentro(client)
    assert any("motivo=maximo" in r.getMessage() for r in log_seguridad.records)


def test_operario_tolera_dos_horas_sin_actividad(client, ingresar):
    with time_machine.travel(INICIO, tick=False) as reloj:
        ingresar(Rol.OPERARIO)
        reloj.shift(119 * MINUTO)
        assert _sigue_dentro(client)
        reloj.shift(120 * MINUTO + 1)
        assert not _sigue_dentro(client)


def test_operario_conserva_12_horas_como_maximo(client, ingresar):
    with time_machine.travel(INICIO, tick=False) as reloj:
        ingresar(Rol.OPERARIO)
        for _ in range(11):
            reloj.shift(60 * MINUTO)
            assert _sigue_dentro(client)
        reloj.shift(61 * MINUTO)
        assert not _sigue_dentro(client)


def test_la_inactividad_se_configura(client, ingresar, settings):
    settings.SESION_INACTIVIDAD_MINUTOS = 5
    with time_machine.travel(INICIO, tick=False) as reloj:
        ingresar(Rol.ADMINISTRACION)
        reloj.shift(5 * MINUTO + 1)
        assert not _sigue_dentro(client)


def test_la_api_responde_403_al_expirar(client, ingresar):
    with time_machine.travel(INICIO, tick=False) as reloj:
        ingresar(Rol.OPERARIO)
        reloj.shift(121 * MINUTO)
        respuesta = client.post(
            reverse("taller_sincronizar_api"), data="{}", content_type="application/json"
        )
    assert respuesta.status_code in (401, 403)
    assert "_auth_user_id" not in client.session


@pytest.mark.parametrize("rol", [Rol.CLIENTE_EMPRESA, Rol.CONSUMIDOR])
def test_clientes_no_tienen_limite_de_inactividad(client, ingresar, rol):
    with time_machine.travel(INICIO, tick=False) as reloj:
        usuario = ingresar(rol)
        reloj.shift(3 * 60 * MINUTO)
        client.get(reverse("produccion:escanear"))
    assert client.session["_auth_user_id"] == str(usuario.pk)


def test_ingreso_por_formulario_marca_el_inicio(client, crear_usuario):
    operario = crear_usuario(rol=Rol.OPERARIO)
    with time_machine.travel(INICIO, tick=False) as reloj:
        client.post(reverse("account_login"), {"login": operario.correo, "password": CLAVE})
        assert client.session.get_expiry_age() == 12 * 3600
        reloj.shift(121 * MINUTO)
        assert not _sigue_dentro(client)


def test_sesion_anterior_al_control_empieza_a_contar_desde_ahora(client, ingresar):
    """Una sesión abierta antes de desplegar el control no cae de inmediato."""
    with time_machine.travel(INICIO, tick=False) as reloj:
        ingresar(Rol.DUENO)
        sesion = client.session
        sesion.pop("_correas_inicio")
        sesion.pop("_correas_actividad")
        sesion.save()
        reloj.shift(5 * 60 * MINUTO)
        assert _sigue_dentro(client)
        reloj.shift(31 * MINUTO)
        assert not _sigue_dentro(client)


def test_cookies_host_solo_en_produccion(settings, monkeypatch):
    from config.settings import base

    monkeypatch.setattr(base, "EMAIL_BACKEND", "django.core.mail.backends.smtp.EmailBackend")
    from config.settings import prod

    assert prod.SESSION_COOKIE_NAME == "__Host-sessionid"
    assert prod.CSRF_COOKIE_NAME == "__Host-csrftoken"
    assert prod.SESSION_COOKIE_SECURE and prod.CSRF_COOKIE_SECURE
    assert settings.SESSION_COOKIE_NAME == "sessionid"
    assert settings.CSRF_COOKIE_NAME == "csrftoken"
