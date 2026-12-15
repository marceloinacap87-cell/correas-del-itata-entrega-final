import re
import time

import pytest
from allauth.account.models import EmailAddress
from django.core import mail
from django.urls import reverse

from apps.cuentas.models import Rol
from tests.conftest import CLAVE

pytestmark = pytest.mark.django_db


@pytest.fixture
def demo_correo(settings):
    settings.ES_DEMO_SERVIDOR = True
    settings.ES_DEMO_LOCAL = True
    settings.DEMO_SEGUNDO_FACTOR_CORREO = True
    settings.DEMO_DESTINATARIOS_ACCESO = ("uno@example.test", "dos@example.test")
    settings.ACCOUNT_LOGIN_BY_CODE_TIMEOUT = 300
    settings.ACCOUNT_LOGIN_BY_CODE_MAX_ATTEMPTS = 3
    settings.ACCOUNT_LOGIN_BY_CODE_FORMAT = {"length": 6, "numeric": True, "dashed": False}
    settings.EMAIL_BACKEND = "django.core.mail.backends.locmem.EmailBackend"


def ingresar(client, crear_usuario, rol=Rol.DUENO):
    usuario = crear_usuario(rol=rol)
    EmailAddress.objects.create(user=usuario, email=usuario.correo, verified=True, primary=True)
    respuesta = client.post(
        reverse("ingreso_trabajadores"), {"login": usuario.correo, "password": CLAVE}
    )
    return usuario, respuesta


def codigo_enviado():
    return re.search(r"Código de acceso: (\w+)", mail.outbox[-1].body).group(1)


@pytest.mark.parametrize("rol", [Rol.DUENO, Rol.ADMINISTRACION])
def test_exige_clave_y_codigo_a_ambos_destinatarios(
    client, crear_usuario, demo_correo, rol, con_totp
):
    usuario = crear_usuario(rol=rol)
    con_totp(usuario)
    EmailAddress.objects.create(user=usuario, email=usuario.correo, verified=True, primary=True)
    respuesta = client.post(
        reverse("ingreso_trabajadores"), {"login": usuario.correo, "password": CLAVE}
    )
    assert respuesta.url == reverse("account_confirm_login_code")
    assert "_auth_user_id" not in client.session
    assert len(mail.outbox) == 1
    assert mail.outbox[0].to == ["uno@example.test", "dos@example.test"]
    ruta = reverse("account_confirm_login_code")
    assert client.post(ruta, {"code": "incorrecto"}).status_code == 200
    assert "_auth_user_id" not in client.session
    assert client.post(ruta, {"code": codigo_enviado()}).status_code == 302
    assert client.session["_auth_user_id"] == str(usuario.pk)
    assert client.get(reverse("inicio")).status_code == 200
    assert client.get(reverse("mfa_activate_totp")).url == reverse("inicio")


def test_sesion_anterior_no_puede_omitir_codigo(client, crear_usuario, demo_correo):
    client.force_login(crear_usuario())
    assert client.get(reverse("inicio")).url == reverse("ingreso_trabajadores")
    assert "_auth_user_id" not in client.session


def test_codigo_caduca(client, crear_usuario, demo_correo, monkeypatch):
    ingresar(client, crear_usuario)
    codigo = codigo_enviado()
    ahora = time.time()
    monkeypatch.setattr(time, "time", lambda: ahora + 301)
    assert client.post(reverse("account_confirm_login_code"), {"code": codigo}).status_code == 302
    assert "_auth_user_id" not in client.session


def test_tres_fallos_cancelan_ingreso(client, crear_usuario, demo_correo):
    ingresar(client, crear_usuario)
    codigo = codigo_enviado()
    for _ in range(3):
        client.post(reverse("account_confirm_login_code"), {"code": "incorrecto"})
    client.post(reverse("account_confirm_login_code"), {"code": codigo})
    assert "_auth_user_id" not in client.session


def test_clave_erronea_no_envia_correo(client, crear_usuario, demo_correo):
    usuario = crear_usuario()
    client.post(
        reverse("ingreso_trabajadores"), {"login": usuario.correo, "password": "incorrecta"}
    )
    assert not mail.outbox


def test_configuracion_no_afecta_produccion(settings, demo_correo):
    from apps.cuentas.segundo_factor_correo import habilitado

    settings.ES_DEMO_SERVIDOR = False
    settings.ES_DEMO_LOCAL = False
    settings.ES_DESARROLLO_LOCAL = False
    assert not habilitado()


@pytest.mark.parametrize("marca", ["ES_DEMO_LOCAL", "ES_DESARROLLO_LOCAL"])
def test_local_exige_codigo(client, crear_usuario, demo_correo, settings, marca):
    settings.ES_DEMO_SERVIDOR = False
    settings.ES_DEMO_LOCAL = False
    settings.ES_DESARROLLO_LOCAL = False
    setattr(settings, marca, True)
    _, respuesta = ingresar(client, crear_usuario)
    assert respuesta.url == reverse("account_confirm_login_code")
    assert "_auth_user_id" not in client.session
    assert mail.outbox[-1].to == ["uno@example.test", "dos@example.test"]
