"""HU-72: accesos separados de clientes y trabajadores, con el mismo error genérico."""

import logging
from urllib.parse import parse_qs, urlparse

import pytest
from allauth.account.models import EmailAddress
from allauth.mfa.totp.internal.auth import TOTP, generate_totp_secret
from django.core import mail
from django.core.cache import cache
from django.test import Client
from django.urls import reverse

from apps.cuentas.models import Rol
from tests.conftest import CLAVE

pytestmark = pytest.mark.django_db

ROLES_TRABAJADORES = [Rol.DUENO, Rol.ADMINISTRACION, Rol.OPERARIO]
ROLES_CLIENTES = [Rol.CONSUMIDOR, Rol.CLIENTE_EMPRESA]


@pytest.mark.parametrize("rol", ROLES_TRABAJADORES + ROLES_CLIENTES)
def test_confirmar_acceso_admite_solo_clave_correcta(client, crear_usuario, rol):
    usuario = _verificado(crear_usuario(rol=rol))
    client.force_login(usuario)
    ruta = reverse("account_reauthenticate")
    rechazo = client.post(ruta, {"password": "clave-equivocada"})
    assert rechazo.status_code == 200
    assert rechazo.context["form"].errors
    aceptado = client.post(ruta, {"password": CLAVE})
    assert aceptado.status_code == 302
    assert client.session["_auth_user_id"] == str(usuario.pk)


def _verificado(usuario):
    EmailAddress.objects.create(user=usuario, email=usuario.correo, verified=True, primary=True)
    return usuario


def _ingresar(navegador, acceso, correo, clave=CLAVE, **extra):
    return navegador.post(reverse(acceso), {"login": correo, "password": clave}, **extra)


def _errores(respuesta):
    return list(respuesta.context["form"].non_field_errors())


@pytest.mark.parametrize("rol", ROLES_TRABAJADORES)
def test_trabajador_por_el_acceso_de_clientes_recibe_el_error_de_clave_incorrecta(
    client, crear_usuario, rol
):
    trabajador = crear_usuario(rol=rol)
    rechazo = _ingresar(client, "ingreso_clientes", trabajador.correo)
    assert "_auth_user_id" not in client.session
    clave_mala = _ingresar(Client(), "ingreso_clientes", trabajador.correo, "otra-clave-mala-1")
    sin_cuenta = _ingresar(Client(), "ingreso_clientes", "nadie@example.test")
    assert rechazo.status_code == clave_mala.status_code == sin_cuenta.status_code == 200
    assert _errores(rechazo) == _errores(clave_mala) == _errores(sin_cuenta)
    assert _errores(rechazo)


@pytest.mark.parametrize("rol", ROLES_CLIENTES)
def test_cliente_por_el_acceso_de_trabajadores_recibe_el_error_de_clave_incorrecta(
    client, crear_usuario, rol
):
    cliente = _verificado(crear_usuario(rol=rol))
    rechazo = _ingresar(client, "ingreso_trabajadores", cliente.correo)
    assert "_auth_user_id" not in client.session
    clave_mala = _ingresar(Client(), "ingreso_trabajadores", cliente.correo, "otra-clave-mala-1")
    assert _errores(rechazo) == _errores(clave_mala) and _errores(rechazo)
    # Por su propio acceso sí entra.
    _ingresar(client, "ingreso_clientes", cliente.correo)
    assert client.session["_auth_user_id"] == str(cliente.pk)


def test_rechazo_por_acceso_cuenta_para_el_limite_de_intentos(client, crear_usuario, settings):
    settings.ACCOUNT_RATE_LIMITS = {"login_failed": "5/5m/ip,5/5m/key"}
    cache.clear()
    operario = crear_usuario(rol=Rol.OPERARIO)
    for _ in range(5):
        _ingresar(client, "ingreso_clientes", operario.correo)
    # Con la clave correcta y por su acceso, el correo ya agotó los 5 intentos.
    _ingresar(Client(), "ingreso_trabajadores", operario.correo, REMOTE_ADDR="10.9.9.9")
    assert "_auth_user_id" not in client.session
    cache.clear()


