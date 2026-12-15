"""Vistas de la bandeja, el registro y el detalle de pedidos (HU-01)."""

import uuid

import pytest
from django.db import connection
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from django.utils import timezone

from apps.cuentas.models import Rol
from apps.facturacion.models import MedioPago, Pago
from apps.tienda.models import EncargoTienda
from apps.ventas.models import Canal, EstadoPedido, Pedido
from apps.ventas.services import LineaSolicitada, registrar_pedido

pytestmark = pytest.mark.django_db


@pytest.fixture
def cliente_web(client, jefe_comercial, con_totp):
    """Cliente de pruebas con la sesión de administración y TOTP activo."""
    client.force_login(con_totp(jefe_comercial))
    return client


def _datos(cliente, variante, cantidad="50", clave=None, canal=Canal.TELEFONO, **lineas):
    """Datos POST del pedido: cabecera, control del conjunto y una línea.

    `lineas` agrega o cambia campos del conjunto.
    """
    datos = {
        "cliente": cliente.pk,
        "canal": canal,
        "fecha_solicitada": "2026-11-30",
        "clave_operacion": str(clave or uuid.uuid4()),
        "lineas-TOTAL_FORMS": "4",
        "lineas-INITIAL_FORMS": "0",
        "lineas-MIN_NUM_FORMS": "0",
        "lineas-MAX_NUM_FORMS": "30",
        "lineas-0-variante": str(variante.pk),
        "lineas-0-cantidad": cantidad,
        "lineas-0-precio_neto": "",
    }
    datos.update(lineas)
    return datos


def _pedido(usuario, cliente, variante, canal=Canal.PRESENCIAL):
    """Registra un pedido de 50 correas por el servicio."""
    return registrar_pedido(
        usuario=usuario,
        cliente=cliente,
        canal=canal,
        lineas=[LineaSolicitada(variante, 50)],
        clave_operacion=uuid.uuid4(),
    ).pedido


def test_anonimo_va_al_ingreso(client):
    for nombre in ("ventas:bandeja", "ventas:nuevo"):
        respuesta = client.get(reverse(nombre))
        assert respuesta.status_code == 302
        assert reverse("account_login") in respuesta["Location"]


@pytest.mark.parametrize("rol", [Rol.OPERARIO, Rol.CLIENTE_EMPRESA, Rol.CONSUMIDOR])
def test_roles_externos_no_entran_a_la_bandeja(client, crear_usuario, rol):
    client.force_login(crear_usuario(rol=rol))
    assert client.get(reverse("ventas:bandeja")).status_code == 403
    assert client.get(reverse("ventas:nuevo")).status_code == 403
    assert client.get(reverse("ventas:detalle", args=[1])).status_code == 403


def test_formulario_de_registro_se_muestra(cliente_web, variante):
    respuesta = cliente_web.get(reverse("ventas:nuevo"))
    assert respuesta.status_code == 200
    contenido = respuesta.content.decode()
    assert 'name="lineas-TOTAL_FORMS"' in contenido
    assert 'name="clave_operacion"' in contenido
    assert "C4-L 4 cm lisa" in contenido  # grupo de variantes


def test_registrar_por_formulario_redirige_al_detalle(cliente_web, empresa, variante):
    respuesta = cliente_web.post(reverse("ventas:nuevo"), _datos(empresa, variante), follow=True)
    pedido = Pedido.objects.get()
    assert respuesta.redirect_chain[-1][0] == reverse("ventas:detalle", args=[pedido.numero])
    contenido = respuesta.content.decode()
    assert f"Pedido N° {pedido.numero} registrado" in contenido
    assert pedido.canal == Canal.TELEFONO
    assert pedido.lineas.get().cantidad == 50


def test_hu05_abono_por_formulario_se_ve_en_el_detalle(cliente_web, consumidor, variante):
    datos = _datos(consumidor, variante, cantidad="1", monto_abono="7500")
    respuesta = cliente_web.post(reverse("ventas:nuevo"), datos, follow=True)
    pedido = Pedido.objects.get(cliente=consumidor)
    assert pedido.pagos.get().monto == 7500
    contenido = respuesta.content.decode()
    assert "Lote de consumidores" in contenido
    assert "Pago por transferencia" in contenido


