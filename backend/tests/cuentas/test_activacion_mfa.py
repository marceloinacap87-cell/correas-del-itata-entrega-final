import time
from urllib.parse import urlsplit

import pytest
from allauth.account.models import EmailAddress
from allauth.mfa.models import Authenticator
from allauth.mfa.totp.internal.auth import SECRET_SESSION_KEY, format_hotp_value, hotp_value
from django.urls import reverse

from apps.cuentas.models import Rol
from tests.conftest import CLAVE


@pytest.mark.django_db
def test_qr_persiste_al_recargar_y_admite_codigo_actual(client, crear_usuario, settings, caplog):
    settings.EMAIL_BACKEND = "django.core.mail.backends.locmem.EmailBackend"
    usuario = crear_usuario(rol=Rol.ADMINISTRACION)
    EmailAddress.objects.create(user=usuario, email=usuario.correo, verified=True, primary=True)
    client.force_login(usuario)
    ruta = reverse("mfa_activate_totp")
    assert urlsplit(client.get(ruta).url).path == reverse("account_reauthenticate")
    client.post(reverse("account_reauthenticate"), {"password": CLAVE})
    assert client.get(ruta).status_code == 200
    secreto = client.session[SECRET_SESSION_KEY]
    assert client.get(ruta).status_code == 200
    assert client.session[SECRET_SESSION_KEY] == secreto
    vencido = format_hotp_value(hotp_value(secreto, int(time.time()) // 30 - 3))
    with caplog.at_level("INFO", logger="correas.seguridad"):
        assert client.post(ruta, {"code": vencido}).status_code == 200
    assert "codigo_fuera_de_intervalo" in caplog.text
    assert secreto not in caplog.text and vencido not in caplog.text
    codigo = format_hotp_value(hotp_value(secreto, int(time.time()) // 30))
    assert client.post(ruta, {"code": codigo}).url == reverse("inicio")
    assert Authenticator.objects.filter(user=usuario, type=Authenticator.Type.TOTP).exists()
    assert SECRET_SESSION_KEY not in client.session


@pytest.mark.django_db
def test_ingreso_con_clave_reciente_abre_directamente_la_activacion_totp(client, crear_usuario):
    usuario = crear_usuario(rol=Rol.DUENO)
    respuesta = client.post(
        reverse("ingreso_trabajadores"),
        {"login": usuario.correo, "password": CLAVE},
        follow=True,
    )
    ruta = reverse("mfa_activate_totp")
    assert respuesta.request["PATH_INFO"] == ruta
    assert respuesta.status_code == 200
    assert not Authenticator.objects.filter(user=usuario, type=Authenticator.Type.TOTP).exists()
