from datetime import date
from urllib.parse import parse_qs, urlsplit

import pytest
from allauth.account.models import EmailAddress
from django.urls import reverse
from django.utils import timezone

from apps.catalogo.models import CanalPrecio, ModoVenta, PrecioCliente, Producto
from apps.cuentas.models import EstadoSolicitud, Region, Rol, SolicitudMayorista
from tests.conftest import CLAVE

pytestmark = pytest.mark.django_db


@pytest.fixture
def ficha():
    producto = Producto.objects.create(
        codigo="C4-L",
        nombre="Correa lisa",
        ancho_cm=4,
        publicado_web=True,
        modo_venta=ModoVenta.COTIZAR,
    )
    return producto, reverse("sitio:producto", args=[producto.slug])


def test_visitante_ingresa_y_vuelve_a_la_ficha(client, crear_usuario, ficha):
    _, url = ficha
    destino = urlsplit(client.get(url).context["url_mayorista"])
    assert destino.path == reverse("ingreso_clientes")
    assert parse_qs(destino.query) == {"next": [url]}
    usuario = crear_usuario(rol=Rol.CONSUMIDOR)
    EmailAddress.objects.create(user=usuario, email=usuario.correo, verified=True, primary=True)
    respuesta = client.post(destino.geturl(), {"login": usuario.correo, "password": CLAVE})
    assert respuesta.url == url


@pytest.mark.parametrize("estado", [None, EstadoSolicitud.PENDIENTE, EstadoSolicitud.RECHAZADA])
def test_consumidor_revisa_su_solicitud_o_inicia_una(client, crear_usuario, ficha, estado):
    _, url = ficha
    usuario = crear_usuario(rol=Rol.CONSUMIDOR)
    if estado is not None:
        SolicitudMayorista.objects.create(
            usuario=usuario,
            rut="76086428-5",
            razon_social="Empresa de prueba",
            region=Region.NUBLE,
            volumen_mensual=100,
            terminos_aceptados_en=timezone.now(),
            estado=estado,
            motivo="Actualiza los datos de contacto" if estado == EstadoSolicitud.RECHAZADA else "",
        )
    client.force_login(usuario)
    destino = client.get(url).context["url_mayorista"]
    assert destino == reverse("solicitud_mayorista")
    pagina = client.get(destino).content.decode()
    if estado == EstadoSolicitud.PENDIENTE:
        assert "Tu solicitud está en revisión" in pagina
    else:
        assert "Enviar solicitud" in pagina
    if estado == EstadoSolicitud.RECHAZADA:
        assert "Actualiza los datos de contacto" in pagina


@pytest.mark.parametrize("rol", Rol.values)
def test_solo_empresa_aprobada_ve_precios_y_su_precio_especial(
    client, crear_usuario, con_totp, empresa, ficha, rol
):
    producto, url = ficha
    PrecioCliente.objects.create(
        producto=producto,
        canal=CanalPrecio.EMPRESA,
        precio_neto=9700,
        vigente_desde=date(2026, 1, 1),
    )
    PrecioCliente.objects.create(
        producto=producto,
        cliente=empresa,
        canal=CanalPrecio.EMPRESA,
        precio_neto=8300,
        vigente_desde=date(2026, 1, 1),
    )
    usuario = crear_usuario(rol=rol, cliente=empresa if rol == Rol.CLIENTE_EMPRESA else None)
    if usuario.exige_segundo_factor:
        con_totp(usuario)
    client.force_login(usuario)
    pagina = client.get(url)
    assert "$8.300" not in pagina.content.decode()
    precios = client.get(reverse("portal:precios"))
    if rol == Rol.CLIENTE_EMPRESA:
        ancla = f"producto-{producto.slug}"
        assert pagina.context["url_mayorista"] == reverse("portal:precios", fragment=ancla)
        assert precios.status_code == 200
        assert f'id="{ancla}"' in precios.content.decode()
        assert "$8.300" in precios.content.decode()
        assert "$9.700" not in precios.content.decode()
    else:
        assert precios.status_code == 403
        assert "$8.300" not in precios.content.decode()