def test_doble_envio_del_formulario_no_duplica(cliente_web, empresa, variante):
    datos = _datos(empresa, variante)
    cliente_web.post(reverse("ventas:nuevo"), datos)
    respuesta = cliente_web.post(reverse("ventas:nuevo"), datos, follow=True)
    assert Pedido.objects.count() == 1
    assert "ya estaba registrado" in respuesta.content.decode()


def test_minimo_de_empresa_se_explica_en_el_formulario(cliente_web, empresa, variante):
    respuesta = cliente_web.post(reverse("ventas:nuevo"), _datos(empresa, variante, "10"))
    assert respuesta.status_code == 200
    assert "mínimo para empresas" in respuesta.content.decode()
    assert not Pedido.objects.exists()


def test_linea_sin_cantidad_o_sin_producto_marca_el_error(cliente_web, empresa, variante):
    datos = _datos(empresa, variante, "", **{"lineas-1-cantidad": "20"})
    respuesta = cliente_web.post(reverse("ventas:nuevo"), datos)
    contenido = respuesta.content.decode()
    assert "Indica la cantidad de correas." in contenido
    assert "Elige el producto de esta línea." in contenido
    assert not Pedido.objects.exists()


def test_sin_lineas_no_guarda(cliente_web, empresa, variante):
    datos = _datos(empresa, variante, **{"lineas-0-variante": "", "lineas-0-cantidad": ""})
    respuesta = cliente_web.post(reverse("ventas:nuevo"), datos)
    assert "al menos una línea" in respuesta.content.decode()


def test_bandeja_muestra_pedidos_de_todos_los_canales(
    cliente_web, jefe_comercial, empresa, variante
):
    """CA-01: un pedido presencial y otro del portal aparecen en la misma lista."""
    presencial = _pedido(jefe_comercial, empresa, variante, Canal.PRESENCIAL)
    portal = _pedido(jefe_comercial, empresa, variante, Canal.PORTAL)
    respuesta = cliente_web.get(reverse("ventas:bandeja"))
    assert respuesta.status_code == 200
    assert list(respuesta.context["pedidos"]) == [portal, presencial]
    assert respuesta.context["pedidos"][0].total_correas == 50
    assert respuesta.context["puede_registrar"] is True


def test_bandeja_filtra_por_canal_estado_y_busqueda(cliente_web, jefe_comercial, empresa, variante):
    presencial = _pedido(jefe_comercial, empresa, variante, Canal.PRESENCIAL)
    portal = _pedido(jefe_comercial, empresa, variante, Canal.PORTAL)
    url = reverse("ventas:bandeja")
    assert list(cliente_web.get(url, {"canal": "portal"}).context["pedidos"]) == [portal]
    por_numero = cliente_web.get(url, {"buscar": str(presencial.numero)})
    assert list(por_numero.context["pedidos"]) == [presencial]
    por_cliente = cliente_web.get(url, {"buscar": "agroferre", "estado": "pendiente_revision"})
    assert len(por_cliente.context["pedidos"]) == 2
    assert not cliente_web.get(url, {"estado": "cancelado"}).context["pedidos"]


def test_detalle_muestra_lineas_y_totales(cliente_web, jefe_comercial, empresa, variante):
    pedido = _pedido(jefe_comercial, empresa, variante)
    respuesta = cliente_web.get(reverse("ventas:detalle", args=[pedido.numero]))
    assert respuesta.status_code == 200
    assert respuesta.context["total_correas"] == 50
    assert respuesta.context["total_neto"] == 500000
    assert respuesta.context["puede_ver_precios"] is True


def test_detalle_de_pedido_inexistente_da_404(cliente_web):
    assert cliente_web.get(reverse("ventas:detalle", args=[999])).status_code == 404


def test_navegacion_enlaza_a_la_bandeja(cliente_web):
    contenido = cliente_web.get(reverse("inicio")).content.decode()
    assert f'href="{reverse("ventas:bandeja")}"' in contenido


def test_montos_con_formato_chileno(cliente_web, jefe_comercial, empresa, variante):
    pedido = _pedido(jefe_comercial, empresa, variante)
    contenido = cliente_web.get(reverse("ventas:detalle", args=[pedido.numero])).content.decode()
    assert "$500.000" in contenido
    assert "$10.000" in contenido


def test_precio_manual_desde_el_formulario_exige_motivo(cliente_web, empresa, variante):
    datos = _datos(empresa, variante, **{"lineas-0-precio_neto": "9500"})
    respuesta = cliente_web.post(reverse("ventas:nuevo"), datos)
    assert "motivo del precio manual" in respuesta.content.decode()
    datos["motivo_precio"] = "Acuerdo comercial"
    cliente_web.post(reverse("ventas:nuevo"), datos)
    assert Pedido.objects.get().lineas.get().precio_neto == 9500