def test_rechazo_por_acceso_queda_en_el_log_de_seguridad(
    client, crear_usuario, caplog, monkeypatch
):
    monkeypatch.setattr(logging.getLogger("correas.seguridad"), "propagate", True)
    caplog.set_level(logging.INFO, logger="correas.seguridad")
    dueno = crear_usuario(rol=Rol.DUENO)
    _ingresar(client, "ingreso_clientes", dueno.correo)
    (linea,) = {
        r.getMessage() for r in caplog.records if "evento=ingreso_fallido" in r.getMessage()
    }
    assert f"usuario={dueno.pk} " in linea and "motivo=acceso_no_corresponde" in linea
    assert dueno.correo not in linea and CLAVE not in linea


@pytest.mark.parametrize(
    ("acceso", "tasa", "otro"),
    [
        ("ingreso_clientes", "INGRESO_CLIENTES_TASA", "ingreso_trabajadores"),
        ("ingreso_trabajadores", "INGRESO_TRABAJADORES_TASA", "ingreso_clientes"),
    ],
)
def test_cada_acceso_tiene_su_propio_limite_por_ip(
    client, crear_usuario, settings, acceso, tasa, otro
):
    settings.RATELIMIT_ENABLE = True
    setattr(settings, tasa, "2/m")
    cache.clear()
    for _ in range(2):
        assert _ingresar(client, acceso, "nadie@example.test", "mala-clave-123").status_code == 200
    limitado = _ingresar(client, acceso, "nadie@example.test", "mala-clave-123")
    assert limitado.status_code == 429
    assert "demasiados intentos" in limitado.content.decode()
    # El otro acceso no comparte el límite.
    assert _ingresar(client, otro, "nadie@example.test", "mala-clave-123").status_code == 200
    cache.clear()


@pytest.mark.parametrize(
    ("siguiente", "acceso"),
    [
        ("", "ingreso_clientes"),
        ("/", "ingreso_clientes"),
        ("/tienda/checkout/", "ingreso_clientes"),
        ("/portal/pedidos/", "ingreso_clientes"),
        ("/mi-cuenta/", "ingreso_clientes"),
        ("/pedidos/", "ingreso_trabajadores"),
        ("/usuarios/", "ingreso_trabajadores"),
        ("/administracion-sitio/", "ingreso_trabajadores"),
    ],
)
def test_ingreso_de_allauth_redirige_al_acceso_que_corresponde(client, siguiente, acceso):
    url = reverse("account_login") + (f"?next={siguiente}" if siguiente else "")
    respuesta = client.get(url)
    assert respuesta.status_code == 302
    assert respuesta["Location"].startswith(reverse(acceso))
    if siguiente:
        assert "next=" in respuesta["Location"]


def test_post_directo_a_cuentas_login_aplica_las_reglas_de_trabajadores(client, crear_usuario):
    consumidor = _verificado(crear_usuario(rol=Rol.CONSUMIDOR))
    client.post(reverse("account_login"), {"login": consumidor.correo, "password": CLAVE})
    assert "_auth_user_id" not in client.session
    operario = crear_usuario(rol=Rol.OPERARIO)
    client.post(reverse("account_login"), {"login": operario.correo, "password": CLAVE})
    assert client.session["_auth_user_id"] == str(operario.pk)


@pytest.mark.parametrize(
    ("rol", "destino"),
    [(Rol.CONSUMIDOR, "inicio"), (Rol.CLIENTE_EMPRESA, "inicio")],
)
def test_cliente_llega_al_inicio(client, crear_usuario, rol, destino):
    usuario = _verificado(crear_usuario(rol=rol))
    respuesta = _ingresar(client, "ingreso_clientes", usuario.correo)
    assert respuesta.status_code == 302 and respuesta["Location"] == reverse(destino)


@pytest.mark.parametrize("siguiente", ["/catalogo/?categoria=correas", "https://externo.test/"])
def test_ingreso_cliente_conserva_destino_local_y_rechaza_externo(client, crear_usuario, siguiente):
    usuario = _verificado(crear_usuario(rol=Rol.CONSUMIDOR))
    respuesta = client.post(
        reverse("ingreso_clientes"),
        {"login": usuario.correo, "password": CLAVE, "next": siguiente},
    )
    esperado = siguiente if siguiente.startswith("/") else reverse("inicio")
    assert respuesta["Location"] == esperado


