"""HU-80: evidencia, acceso por titular, derechos, cierre y exportación."""

import uuid
from datetime import timedelta
from io import StringIO

import pytest
from allauth.account.models import EmailAddress
from allauth.socialaccount.models import SocialAccount
from django.core.exceptions import PermissionDenied, ValidationError
from django.core.management import call_command
from django.test import Client
from django.urls import reverse
from django.utils import timezone

from apps.cuentas.models import Rol
from apps.privacidad import services as s
from apps.privacidad.forms import AceptarForm
from apps.privacidad.models import Aceptacion, Cierre, Descarga, Evento, Politica, Solicitud
from tests.conftest import CLAVE

pytestmark = pytest.mark.django_db


@pytest.fixture
def dueno(crear_usuario):
    return crear_usuario(rol=Rol.DUENO)


@pytest.fixture
def pedido(empresa):
    from apps.ventas.models import Pedido

    return Pedido.objects.create(numero=1, cliente=empresa, canal="empresa")


@pytest.fixture
def titular(crear_usuario):
    return crear_usuario(rol=Rol.CONSUMIDOR)


@pytest.fixture
def politica(dueno):
    return s.publicar(
        actor=dueno, version="v1", texto="Texto informado de prueba", resumen="Inicial"
    )


def test_politica_inmutable_y_aceptacion_versionada(dueno, titular, politica):
    token = s.token_politica(politica)
    fila = s.aceptar(usuario=titular, token=token, metodo="correo")
    assert s.aceptar(usuario=titular, token=token, metodo="correo").pk == fila.pk
    assert fila.politica_id == politica.pk and fila.fecha
    for accion in (
        lambda: Politica.objects.filter(pk=politica.pk).update(texto="otro"),
        lambda: politica.save(),
        lambda: politica.delete(),
        lambda: Aceptacion.objects.all().delete(),
    ):
        with pytest.raises(ValidationError):
            accion()
    s.publicar(actor=dueno, version="v2", texto="Nueva información", resumen="Cambio")
    with pytest.raises(ValidationError, match="cambió"):
        s.aceptar(usuario=titular, token=token, metodo="cuenta")
    assert not AceptarForm({"politica_token": token, "acepta": "on"}).is_valid()
    with pytest.raises(PermissionDenied):
        s.publicar(actor=titular, version="v3", texto="x", resumen="x")


def test_versiones_publicas_y_usuarios_previos(client, titular, politica):
    html = client.get(reverse("sitio:privacidad")).content.decode()
    assert "v1" in html and "Texto informado" in html
    client.force_login(titular)
    pagina = client.get(reverse("privacidad:centro"))
    assert pagina.status_code == 200
    assert "No consta una versión aceptada" in pagina.content.decode()
    assert not Aceptacion.objects.exists()


def test_demo_no_se_publica_en_entorno_normal(dueno, settings):
    settings.ES_DEMO_LOCAL = False
    with pytest.raises(ValidationError):
        s.publicar(actor=dueno, version="demo", texto="x", resumen="x", demostracion=True)


def test_derechos_idempotentes_separados_y_atencion(
    client, titular, crear_usuario, dueno, politica
):
    otra = crear_usuario(rol=Rol.CONSUMIDOR)
    ref = uuid.uuid4()
    fila = s.solicitar(usuario=titular, tipo="acceso", detalle="Mis datos", referencia=ref)
    assert (
        s.solicitar(usuario=titular, tipo="acceso", detalle="Mis datos", referencia=ref).pk
        == fila.pk
    )
    assert fila.vence_en is None
    with pytest.raises(PermissionDenied):
        s.solicitar(usuario=otra, tipo="acceso", detalle="x", referencia=ref)
    with pytest.raises(PermissionDenied):
        s.atender(
            actor=titular,
            solicitud_id=fila.pk,
            version=0,
            estado="resuelta",
            respuesta="x",
            verificar=True,
            vence_en=timezone.localdate(),
        )
    with pytest.raises(ValidationError, match="identidad"):
        s.atender(
            actor=dueno,
            solicitud_id=fila.pk,
            version=0,
            estado="resuelta",
            respuesta="x",
            verificar=False,
            vence_en=timezone.localdate(),
        )
    s.atender(
        actor=dueno,
        solicitud_id=fila.pk,
        version=0,
        estado="resuelta",
        respuesta="Entregada al titular",
        verificar=True,
        vence_en=timezone.localdate(),
    )
    assert Evento.objects.filter(solicitud=fila).count() == 2
    client.force_login(otra)
    assert "Mis datos</p>" not in client.get(reverse("privacidad:centro")).content.decode()
    assert client.get(reverse("privacidad:atender", args=[ref])).status_code == 403
    client.force_login(titular)
    assert "Entregada al titular" in client.get(reverse("privacidad:centro")).content.decode()


