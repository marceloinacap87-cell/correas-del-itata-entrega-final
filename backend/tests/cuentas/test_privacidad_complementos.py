from io import StringIO
from unittest.mock import patch

import pytest
from allauth.socialaccount.models import SocialAccount
from django.core import mail, signing
from django.core.exceptions import ValidationError
from django.core.management import call_command
from django.core.management.base import CommandError

from apps.cuentas.forms_registro import CamposRegistroCliente
from apps.cuentas.models import Rol
from apps.privacidad import services as s
from apps.privacidad.avisos import enviar_aviso
from apps.privacidad.models import AvisoCierre, BloqueoRestauracion, Cierre

pytestmark = pytest.mark.django_db


def test_mayoria_edad_obligatoria(settings):
    settings.PRIVACIDAD_EXIGIR_POLITICA = False
    datos = {"nombre": "Ana", "acepta_privacidad": True}
    assert "declara_mayoria_edad" in CamposRegistroCliente(datos).errors
    assert CamposRegistroCliente({**datos, "declara_mayoria_edad": True}).is_valid()


def test_cierre_avisa_despues_commit_y_no_repite(crear_usuario, django_capture_on_commit_callbacks):
    usuario = crear_usuario(rol=Rol.CONSUMIDOR)
    correo = usuario.correo
    with django_capture_on_commit_callbacks(execute=True):
        s.cerrar(usuario)
        assert not mail.outbox
    aviso = AvisoCierre.objects.get()
    assert mail.outbox[0].to == [correo]
    assert "documentos tributarios" in mail.outbox[0].body
    assert aviso.enviado_en and not aviso.destinatario
    assert enviar_aviso(aviso.pk) is False
    assert len(mail.outbox) == 1


def test_fallo_smtp_no_reabre_y_admite_reintento(crear_usuario, django_capture_on_commit_callbacks):
    usuario = crear_usuario(rol=Rol.CONSUMIDOR)
    with (
        patch("apps.privacidad.avisos.send_mail", side_effect=OSError("simulado")),
        django_capture_on_commit_callbacks(execute=True),
    ):
        s.cerrar(usuario)
    usuario.refresh_from_db()
    aviso = AvisoCierre.objects.get()
    assert not usuario.is_active and aviso.destinatario and aviso.intentos == 1
    assert enviar_aviso(aviso.pk)
    assert len(mail.outbox) == 1


def test_cierre_bloquea_deuda_entregada(crear_usuario, empresa, variante):
    from apps.ventas.models import EstadoPedido, LineaPedido, Pedido

    usuario = crear_usuario(rol=Rol.CLIENTE_EMPRESA, cliente=empresa)
    pedido = Pedido.objects.create(
        numero=999, cliente=empresa, canal="empresa", estado=EstadoPedido.ENTREGADO
    )
    LineaPedido.objects.create(pedido=pedido, variante=variante, cantidad=2, precio_neto=1000)
    with pytest.raises(ValidationError, match="saldos pendientes"):
        s.cerrar(usuario)
    assert not Cierre.objects.exists() and not AvisoCierre.objects.exists()
    usuario.refresh_from_db()
    assert usuario.is_active


@pytest.fixture
def registro(tmp_path, monkeypatch):
    monkeypatch.setenv("PRIVACIDAD_RESTAURACION_CLAVE", "r" * 40)
    monkeypatch.setenv("PRIVACIDAD_RESTAURACION_ENTORNO", "prueba-aislada")
    return tmp_path / "cierres.firmado"


def test_exportacion_solo_huellas_y_no_sobrescribe(registro, crear_usuario):
    usuario = crear_usuario(rol=Rol.CONSUMIDOR)
    correo = usuario.correo
    s.cerrar(usuario)
    call_command("reconciliar_privacidad", str(registro), exportar=True, stdout=StringIO())
    datos = signing.loads(registro.read_text(), key="r" * 40, salt="hu80-restauracion-v1")
    assert correo not in str(datos)
    assert datos["cierres"][0]["correo"] == s.huella_correo(correo)
    with pytest.raises(FileExistsError):
        call_command("reconciliar_privacidad", str(registro), exportar=True)


def _firmar(registro, correo, uid="original"):
    datos = {
        "version": 1,
        "entorno": "prueba-aislada",
        "control": s.huella_correo("control-restauracion"),
        "cierres": [{"correo": s.huella_correo(correo), "google": [s.huella_google(uid)]}],
    }
    registro.write_text(signing.dumps(datos, key="r" * 40, salt="hu80-restauracion-v1"))


def test_restauracion_simula_y_reaplica_por_google_sin_pk(registro, crear_usuario):
    usuario = crear_usuario(rol=Rol.CONSUMIDOR)
    SocialAccount.objects.create(user=usuario, provider="google", uid="original")
    _firmar(registro, "correo-antiguo@example.test")
    call_command("reconciliar_privacidad", str(registro), stdout=StringIO())
    assert not BloqueoRestauracion.objects.exists()
    usuario.refresh_from_db()
    assert usuario.is_active
    call_command("reconciliar_privacidad", str(registro), aplicar=True, stdout=StringIO())
    usuario.refresh_from_db()
    assert not usuario.is_active and not SocialAccount.objects.exists()
    assert s.correo_cerrado("correo-antiguo@example.test") and s.google_cerrado("original")
    version = usuario.version_sesion
    call_command("reconciliar_privacidad", str(registro), aplicar=True, stdout=StringIO())
    usuario.refresh_from_db()
    assert usuario.version_sesion == version
    assert not mail.outbox


@pytest.mark.parametrize("alteracion", ["firma", "entorno", "hmac"])
def test_restauracion_rechaza_archivo_incompatible(
    registro, crear_usuario, monkeypatch, alteracion
):
    usuario = crear_usuario(rol=Rol.CONSUMIDOR)
    _firmar(registro, usuario.correo)
    if alteracion == "firma":
        registro.write_text(registro.read_text() + "alterado")
    elif alteracion == "entorno":
        monkeypatch.setenv("PRIVACIDAD_RESTAURACION_ENTORNO", "otro")
    else:
        with (
            patch(
                "apps.privacidad.management.commands.reconciliar_privacidad.huella_correo",
                return_value="incompatible",
            ),
            pytest.raises(CommandError),
        ):
            call_command("reconciliar_privacidad", str(registro), aplicar=True)
        return
    with pytest.raises(CommandError):
        call_command("reconciliar_privacidad", str(registro), aplicar=True)
    usuario.refresh_from_db()
    assert usuario.is_active and not BloqueoRestauracion.objects.exists()