def test_ingreso_conserva_filtros_para_formulario_y_google(client):
    siguiente = "/catalogo/?categoria=correas&pagina=2"
    pagina = client.get(reverse("ingreso_clientes"), {"next": siguiente})
    assert pagina.context["redirect_field_value"] == siguiente
    assert parse_qs(urlparse(pagina.context["url_google"]).query)["next"] == [siguiente]


def test_operario_llega_al_taller_sin_verificar_el_correo(client, crear_usuario):
    operario = crear_usuario(rol=Rol.OPERARIO)  # Sin EmailAddress: las crea el dueño.
    respuesta = _ingresar(client, "ingreso_trabajadores", operario.correo)
    assert respuesta["Location"] == reverse("produccion:escanear")
    assert client.session["_auth_user_id"] == str(operario.pk)
    assert not mail.outbox


def test_dueno_pasa_por_el_segundo_factor(client, crear_usuario):
    dueno = crear_usuario(rol=Rol.DUENO)
    TOTP.activate(dueno, generate_totp_secret())
    respuesta = _ingresar(client, "ingreso_trabajadores", dueno.correo)
    assert respuesta["Location"] == reverse("mfa_authenticate")
    assert "_auth_user_id" not in client.session


def test_cliente_sin_correo_verificado_recibe_un_codigo(client, crear_usuario):
    consumidor = crear_usuario(rol=Rol.CONSUMIDOR)
    respuesta = _ingresar(client, "ingreso_clientes", consumidor.correo)
    assert "_auth_user_id" not in client.session
    assert respuesta["Location"] == reverse("account_email_verification_sent")
    assert mail.outbox and mail.outbox[0].to == [consumidor.correo]


def test_google_solo_aparece_en_el_acceso_de_clientes_y_con_credenciales(client, settings):
    sin_credenciales = client.get(reverse("ingreso_clientes")).content.decode()
    assert "Continuar con Google" not in sin_credenciales
    settings.GOOGLE_CLIENT_ID, settings.GOOGLE_CLIENT_SECRET = "id-prueba", "secreto-prueba"
    clientes = client.get(reverse("ingreso_clientes"))
    assert "Continuar con Google" in clientes.content.decode()
    assert "https://accounts.google.com" in clientes.headers["Content-Security-Policy"]
    trabajadores = client.get(reverse("ingreso_trabajadores"))
    texto = trabajadores.content.decode()
    assert "Google" not in texto and reverse("crear_cuenta") not in texto
    assert "accounts.google.com" not in trabajadores.headers["Content-Security-Policy"]


INTERNAS = [
    ("ventas:bandeja", ()),
    ("catalogo:precios", ()),
    ("materiales:lista", ()),
    ("usuarios:lista", ()),
    ("bitacora", ()),
    ("inventario", ()),
    ("proyeccion", ()),
    ("ordenes_compra", ()),
    ("produccion:bandeja", ()),
    ("tablero", ()),
    ("comparacion", ()),
    ("exportar_contabilidad", ()),
    ("solicitudes_mayoristas", ()),
    ("planificacion:configurar", ()),
    ("cargas:inicio", ()),
]


@pytest.mark.parametrize("rol", ROLES_CLIENTES)
@pytest.mark.parametrize(("nombre", "argumentos"), INTERNAS)
def test_sesion_de_cliente_nunca_abre_pantallas_internas(
    client, crear_usuario, rol, nombre, argumentos
):
    client.force_login(crear_usuario(rol=rol))
    respuesta = client.get(reverse(nombre, args=argumentos))
    assert respuesta.status_code in (302, 403, 404)
    if respuesta.status_code == 302:
        assert not respuesta["Location"].startswith(reverse(nombre, args=argumentos))


@pytest.mark.parametrize("rol", ROLES_CLIENTES)
def test_sesion_de_cliente_no_entra_al_admin(client, crear_usuario, rol):
    client.force_login(crear_usuario(rol=rol))
    respuesta = client.get("/administracion-sitio/")
    assert respuesta.status_code == 302 and "login" in respuesta["Location"]


@pytest.mark.parametrize(
    ("rol", "destino"),
    [(Rol.OPERARIO, "ingreso_trabajadores"), (Rol.CONSUMIDOR, "ingreso_clientes")],
)
def test_al_salir_cada_uno_vuelve_a_su_acceso(client, crear_usuario, rol, destino):
    client.force_login(crear_usuario(rol=rol))
    respuesta = client.post(reverse("account_logout"))
    assert respuesta["Location"] == reverse(destino)