def test_descarga_propietario_caducidad_un_solo_uso_y_sin_secretos(titular, crear_usuario):
    otra = crear_usuario(rol=Rol.CONSUMIDOR)
    descarga = s.preparar_descarga(titular)
    with pytest.raises(ValidationError):
        s.consumir_descarga(usuario=otra, identificador=descarga.identificador)
    datos = s.consumir_descarga(usuario=titular, identificador=descarga.identificador)
    assert datos["cuenta"]["correo"] == titular.correo
    assert "password" not in str(datos) and otra.correo not in str(datos)
    with pytest.raises(ValidationError):
        s.consumir_descarga(usuario=titular, identificador=descarga.identificador)
    descarga = s.preparar_descarga(titular)
    descarga.vence_en = timezone.now() - timedelta(seconds=1)
    descarga.save()
    with pytest.raises(ValidationError):
        s.consumir_descarga(usuario=titular, identificador=descarga.identificador)
    out = StringIO()
    call_command("limpiar_privacidad", stdout=out)
    assert Descarga.objects.filter(pk=descarga.pk).exists()
    call_command("limpiar_privacidad", aplicar=True, stdout=out)
    assert not Descarga.objects.filter(pk=descarga.pk).exists()


def test_desvinculacion_exige_acceso_alternativo(titular):
    cuenta = SocialAccount.objects.create(user=titular, provider="google", uid="g1")
    titular.set_unusable_password()
    titular.save()
    with pytest.raises(ValidationError):
        s.desvincular_google(titular)
    assert SocialAccount.objects.filter(pk=cuenta.pk).exists()
    titular.set_password(CLAVE)
    titular.save()
    EmailAddress.objects.create(user=titular, email=titular.correo, verified=True)
    s.desvincular_google(titular)
    assert not SocialAccount.objects.filter(pk=cuenta.pk).exists()


def test_cierre_revoca_sesiones_y_no_reabre_google(client, titular):
    correo = titular.correo
    SocialAccount.objects.create(user=titular, provider="google", uid="g1")
    client.force_login(titular)
    s.cerrar(titular)
    titular.refresh_from_db()
    assert not titular.is_active and not titular.has_usable_password()
    assert titular.correo != correo and titular.nombre == "Cuenta cerrada"
    assert Cierre.objects.filter(usuario=titular).exists() and s.correo_cerrado(correo)
    assert s.google_cerrado("g1") and not s.google_cerrado("otra-identidad")
    assert not SocialAccount.objects.filter(user=titular).exists()
    assert client.get(reverse("privacidad:centro")).status_code == 302


def test_cierre_no_elimina_pedido_pendiente(titular, pedido):
    titular.cliente_tienda = pedido.cliente
    titular.save()
    with pytest.raises(ValidationError, match="pendientes"):
        s.cerrar(titular)
    assert not Cierre.objects.exists()


def test_acciones_no_aceptan_get_ni_csrf_sin_reautenticacion(titular):
    navegador = Client(enforce_csrf_checks=True)
    navegador.force_login(titular)
    url = reverse("privacidad:accion", args=["cerrar"])
    assert navegador.post(url, {"confirmar": "on"}).status_code == 403
    respuesta = navegador.get(url)
    assert respuesta.status_code == 302  # allauth pide autenticación reciente
    assert not Cierre.objects.exists()


def test_registro_exige_version_y_graba_evidencia(client, politica, settings):
    settings.PRIVACIDAD_EXIGIR_POLITICA = True
    datos = {
        "nombre": "Persona",
        "email": "privacidad@example.test",
        "password1": CLAVE,
        "password2": CLAVE,
        "acepta_privacidad": "on",
        "declara_mayoria_edad": "on",
    }
    url = reverse("crear_cuenta_por_menor")
    assert client.post(url, datos).status_code == 200
    assert not Aceptacion.objects.exists()
    datos["politica_token"] = s.token_politica(politica)
    assert client.post(url, datos).status_code == 302
    assert Aceptacion.objects.get().politica_id == politica.pk


