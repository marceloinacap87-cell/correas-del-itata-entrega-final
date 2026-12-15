"""Ingreso, segundo factor, permisos por rol y usuario desactivado (CA-22)."""

import pytest
from django.urls import reverse

from apps.cuentas.models import Rol

pytestmark = pytest.mark.django_db


def test_inicio_publico_no_exige_ingreso(client):
    respuesta = client.get(reverse("inicio"))
    assert respuesta.status_code == 200
    assert not respuesta.wsgi_request.user.is_authenticated


def test_pagina_de_ingreso_responde_en_espanol(client):
    respuesta = client.get(reverse("account_login"), follow=True)
    assert respuesta.status_code == 200
    assert 'lang="es' in respuesta.content.decode()


def test_registro_de_allauth_lleva_al_registro_de_clientes(client):
    """D-47: el registro abierto es solo de clientes y vive en /crear-cuenta/."""
    respuesta = client.get(reverse("account_signup"))
    assert respuesta.status_code == 302
    assert respuesta["Location"] == reverse("crear_cuenta")


@pytest.mark.parametrize("rol", [Rol.DUENO, Rol.ADMINISTRACION])
def test_roles_internos_sin_totp_van_a_activarlo(client, crear_usuario, rol):
    client.force_login(crear_usuario(rol=rol))
    respuesta = client.get(reverse("inicio"))
    assert respuesta.status_code == 302
    assert respuesta["Location"] == reverse("mfa_activate_totp")


def test_dueno_con_totp_entra_al_inicio(client, crear_usuario, con_totp):
    client.force_login(con_totp(crear_usuario(rol=Rol.DUENO)))
    respuesta = client.get(reverse("inicio"))
    assert respuesta.status_code == 200
    assert "Content-Security-Policy" in respuesta.headers
    assert "unsafe-inline" not in respuesta.headers["Content-Security-Policy"]
    assert respuesta.headers["X-Frame-Options"] == "DENY"


@pytest.mark.parametrize("rol", [Rol.OPERARIO, Rol.CLIENTE_EMPRESA, Rol.CONSUMIDOR])
def test_roles_externos_no_exigen_totp(client, crear_usuario, rol):
    """Sin TOTP llegan al taller o a la portada pública de clientes."""
    client.force_login(crear_usuario(rol=rol))
    respuesta = client.get(reverse("inicio"))
    if rol == Rol.OPERARIO:
        assert respuesta.status_code == 302
        assert respuesta["Location"] == reverse("produccion:escanear")
        assert client.get(respuesta["Location"]).status_code == 200
    else:
        assert respuesta.status_code == 200


def test_usuario_desactivado_pierde_la_sesion(client, crear_usuario):
    """CA-22: al desactivar un usuario, su sesión deja de ser válida."""
    usuario = crear_usuario(rol=Rol.OPERARIO)
    client.force_login(usuario)
    assert client.get(reverse("produccion:escanear")).status_code == 200
    usuario.is_active = False
    usuario.save()
    respuesta = client.get(reverse("inicio"))
    assert respuesta.status_code == 200
    assert not respuesta.wsgi_request.user.is_authenticated


def test_usuario_desactivado_no_puede_ingresar(client, crear_usuario):
    usuario = crear_usuario(rol=Rol.OPERARIO, is_active=False)
    client.post(
        reverse("account_login"),
        {"login": usuario.correo, "password": "clave-de-prueba-larga"},
    )
    assert "_auth_user_id" not in client.session


def test_sesion_de_operario_dura_12_horas(client, crear_usuario):
    usuario = crear_usuario(rol=Rol.OPERARIO)
    client.post(
        reverse("account_login"),
        {"login": usuario.correo, "password": "clave-de-prueba-larga"},
    )
    assert client.session.get_expiry_age() == 12 * 3600


def test_sesion_general_dura_8_horas(client, crear_usuario):
    usuario = crear_usuario(rol=Rol.CLIENTE_EMPRESA)
    client.post(
        reverse("account_login"),
        {"login": usuario.correo, "password": "clave-de-prueba-larga"},
    )
    assert client.session.get_expiry_age() == 8 * 3600


@pytest.mark.parametrize(
    ("rol", "puede_usuarios", "puede_costos"),
    [
        (Rol.DUENO, True, True),
        (Rol.ADMINISTRACION, True, False),
        (Rol.FINANZAS, False, True),
        (Rol.OPERARIO, False, False),
        (Rol.CLIENTE_EMPRESA, False, False),
        (Rol.CONSUMIDOR, False, False),
    ],
)
def test_matriz_de_permisos(crear_usuario, rol, puede_usuarios, puede_costos):
    """HU-54: operarios y clientes no ven costos ni márgenes."""
    usuario = crear_usuario(rol=rol)
    assert usuario.has_perm("cuentas.administrar_usuarios") is puede_usuarios
    assert usuario.has_perm("cuentas.ver_bitacora") is (rol == Rol.DUENO)
    assert usuario.has_perm("cuentas.ver_costos") is puede_costos


def test_usuario_desactivado_pierde_permisos(crear_usuario):
    dueno = crear_usuario(rol=Rol.DUENO, is_active=False)
    assert not dueno.has_perm("cuentas.ver_costos")


def test_bitacora_no_editable_en_admin(client, crear_usuario, con_totp):
    dueno = con_totp(crear_usuario(rol=Rol.DUENO, is_staff=True, is_superuser=True))
    client.force_login(dueno)
    assert client.get(reverse("admin:cuentas_bitacora_changelist")).status_code == 200
    assert client.get(reverse("admin:cuentas_bitacora_add")).status_code == 403


def test_admin_no_permite_saltar_el_segundo_factor(client, crear_usuario, con_totp):
    """El ingreso del admin redirige a allauth, que exige el código TOTP."""
    dueno = con_totp(crear_usuario(rol=Rol.DUENO, is_staff=True, is_superuser=True))
    respuesta = client.post(
        "/administracion-sitio/login/",
        {"username": dueno.correo, "password": "clave-de-prueba-larga"},
    )
    assert respuesta.status_code == 302
    assert reverse("account_login") in respuesta["Location"]
    assert "_auth_user_id" not in client.session
    # Con allauth, la clave sola no basta: queda pendiente el código TOTP.
    respuesta = client.post(
        reverse("account_login"),
        {"login": dueno.correo, "password": "clave-de-prueba-larga"},
    )
    assert respuesta.status_code == 302
    assert reverse("mfa_authenticate") in respuesta["Location"]
    assert "_auth_user_id" not in client.session
    assert client.get("/administracion-sitio/").status_code == 302


def test_api_sin_segundo_factor_responde_403_json(client, crear_usuario):
    client.force_login(crear_usuario(rol=Rol.ADMINISTRACION))
    respuesta = client.get("/api/v1/schema/")
    assert respuesta.status_code == 403
    assert "segundo factor" in respuesta.json()["detalle"]


def test_esquema_api_no_es_publico(client):
    assert client.get("/api/v1/schema/").status_code in (401, 403)


def test_navegacion_de_gestion_solo_para_internos(client, crear_usuario, con_totp):
    client.force_login(crear_usuario(rol=Rol.OPERARIO))
    assert "Inventario" not in client.get(reverse("inicio")).content.decode()
    client.force_login(con_totp(crear_usuario(rol=Rol.JEFE_BODEGA)))
    assert "Inventario" in client.get(reverse("inicio")).content.decode()
