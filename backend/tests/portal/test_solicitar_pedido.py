"""HU-02: el cliente empresa solicita un pedido en el portal (CU-01, CA-01)."""

import uuid
from datetime import timedelta
from decimal import Decimal

import pytest
from django.core.exceptions import PermissionDenied, ValidationError
from django.urls import reverse
from django.utils import timezone

from apps.cuentas.models import Bitacora, Rol
from apps.ventas.models import Canal, Cliente, EstadoPedido, Pedido, TipoCliente
from apps.ventas.services import LineaSolicitada, registrar_pedido, solicitar_pedido_portal

pytestmark = pytest.mark.django_db


@pytest.fixture
def comprador(crear_usuario, empresa):
    """Usuario cliente empresa de CL-04."""
    return crear_usuario(rol=Rol.CLIENTE_EMPRESA, cliente=empresa, nombre="Pedro Soto")


def _solicitar(usuario, variante, cantidad=60, **extra):
    """Solicita por el servicio del portal; `extra` puede traer otras líneas o la clave."""
    return solicitar_pedido_portal(
        usuario=usuario,
        lineas=extra.pop("lineas", [LineaSolicitada(variante, cantidad)]),
        clave_operacion=extra.pop("clave", uuid.uuid4()),
        **extra,
    )


def test_solicitud_queda_pendiente_sin_fecha_confirmada(comprador, empresa, variante):
    manana = timezone.localdate() + timedelta(days=14)
    pedido = _solicitar(comprador, variante, fecha_solicitada=manana).pedido
    assert pedido.cliente == empresa
    assert pedido.canal == Canal.PORTAL
    assert pedido.estado == EstadoPedido.PENDIENTE_REVISION
    assert pedido.fecha_comprometida is None and pedido.fecha_sugerida is None
    assert pedido.fecha_solicitada == manana
    assert pedido.creado_por == comprador
    assert pedido.lineas.get().precio_neto == Decimal("10000.00")  # precio vigente empresa


def test_ca01_presencial_y_portal_reciben_numeros_distintos_en_la_misma_bandeja(
    jefe_comercial, comprador, empresa, variante
):
    presencial = registrar_pedido(
        usuario=jefe_comercial,
        cliente=empresa,
        canal=Canal.PRESENCIAL,
        lineas=[LineaSolicitada(variante, 50)],
        clave_operacion=uuid.uuid4(),
    ).pedido
    portal = _solicitar(comprador, variante).pedido
    assert portal.numero == presencial.numero + 1
    assert set(Pedido.objects.for_user(jefe_comercial)) == {presencial, portal}


def test_minimo_de_50_correas(comprador, variante):
    with pytest.raises(ValidationError, match="mínimo para empresas es de 50"):
        _solicitar(comprador, variante, cantidad=49)
    assert not Pedido.objects.exists()


def test_fecha_preferida_no_puede_ser_pasada(comprador, variante):
    ayer = timezone.localdate() - timedelta(days=1)
    with pytest.raises(ValidationError, match="anterior a hoy"):
        _solicitar(comprador, variante, fecha_solicitada=ayer)


def test_el_portal_no_acepta_precios(comprador, variante):
    with pytest.raises(PermissionDenied, match="no acepta precios"):
        _solicitar(comprador, variante, lineas=[LineaSolicitada(variante, 60, Decimal("1"))])
    assert not Pedido.objects.exists()


@pytest.mark.parametrize("rol", [Rol.DUENO, Rol.ADMINISTRACION, Rol.OPERARIO, Rol.CONSUMIDOR])
def test_solo_el_cliente_empresa_solicita_en_el_portal(crear_usuario, variante, rol):
    with pytest.raises(PermissionDenied):
        _solicitar(crear_usuario(rol=rol), variante)


def test_cliente_empresa_vinculado_a_un_consumidor_no_solicita(crear_usuario, variante):
    persona = Cliente.objects.create(razon_social="Ana", tipo=TipoCliente.CONSUMIDOR)
    usuario = crear_usuario(rol=Rol.CLIENTE_EMPRESA, cliente=persona)
    with pytest.raises(PermissionDenied):
        _solicitar(usuario, variante)


def test_usuario_desactivado_no_solicita(comprador, variante):
    comprador.is_active = False
    comprador.save()
    with pytest.raises(PermissionDenied):
        _solicitar(comprador, variante)


def test_reintento_no_duplica(comprador, variante):
    clave = uuid.uuid4()
    primero = _solicitar(comprador, variante, clave=clave)
    segundo = _solicitar(comprador, variante, clave=clave)
    assert primero.creado and not segundo.creado
    assert Pedido.objects.count() == 1


def test_clave_de_otro_cliente_no_revela_su_pedido(crear_usuario, comprador, variante):
    otra = Cliente.objects.create(codigo="CL-09", razon_social="Agro", tipo=TipoCliente.EMPRESA)
    ajeno = crear_usuario(rol=Rol.CLIENTE_EMPRESA, cliente=otra)
    clave = uuid.uuid4()
    _solicitar(comprador, variante, clave=clave)
    with pytest.raises(ValidationError, match="ya se usó"):
        _solicitar(ajeno, variante, clave=clave)


def test_solicitud_queda_en_la_bitacora(comprador, variante):
    pedido = _solicitar(comprador, variante).pedido
    entrada = Bitacora.objects.get()
    assert (entrada.accion, entrada.entidad_id, entrada.usuario) == (
        "solicitar_pedido",
        pedido.pk,
        comprador,
    )
    assert "portal" in entrada.motivo


# --- Vistas


@pytest.fixture
def navegador(client, comprador):
    """Cliente de pruebas con la sesión del comprador."""
    client.force_login(comprador)
    return client


def test_anonimo_va_al_ingreso(client):
    respuesta = client.get(reverse("portal:solicitar"))
    assert respuesta.status_code == 302
    assert reverse("account_login") in respuesta["Location"]


@pytest.mark.parametrize("rol", [Rol.OPERARIO, Rol.CONSUMIDOR])
def test_roles_sin_portal_reciben_403(client, crear_usuario, rol):
    client.force_login(crear_usuario(rol=rol))
    assert client.get(reverse("portal:solicitar")).status_code == 403
    assert client.get(reverse("portal:solicitud", args=[1])).status_code == 403


def test_solicitud_de_otro_cliente_da_404(navegador, jefe_comercial, variante):
    otra = Cliente.objects.create(codigo="CL-09", razon_social="Agro", tipo=TipoCliente.EMPRESA)
    ajeno = registrar_pedido(
        usuario=jefe_comercial,
        cliente=otra,
        canal=Canal.TELEFONO,
        lineas=[LineaSolicitada(variante, 50)],
        clave_operacion=uuid.uuid4(),
    ).pedido
    assert navegador.get(reverse("portal:solicitud", args=[ajeno.numero])).status_code == 404


def test_cliente_no_entra_a_la_bandeja_interna(navegador):
    assert navegador.get(reverse("ventas:bandeja")).status_code == 403
    assert navegador.get(reverse("catalogo:precios")).status_code == 403


def test_bandeja_interna_muestra_la_solicitud_del_portal(
    client, con_totp, jefe_comercial, comprador, variante
):
    pedido = _solicitar(comprador, variante).pedido
    client.force_login(con_totp(jefe_comercial))
    respuesta = client.get(reverse("ventas:bandeja"), {"canal": "portal"})
    assert list(respuesta.context["pedidos"]) == [pedido]
