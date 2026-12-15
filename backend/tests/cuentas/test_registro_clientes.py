"""HU-69: registro de clientes con correo (verificado por código) o con Google simulado."""

import logging
import re
from unittest.mock import patch
from urllib.parse import parse_qs, urlparse

import pytest
from allauth.account.models import EmailAddress
from allauth.socialaccount.models import SocialAccount
from django.core import mail
from django.core.cache import cache
from django.test import Client
from django.urls import reverse

from apps.cuentas.models import Bitacora, Rol, Usuario
from apps.ventas.models import Cliente, TipoCliente

pytestmark = pytest.mark.django_db

CLAVE_NUEVA = "una-clave-larga-y-segura-7"


def _datos(correo="nueva@example.test", **extra):
    return {
        "nombre": "Daniela Soto",
        "email": correo,
        "password1": CLAVE_NUEVA,
        "password2": CLAVE_NUEVA,
        "acepta_privacidad": "on",
        "declara_mayoria_edad": "on",
        **extra,
    }


def _codigo(correo):
    mensaje = next(m for m in reversed(mail.outbox) if m.to == [correo])
    encontrado = re.search(r"\n\n([A-Z0-9-]{4,12})\s*(?:\n|$)", mensaje.body)
    assert encontrado, mensaje.body
    return encontrado.group(1)


def _registrar(navegador, vista="crear_cuenta_por_menor", consulta="", **datos):
    return navegador.post(reverse(vista) + consulta, _datos(**datos))


def test_elegir_tipo_de_cuenta(client):
    texto = client.get(reverse("crear_cuenta")).content.decode()
    assert reverse("crear_cuenta_por_menor") in texto
    assert reverse("crear_cuenta_mayorista") in texto
    assert "Google" not in texto  # Sin credenciales no se ofrece.


def test_registro_al_por_menor_verifica_el_correo_con_codigo(client):
    respuesta = _registrar(client)
    assert respuesta.status_code == 302
    assert respuesta["Location"] == reverse("account_email_verification_sent")
    usuario = Usuario.objects.get(correo="nueva@example.test")
    assert usuario.rol == Rol.CONSUMIDOR and usuario.nombre == "Daniela Soto"
    assert usuario.privacidad_aceptada_en is not None
    assert usuario.mayoria_edad_declarada_en is not None
    assert "_auth_user_id" not in client.session  # Aún no verifica el correo.
    respuesta = client.post(
        reverse("account_email_verification_sent"), {"code": _codigo(usuario.correo)}
    )
    assert respuesta["Location"] == reverse("mi_cuenta")
    assert client.session["_auth_user_id"] == str(usuario.pk)
    assert EmailAddress.objects.get(user=usuario).verified
    assert Bitacora.objects.filter(
        accion="registro_cliente", entidad_id=usuario.pk, usuario=usuario
    ).exists()


def test_registro_exige_aceptar_la_privacidad(client):
    datos = _datos()
    datos.pop("acepta_privacidad")
    respuesta = client.post(reverse("crear_cuenta_por_menor"), datos)
    assert respuesta.status_code == 200
    assert "política de privacidad" in respuesta.content.decode()
    assert not Usuario.objects.exists()


def test_registro_que_intenta_inyectar_un_rol_crea_un_consumidor(client, empresa):
    _registrar(
        client,
        rol=Rol.DUENO,
        is_staff="on",
        is_superuser="on",
        cliente=str(empresa.pk),
        cliente_tienda=str(empresa.pk),
        groups="1",
    )
    usuario = Usuario.objects.get(correo="nueva@example.test")
    assert usuario.rol == Rol.CONSUMIDOR
    assert not usuario.is_staff and not usuario.is_superuser
    assert usuario.cliente is None and usuario.cliente_tienda is None
    assert not usuario.groups.exists() and not usuario.user_permissions.exists()


def test_registro_con_el_correo_de_un_trabajador_no_lo_revela_ni_lo_modifica(client, crear_usuario):
    dueno = crear_usuario(rol=Rol.DUENO, nombre="Dueño")
    nuevo = _registrar(Client(), correo="otra@example.test")
    existente = _registrar(client, correo=dueno.correo.upper())
    assert (existente.status_code, existente["Location"]) == (nuevo.status_code, nuevo["Location"])
    assert Usuario.objects.filter(correo=dueno.correo).count() == 1
    dueno.refresh_from_db()
    assert (
        dueno.rol == Rol.DUENO
        and dueno.nombre == "Dueño"
        and dueno.check_password("clave-de-prueba-larga")
    )
    assert "_auth_user_id" not in client.session


def test_registro_mayorista_lleva_a_los_datos_de_la_empresa(client):
    _registrar(client, vista="crear_cuenta_mayorista")
    respuesta = client.post(
        reverse("account_email_verification_sent"), {"code": _codigo("nueva@example.test")}
    )
    assert respuesta["Location"] == reverse("solicitud_mayorista")
    assert Usuario.objects.get().rol == Rol.CONSUMIDOR


