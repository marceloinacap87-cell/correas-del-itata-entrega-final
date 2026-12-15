"""En el sitio de evaluación el código de verificación de la cuenta sí debe salir."""

from smtplib import SMTPException
from unittest import mock

import pytest
from allauth.core import context as contexto_allauth
from django.contrib.messages.storage.fallback import FallbackStorage
from django.core import mail
from django.test import RequestFactory

from apps.cuentas.adapters import AdaptadorCuentas

LOCMEM = "django.core.mail.backends.locmem.EmailBackend"
PLANTILLA = "account/email/email_confirmation_signup"


@pytest.fixture
def defensa(settings):
    settings.EMAIL_BACKEND_PROPUESTAS = LOCMEM
    settings.DEFENSA_DESTINATARIOS_CORREO = ("equipo@ejemplo.cl", "socio@ejemplo.cl")
    return settings


@pytest.fixture(autouse=True)
def peticion():
    request = RequestFactory().get("/")
    from django.contrib.auth.models import AnonymousUser

    request.user = AnonymousUser()
    request.session = {}
    request._messages = FallbackStorage(request)
    with contexto_allauth.request_context(request):
        yield request


def _contexto():
    return {"code": "ABC123", "user": None}


@pytest.mark.django_db
def test_codigo_llega_al_correo_real(defensa):
    AdaptadorCuentas().send_mail(PLANTILLA, "cliente@gmail.com", _contexto())
    assert [m.to for m in mail.outbox] == [["cliente@gmail.com"]]
    assert "ABC123" in mail.outbox[0].body


@pytest.mark.django_db
def test_codigo_de_cuenta_test_va_al_equipo(defensa):
    AdaptadorCuentas().send_mail(PLANTILLA, "demo@defensa.correas-itata.test", _contexto())
    assert mail.outbox[0].to == ["equipo@ejemplo.cl", "socio@ejemplo.cl"]


@pytest.mark.django_db
def test_falla_smtp_avisa_sin_romper(defensa, peticion):
    with mock.patch("django.core.mail.EmailMessage.send", side_effect=SMTPException):
        AdaptadorCuentas().send_mail(PLANTILLA, "cliente@gmail.com", _contexto())
    assert "Google" in str(list(peticion._messages)[0])


@pytest.mark.django_db
def test_fuera_de_defensa_usa_el_envio_normal(settings):
    assert not hasattr(settings, "EMAIL_BACKEND_PROPUESTAS")
    AdaptadorCuentas().send_mail(PLANTILLA, "cliente@gmail.com", _contexto())
    assert [m.to for m in mail.outbox] == [["cliente@gmail.com"]]
