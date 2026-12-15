"""Cierre manual de la revisión de un pago de Webpay (D-37): motivo, bitácora y permisos."""

import pytest
from django.core.exceptions import PermissionDenied, ValidationError
from django.urls import reverse

from apps.cuentas.models import Bitacora, Rol
from apps.facturacion.models import EstadoPago
from apps.tienda.conciliacion import marcar_conciliado
from apps.tienda.models import EncargoTienda
from apps.ventas.models import EstadoPedido, Pedido
from tests.tienda.test_robustez_pago import _encargo

pytestmark = pytest.mark.django_db


@pytest.fixture
def en_revision(variante, material):
    """Encargo que la conciliación automática dejó en revisión, con su pedido cancelado."""
    _encargo(variante)
    encargo = EncargoTienda.objects.get()
    encargo.requiere_revision = True
    encargo.save(update_fields=["requiere_revision"])
    Pedido.objects.update(estado=EstadoPedido.CANCELADO)
    return encargo


@pytest.fixture
def dueno(crear_usuario, con_totp):
    return con_totp(crear_usuario(rol=Rol.DUENO))


def test_conciliar_saca_el_pago_del_aviso_y_queda_en_bitacora(client, dueno, en_revision):
    pedido = en_revision.pago.pedido
    client.force_login(dueno)
    bandeja = reverse("ventas:bandeja")
    detalle = reverse("ventas:detalle", args=[pedido.numero])
    assert "1 pago de Webpay por conciliar" in client.get(bandeja).content.decode()
    assert "Marcar conciliado" in client.get(detalle).content.decode()

    url = reverse("ventas:conciliar_webpay", args=[pedido.numero])
    assert client.get(url).status_code == 405
    respuesta = client.post(url, {"motivo": "Transbank muestra la transacción anulada"})
    assert respuesta.status_code == 302

    en_revision.refresh_from_db()
    assert en_revision.conciliado_en is not None and en_revision.conciliado_por == dueno
    assert en_revision.conciliacion_motivo == "Transbank muestra la transacción anulada"
    registro = Bitacora.objects.get(accion="conciliar_pago_webpay")
    assert registro.usuario == dueno and registro.entidad_id == en_revision.pago_id
    # No reactiva nada: el pedido sigue cancelado y el pago pendiente.
    pedido.refresh_from_db()
    assert pedido.estado == EstadoPedido.CANCELADO
    assert en_revision.pago.estado == EstadoPago.PENDIENTE

    assert "por conciliar" not in client.get(bandeja).content.decode()
    html = client.get(detalle).content.decode()
    assert "Marcar conciliado" not in html
    assert "Conciliado con Webpay el" in html and "transacción anulada" in html

    # Repetir no vuelve a registrar.
    marcar_conciliado(usuario=dueno, numero=pedido.numero, motivo="Otra vez")
    assert Bitacora.objects.filter(accion="conciliar_pago_webpay").count() == 1


def test_administracion_tambien_concilia(crear_usuario, con_totp, en_revision):
    administracion = con_totp(crear_usuario(rol=Rol.FINANZAS))
    encargo = marcar_conciliado(
        usuario=administracion, numero=en_revision.pago.pedido.numero, motivo="Verificado"
    )
    assert encargo.conciliado_por == administracion


def test_motivo_obligatorio_y_solo_pagos_en_revision(client, dueno, en_revision):
    numero = en_revision.pago.pedido.numero
    with pytest.raises(ValidationError, match="motivo"):
        marcar_conciliado(usuario=dueno, numero=numero, motivo="   ")
    with pytest.raises(ValidationError, match="motivo"):
        marcar_conciliado(usuario=dueno, numero=numero, motivo="x" * 201)
    client.force_login(dueno)
    client.post(reverse("ventas:conciliar_webpay", args=[numero]), {"motivo": ""})
    en_revision.refresh_from_db()
    assert en_revision.conciliado_en is None

    EncargoTienda.objects.update(requiere_revision=False)
    with pytest.raises(ValidationError, match="no tiene un pago de Webpay en revisión"):
        marcar_conciliado(usuario=dueno, numero=numero, motivo="Nada que conciliar")
    with pytest.raises(Pedido.DoesNotExist):
        marcar_conciliado(usuario=dueno, numero=987654, motivo="No existe")


@pytest.mark.parametrize("rol", [Rol.OPERARIO, Rol.CONSUMIDOR, Rol.CLIENTE_EMPRESA])
def test_roles_sin_permiso_no_concilian(
    client, crear_usuario, empresa, consumidor, en_revision, rol
):
    cliente = {Rol.CONSUMIDOR: consumidor, Rol.CLIENTE_EMPRESA: empresa}.get(rol)
    usuario = crear_usuario(rol=rol, cliente=cliente)
    client.force_login(usuario)
    numero = en_revision.pago.pedido.numero
    respuesta = client.post(reverse("ventas:conciliar_webpay", args=[numero]), {"motivo": "x"})
    assert respuesta.status_code == 403
    with pytest.raises(PermissionDenied):
        marcar_conciliado(usuario=usuario, numero=numero, motivo="x")
    en_revision.refresh_from_db()
    assert en_revision.conciliado_en is None
    assert not Bitacora.objects.filter(accion="conciliar_pago_webpay").exists()