def test_limite_de_registros_por_ip(client, settings):
    settings.RATELIMIT_ENABLE = True
    settings.REGISTRO_CLIENTES_TASA = "1/h"
    cache.clear()
    assert _registrar(client, correo="a@example.test").status_code == 302
    respuesta = _registrar(Client(), correo="b@example.test")
    assert respuesta.status_code == 429
    assert "demasiadas cuentas" in respuesta.content.decode()
    assert Usuario.objects.count() == 1
    cache.clear()


def test_evento_registro_cliente_sin_datos_personales(client, caplog, monkeypatch):
    monkeypatch.setattr(logging.getLogger("correas.seguridad"), "propagate", True)
    caplog.set_level(logging.INFO, logger="correas.seguridad")
    _registrar(client, vista="crear_cuenta_mayorista")
    lineas = {r.getMessage() for r in caplog.records if "evento=registro_cliente" in r.getMessage()}
    (linea,) = lineas
    usuario = Usuario.objects.get()
    assert f"usuario={usuario.pk} " in linea and "metodo=correo" in linea
    assert "tipo=mayorista" in linea
    for dato in (usuario.correo, "Daniela", CLAVE_NUEVA):
        assert dato.lower() not in linea.lower()


def test_rutas_de_allauth_siguen_disponibles(client):
    assert client.get(reverse("account_reset_password")).status_code == 200
    assert client.get(reverse("account_signup"))["Location"] == reverse("crear_cuenta")


# --- Google simulado (sin red)


@pytest.fixture
def google(settings):
    settings.GOOGLE_CLIENT_ID = "id-prueba.apps.googleusercontent.com"
    settings.GOOGLE_CLIENT_SECRET = "secreto-prueba"
    settings.SOCIALACCOUNT_PROVIDERS = {
        "google": {
            **settings.SOCIALACCOUNT_PROVIDERS["google"],
            "APPS": [{"client_id": settings.GOOGLE_CLIENT_ID, "secret": "secreto", "key": ""}],
        }
    }

    def ingresar(navegador, correo, *, uid="g-1", nombre="Pía Google", siguiente=""):
        consulta = f"?next={siguiente}" if siguiente else ""
        respuesta = navegador.post(reverse("google_login") + consulta)
        assert respuesta.status_code == 302
        destino = urlparse(respuesta["Location"])
        assert destino.netloc == "accounts.google.com"
        estado = parse_qs(destino.query)["state"][0]
        datos = {"id": uid, "email": correo, "verified_email": True, "name": nombre}
        with (
            patch(
                "allauth.socialaccount.providers.oauth2.client.OAuth2Client.get_access_token",
                return_value={"access_token": "token-falso", "expires_in": 3600},
            ),
            patch(
                "allauth.socialaccount.providers.google.views.GoogleOAuth2Adapter._fetch_user_info",
                return_value=datos,
            ),
        ):
            return navegador.get(
                reverse("google_callback"), {"code": "codigo-falso", "state": estado}
            )

    return ingresar


def test_inicio_con_google_permite_el_envio_a_google_en_la_csp(client, google):
    respuesta = client.get(reverse("google_login"))
    assert "https://accounts.google.com" in respuesta.headers["Content-Security-Policy"]
    assert "Continuar con Google" in client.get(reverse("ingreso_clientes")).content.decode()


def test_google_crea_un_consumidor_tras_aceptar_la_privacidad(client, google):
    respuesta = google(client, "pia@gmail.test")
    assert respuesta["Location"] == reverse("socialaccount_signup")
    pagina = client.get(respuesta["Location"])
    assert pagina.status_code == 200
    assert pagina.context["form"].fields["email"].disabled
    # Sin aceptar la privacidad no se crea nada.
    assert client.post(respuesta["Location"], {"nombre": "Pía"}).status_code == 200
    assert not Usuario.objects.exists()
    final = client.post(
        respuesta["Location"],
        {
            "nombre": "Pía Google",
            "acepta_privacidad": "on",
            "declara_mayoria_edad": "on",
            "email": "otro@example.test",
        },
    )
    usuario = Usuario.objects.get()
    # El correo no se puede cambiar: queda el de Google, verificado.
    assert usuario.correo == "pia@gmail.test" and usuario.rol == Rol.CONSUMIDOR
    assert usuario.privacidad_aceptada_en is not None and not usuario.is_staff
    assert EmailAddress.objects.get(user=usuario).verified
    assert final["Location"] == reverse("mi_cuenta")
    assert client.session["_auth_user_id"] == str(usuario.pk)
    # Segundo ingreso: entra directo a la misma cuenta.
    otro = Client()
    respuesta = google(otro, "pia@gmail.test")
    assert respuesta["Location"] == reverse("inicio")
    assert otro.session["_auth_user_id"] == str(usuario.pk)
    otro.logout()
    respuesta = google(otro, "pia@gmail.test", siguiente="/catalogo/?categoria=correas")
    assert respuesta["Location"] == "/catalogo/?categoria=correas"