def test_google_sin_clave_exige_ingreso_reciente(client, titular):
    import time

    from allauth.account.internal.flows.login import record_authentication

    titular.set_unusable_password()
    titular.save()
    client.force_login(titular)
    url = reverse("privacidad:exportar")
    respuesta = client.get(url)
    assert respuesta.status_code == 403
    assert "Confirmar con Google" in respuesta.content.decode()
    # Usa la misma estructura de sesión que escribe allauth en un ingreso real.
    request = respuesta.wsgi_request
    record_authentication(request, titular, "socialaccount", provider="google", uid="g1")
    request.session.save()
    assert client.get(url).status_code == 200
    futuro = time.time() + 600
    with pytest.MonkeyPatch.context() as parche:
        parche.setattr("apps.privacidad.decorators.time.time", lambda: futuro)
        assert client.get(url).status_code == 403


def test_registro_sin_politica_no_crea_cuenta(client, settings):
    settings.PRIVACIDAD_EXIGIR_POLITICA = True
    datos = {
        "nombre": "Persona",
        "email": "sinpolitica@example.test",
        "password1": CLAVE,
        "password2": CLAVE,
        "acepta_privacidad": "on",
        "declara_mayoria_edad": "on",
        "politica_token": "inventado",
    }
    respuesta = client.post(reverse("crear_cuenta_por_menor"), datos)
    assert respuesta.status_code == 200 and not Aceptacion.objects.exists()


def test_vencimiento_y_control_de_edicion(titular, dueno, settings):
    settings.PRIVACIDAD_PLAZO_DIAS = 7  # parámetro sintético, no un plazo legal
    fila = s.solicitar(
        usuario=titular, tipo="oposicion", detalle="Revisión", referencia=uuid.uuid4()
    )
    assert fila.vence_en == timezone.localdate() + timedelta(days=7)
    s.atender(
        actor=dueno,
        solicitud_id=fila.pk,
        version=0,
        estado="revision",
        respuesta="En estudio",
        verificar=True,
        vence_en=fila.vence_en,
    )
    with pytest.raises(ValidationError, match="cambió"):
        s.atender(
            actor=dueno,
            solicitud_id=fila.pk,
            version=0,
            estado="resuelta",
            respuesta="x",
            verificar=True,
            vence_en=fila.vence_en,
        )


def test_cuenta_cerrada_no_se_reactiva_desde_administracion(titular, dueno):
    from apps.cuentas.services import activar_usuario

    s.cerrar(titular)
    with pytest.raises(ValidationError, match="cerrada"):
        activar_usuario(actor=dueno, usuario=titular, motivo="Prueba")


def test_gobierno_datos_no_aprueba_registros_incompletos():
    from apps.privacidad.models import Incidente, Tratamiento

    tratamiento = Tratamiento(nombre="Prueba", aprobada_en=timezone.localdate())
    with pytest.raises(ValidationError):
        tratamiento.clean()
    incidente = Incidente(detectado_en=timezone.now(), cerrado_en=timezone.now())
    with pytest.raises(ValidationError):
        incidente.clean()


def test_minimizacion_de_perfil_google(titular):
    from types import SimpleNamespace

    from apps.privacidad.signals import minimizar_google

    cuenta = SocialAccount.objects.create(
        user=titular,
        provider="google",
        uid="g1",
        extra_data={
            "name": "Persona",
            "email": titular.correo,
            "picture": "https://example.test/foto",
            "locale": "es",
        },
    )
    minimizar_google(None, None, SimpleNamespace(account=cuenta))
    cuenta.refresh_from_db()
    assert set(cuenta.extra_data) == {"name", "email"}


def test_solicitud_externa_no_se_vincula_por_correo(client, titular, dueno, con_totp):
    ref = uuid.uuid4()
    client.force_login(con_totp(dueno))
    respuesta = client.post(
        reverse("privacidad:gestion"),
        {
            "accion": "externa",
            "referencia": ref,
            "tipo": "acceso",
            "detalle": "Solicitud recibida por correo",
            "contacto_externo": titular.correo,
        },
    )
    assert respuesta.status_code == 302
    fila = Solicitud.objects.get(referencia=ref)
    assert fila.usuario_id is None and fila.contacto_externo == titular.correo
    client.force_login(titular)
    assert (
        "Solicitud recibida por correo"
        not in client.get(reverse("privacidad:centro")).content.decode()
    )
    with pytest.raises(PermissionDenied):
        s.registrar_externa(
            actor=titular,
            referencia=uuid.uuid4(),
            tipo="acceso",
            detalle="x",
            contacto_externo=titular.correo,
        )


