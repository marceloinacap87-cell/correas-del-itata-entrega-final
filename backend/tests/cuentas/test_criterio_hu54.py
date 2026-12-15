"""Criterio de HU-54: operarios y clientes no ven costos ni márgenes.

Recorre todas las pantallas internas con precios, costos, stock o datos de otros clientes y
verifica que cada rol externo las tiene cerradas. Al agregar una pantalla con costos o márgenes,
hay que sumarla a PANTALLAS_INTERNAS.
"""

import re
import uuid

import pytest
from django.urls import reverse

from apps.catalogo.models import PrecioCliente
from apps.cuentas.models import Rol
from apps.ventas.models import Canal
from apps.ventas.services import LineaSolicitada, registrar_pedido

pytestmark = pytest.mark.django_db

ROLES_EXTERNOS = [Rol.OPERARIO, Rol.CLIENTE_EMPRESA, Rol.CONSUMIDOR]


@pytest.fixture
def pantallas_internas(jefe_comercial, empresa, variante):
    """URL de cada pantalla con información de costos, precios o stock."""
    pedido = registrar_pedido(
        usuario=jefe_comercial,
        cliente=empresa,
        canal=Canal.TELEFONO,
        lineas=[LineaSolicitada(variante, 50)],
        clave_operacion=uuid.uuid4(),
    ).pedido
    precio = PrecioCliente.objects.first()
    return [
        reverse("ventas:bandeja"),
        reverse("ventas:nuevo"),
        reverse("ventas:detalle", args=[pedido.numero]),  # precios, totales y materiales
        reverse("catalogo:precios"),
        reverse("catalogo:nuevo"),
        reverse("catalogo:anular", args=[precio.pk]),
        reverse("materiales:lista"),  # stock
        reverse("materiales:variante", args=[variante.pk]),
        reverse("materiales:nueva_version", args=[variante.pk]),
        reverse("usuarios:lista"),
    ]


@pytest.mark.parametrize("rol", ROLES_EXTERNOS)
def test_roles_externos_no_entran_a_ninguna_pantalla_de_costos(
    client, crear_usuario, empresa, pantallas_internas, rol
):
    usuario = crear_usuario(rol=rol, **({"cliente": empresa} if rol == Rol.CLIENTE_EMPRESA else {}))
    client.force_login(usuario)
    abiertas = [url for url in pantallas_internas if client.get(url).status_code != 403]
    assert abiertas == []


@pytest.mark.parametrize("rol", ROLES_EXTERNOS)
def test_roles_externos_sin_permiso_de_costos(crear_usuario, rol):
    usuario = crear_usuario(rol=rol)
    assert not usuario.has_perm("cuentas.ver_costos")
    assert not usuario.has_perm("catalogo.ver_precios")
    assert not usuario.has_perm("catalogo.ver_materiales")


def test_el_portal_del_cliente_no_muestra_montos(
    client, crear_usuario, jefe_comercial, empresa, variante
):
    """El cliente ve sus pedidos, pero sin precios, totales ni costos internos."""
    pedido = registrar_pedido(
        usuario=jefe_comercial,
        cliente=empresa,
        canal=Canal.TELEFONO,
        lineas=[LineaSolicitada(variante, 50)],
        clave_operacion=uuid.uuid4(),
    ).pedido
    client.force_login(crear_usuario(rol=Rol.CLIENTE_EMPRESA, cliente=empresa))
    for url in (
        reverse("portal:mis_pedidos"),
        reverse("portal:solicitud", args=[pedido.numero]),
        reverse("portal:solicitar"),
    ):
        contenido = client.get(url).content.decode()
        principal = contenido[contenido.index("<main") : contenido.index("</main>")]
        assert not re.search(r"\$\s?\d", principal), url
        assert "precio" not in principal.lower(), url
        assert "costo" not in principal.lower(), url
        assert "margen" not in principal.lower(), url


def test_el_inicio_del_operario_no_ofrece_secciones_internas(client, crear_usuario):
    client.force_login(crear_usuario(rol=Rol.OPERARIO))
    contenido = client.get(reverse("inicio")).content.decode()
    for nombre in ("ventas:bandeja", "catalogo:precios", "materiales:lista", "usuarios:lista"):
        assert f'href="{reverse(nombre)}"' not in contenido