def _en_revision(pedido, estado=EstadoPedido.CANCELADO, revision=True):
    """Deja el pedido con un pago Webpay de la tienda marcado para conciliar."""
    pago = Pago.objects.create(pedido=pedido, medio=MedioPago.WEBPAY, monto=1000)
    EncargoTienda.objects.create(
        pago=pago,
        correo="ana@example.test",
        telefono="912345678",
        ambiente="integracion",
        vence_en=timezone.now(),
        requiere_revision=revision,
    )
    Pedido.objects.filter(pk=pedido.pk).update(estado=estado)
    return pedido


def test_bandeja_avisa_pagos_webpay_por_conciliar_y_filtra(
    cliente_web, jefe_comercial, empresa, variante
):
    normal = _pedido(jefe_comercial, empresa, variante)
    cancelado = _en_revision(_pedido(jefe_comercial, empresa, variante))
    pendiente = _en_revision(
        _pedido(jefe_comercial, empresa, variante), estado=EstadoPedido.PENDIENTE_PAGO
    )
    # Ya resuelto a mano (reactivado) o sin revisión: no cuentan.
    _en_revision(_pedido(jefe_comercial, empresa, variante), estado=EstadoPedido.CONFIRMADO)
    _en_revision(_pedido(jefe_comercial, empresa, variante), revision=False)
    url = reverse("ventas:bandeja")

    respuesta = cliente_web.get(url)
    contenido = respuesta.content.decode()
    assert respuesta.context["por_conciliar"] == 2
    assert "2 pagos de Webpay por conciliar" in contenido
    assert f'href="{url}?conciliar=1"' in contenido
    assert normal in list(respuesta.context["pedidos"])

    filtrada = cliente_web.get(url, {"conciliar": "1"})
    assert list(filtrada.context["pedidos"]) == [pendiente, cancelado]
    assert filtrada.context["pedidos"][0].total_correas == 50  # Sin duplicar por el filtro.
    assert "Ver todos los pedidos" in filtrada.content.decode()
    # Se combina con los demás filtros (la paginación los conserva: tests/test_paginacion.py).
    combinada = cliente_web.get(url, {"conciliar": "1", "estado": "cancelado", "pagina": "1"})
    assert list(combinada.context["pedidos"]) == [cancelado]


def test_bandeja_sin_pagos_por_conciliar_no_muestra_aviso(
    cliente_web, jefe_comercial, empresa, variante
):
    _pedido(jefe_comercial, empresa, variante)
    respuesta = cliente_web.get(reverse("ventas:bandeja"))
    assert respuesta.context["por_conciliar"] == 0
    assert "por conciliar" not in respuesta.content.decode()


def test_aviso_de_conciliacion_sin_consultas_n_mas_1(
    cliente_web, jefe_comercial, empresa, variante
):
    url = reverse("ventas:bandeja")
    _en_revision(_pedido(jefe_comercial, empresa, variante))
    with CaptureQueriesContext(connection) as una:
        cliente_web.get(url, {"conciliar": "1"})
    for _ in range(3):
        _en_revision(_pedido(jefe_comercial, empresa, variante))
    with CaptureQueriesContext(connection) as varias:
        respuesta = cliente_web.get(url, {"conciliar": "1"})
    assert respuesta.context["por_conciliar"] == 4
    assert len(varias) == len(una)


@pytest.mark.parametrize("rol", [Rol.OPERARIO, Rol.CLIENTE_EMPRESA, Rol.CONSUMIDOR])
def test_roles_externos_no_ven_pagos_por_conciliar(
    client, crear_usuario, jefe_comercial, empresa, variante, rol
):
    pedido = _en_revision(_pedido(jefe_comercial, empresa, variante))
    usuario = crear_usuario(rol=rol)
    if rol == Rol.CLIENTE_EMPRESA:
        # Aunque el pedido sea suyo, la bandeja interna sigue cerrada.
        usuario.cliente = pedido.cliente
        usuario.save()
    client.force_login(usuario)
    respuesta = client.get(reverse("ventas:bandeja"), {"conciliar": "1"})
    assert respuesta.status_code == 403
    assert "por conciliar" not in respuesta.content.decode()