def _identidad_reciente(client, titular):
    from allauth.account.internal.flows.login import record_authentication

    client.force_login(titular)
    request = client.get(reverse("privacidad:centro")).wsgi_request
    record_authentication(request, titular, "password", reauthenticated=True)
    request.session.save()


def test_flujos_web_de_solicitud_y_aceptacion(client, titular, politica):
    client.force_login(titular)
    url = reverse("privacidad:centro")
    assert (
        client.post(
            url, {"accion": "aceptar", "acepta": "on", "politica_token": s.token_politica(politica)}
        ).status_code
        == 302
    )
    assert Aceptacion.objects.filter(usuario=titular).count() == 1
    assert (
        client.post(
            url,
            {
                "accion": "solicitar",
                "referencia": uuid.uuid4(),
                "tipo": "rectificacion",
                "detalle": "Solicito corregir mi nombre",
            },
        ).status_code
        == 302
    )
    assert "Solicito corregir mi nombre" in client.get(url).content.decode()


def test_flujo_web_exportar_y_cerrar(client, titular):
    _identidad_reciente(client, titular)
    url = reverse("privacidad:exportar")
    assert client.post(url, {"confirmar": "on"}).status_code == 200
    descarga = Descarga.objects.get(usuario=titular)
    destino = reverse("privacidad:descargar", args=[descarga.identificador])
    respuesta = client.get(destino)
    assert respuesta.status_code == 200 and respuesta.json()["cuenta"]["correo"] == titular.correo
    assert "no-store" in respuesta["Cache-Control"]
    assert "attachment" in respuesta["Content-Disposition"]
    assert client.get(destino).status_code == 404
    cerrar = reverse("privacidad:accion", args=["cerrar"])
    assert client.get(cerrar).status_code == 200 and not Cierre.objects.exists()
    assert client.post(cerrar, {"confirmar": "on"}).status_code == 302
    assert "_auth_user_id" not in client.session


def test_flujo_web_desvincular_y_error_controlado(client, titular):
    SocialAccount.objects.create(user=titular, provider="google", uid="g-web")
    _identidad_reciente(client, titular)
    url = reverse("privacidad:accion", args=["desvincular"])
    assert client.post(url, {"confirmar": "on"}).status_code == 200
    assert SocialAccount.objects.filter(user=titular).exists()
    EmailAddress.objects.create(user=titular, email=titular.correo, verified=True)
    assert client.post(url, {"confirmar": "on"}).status_code == 302
    assert not SocialAccount.objects.filter(user=titular).exists()


def test_gestion_web_publicacion_y_respuesta(client, dueno, con_totp, titular):
    client.force_login(con_totp(dueno))
    url = reverse("privacidad:gestion")
    assert client.get(url).status_code == 200
    assert (
        client.post(
            url,
            {
                "version": "web-v1",
                "resumen": "Prueba",
                "texto": "Texto de prueba",
                "aprobada": "on",
            },
        ).status_code
        == 302
    )
    assert Politica.objects.filter(version="web-v1").exists()
    fila = s.solicitar(
        usuario=titular, tipo="portabilidad", detalle="Solicitud", referencia=uuid.uuid4()
    )
    detalle = reverse("privacidad:atender", args=[fila.referencia])
    assert client.get(detalle).status_code == 200
    assert (
        client.post(
            detalle,
            {
                "version": 0,
                "estado": "denegada",
                "verificar": "on",
                "vence_en": timezone.localdate(),
                "respuesta": "Fundamento de prueba, sin envío real",
            },
        ).status_code
        == 302
    )
    fila.refresh_from_db()
    assert fila.estado == "denegada" and fila.identidad_verificada_en


def test_diagnostico_y_alertas_de_plazo(titular):
    fila = s.solicitar(usuario=titular, tipo="acceso", detalle="Prueba", referencia=uuid.uuid4())
    fila.vence_en = timezone.localdate() - timedelta(days=1)
    fila.save()
    assert fila.vencida
    salida = StringIO()
    call_command("comprobar_privacidad", stdout=salida)
    assert "Solicitudes vencidas: 1" in salida.getvalue()
    assert titular.correo not in salida.getvalue()