@pytest.mark.parametrize("rol", [Rol.DUENO, Rol.ADMINISTRACION, Rol.OPERARIO, Rol.CONSUMIDOR])
def test_google_con_el_correo_de_una_cuenta_existente_no_vincula_ni_entra(
    client, google, crear_usuario, rol
):
    existente = crear_usuario(rol=rol, correo="persona@gmail.test")
    respuesta = google(client, "persona@gmail.test")
    assert respuesta["Location"] == reverse("ingreso_clientes")
    assert "_auth_user_id" not in client.session
    assert not SocialAccount.objects.exists()
    assert Usuario.objects.count() == 1
    existente.refresh_from_db()
    assert existente.rol == rol
    mensajes = [str(m) for m in client.get(reverse("ingreso_clientes")).context["messages"]]
    assert any("No pudimos ingresar con esa cuenta de Google" in m for m in mensajes)


def test_vinculacion_automatica_por_correo_esta_desactivada(settings):
    from allauth.socialaccount import app_settings

    from apps.cuentas.adapters import AdaptadorGoogle

    assert app_settings.EMAIL_AUTHENTICATION is False
    assert app_settings.EMAIL_AUTHENTICATION_AUTO_CONNECT is False
    adaptador = AdaptadorGoogle()
    assert adaptador.can_authenticate_by_email(None, "x@example.test") is False
    assert adaptador.authenticate_by_email(None) is None


def test_google_vinculado_a_una_cuenta_que_paso_a_interna_no_entra(client, google):
    google(client, "pia@gmail.test")
    client.post(
        reverse("socialaccount_signup"),
        {"nombre": "Pía", "acepta_privacidad": "on", "declara_mayoria_edad": "on"},
    )
    usuario = Usuario.objects.get()
    Usuario.objects.filter(pk=usuario.pk).update(rol=Rol.ADMINISTRACION)
    otro = Client()
    respuesta = google(otro, "pia@gmail.test")
    assert respuesta["Location"] == reverse("ingreso_clientes")
    assert "_auth_user_id" not in otro.session


def test_trabajador_no_puede_vincular_google(client, google, crear_usuario, con_totp):
    client.force_login(con_totp(crear_usuario(rol=Rol.OPERARIO)))
    respuesta = client.post(reverse("google_login") + "?process=connect")
    estado = parse_qs(urlparse(respuesta["Location"]).query)["state"][0]
    with (
        patch(
            "allauth.socialaccount.providers.oauth2.client.OAuth2Client.get_access_token",
            return_value={"access_token": "token-falso", "expires_in": 3600},
        ),
        patch(
            "allauth.socialaccount.providers.google.views.GoogleOAuth2Adapter._fetch_user_info",
            return_value={"id": "g-9", "email": "nuevo@gmail.test", "verified_email": True},
        ),
    ):
        respuesta = client.get(reverse("google_callback"), {"code": "x", "state": estado})
    assert respuesta["Location"] == reverse("ingreso_clientes")
    assert not SocialAccount.objects.exists()


def test_google_para_mayorista_vuelve_a_la_solicitud(client, google):
    respuesta = google(client, "empresa@gmail.test", siguiente=reverse("solicitud_mayorista"))
    final = client.post(
        respuesta["Location"],
        {"nombre": "Empresa", "acepta_privacidad": "on", "declara_mayoria_edad": "on"},
    )
    assert final["Location"] == reverse("solicitud_mayorista")


def test_cliente_creado_por_registro_nunca_es_empresa(client):
    _registrar(client)
    assert not Cliente.objects.filter(tipo=TipoCliente.EMPRESA).exists()


def test_formulario_final_google_usa_diseno_y_privacidad_del_sitio(client, google):
    respuesta = google(client, "registro@example.test")
    formulario = client.get(respuesta["Location"])
    assert formulario.status_code == 200
    assert "socialaccount/signup.html" in [t.name for t in formulario.templates]
    assert "Completar registro con Google" in formulario.content.decode()
    assert reverse("sitio:privacidad") in formulario.content.decode()
    assert 'name="acepta_privacidad"' in formulario.content.decode()


def test_google_registra_version_informada(client, google, crear_usuario, settings):
    from apps.privacidad.models import Aceptacion
    from apps.privacidad.services import publicar, token_politica

    settings.PRIVACIDAD_EXIGIR_POLITICA = True
    politica = publicar(
        actor=crear_usuario(rol=Rol.DUENO),
        version="google-v1",
        texto="Política de prueba",
        resumen="Primera",
    )
    respuesta = google(client, "version-google@example.test")
    pagina = client.get(respuesta["Location"])
    assert 'name="politica_token"' in pagina.content.decode()
    final = client.post(
        respuesta["Location"],
        {
            "nombre": "Persona Google",
            "acepta_privacidad": "on",
            "declara_mayoria_edad": "on",
            "politica_token": token_politica(politica),
        },
    )
    assert final.status_code == 302
    fila = Aceptacion.objects.get()
    assert fila.politica == politica and fila.metodo == "google"
