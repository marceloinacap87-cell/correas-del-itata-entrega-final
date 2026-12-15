"""Pruebas de HU-113: documentos operativos imprimibles, PDF, entregas parciales y permisos."""

from datetime import date
from decimal import Decimal
from unittest.mock import patch
from uuid import uuid4

import pytest
from django.urls import reverse
from django.utils import timezone

from apps.cuentas.models import Rol
from apps.facturacion.models import DocumentoTributario
from apps.planificacion.models import Estacion
from apps.produccion.models import EstadoProduccion, Lote, OrdenTrabajo
from apps.ventas.models import (
    Canal,
    Despacho,
    EstadoDespacho,
    EstadoPedido,
    LineaDespacho,
    LineaPedido,
    MedioDespacho,
    Pedido,
)

pytestmark = pytest.mark.django_db


def _escenario_con_entregas(dueno, empresa, variante):
    pedido = Pedido.objects.create(
        numero=950,
        cliente=empresa,
        canal=Canal.PRESENCIAL,
        estado=EstadoPedido.PARCIALMENTE_DESPACHADO,
        fecha_comprometida=date(2026, 11, 28),
    )
    linea = LineaPedido.objects.create(
        pedido=pedido, variante=variante, cantidad=100, precio_neto=Decimal("10000")
    )
    orden = OrdenTrabajo.objects.create(
        numero=950,
        pedido=pedido,
        estado=EstadoProduccion.EN_CURSO,
        creada_por=dueno,
        clave_operacion=uuid4(),
    )
    lote = Lote.objects.create(orden=orden, linea_pedido=linea, posicion=1, cantidad=100)
    d1 = Despacho.objects.create(
        pedido=pedido,
        fecha=date(2026, 11, 18),
        medio=MedioDespacho.COURIER,
        bultos=2,
        seguimiento="SEG-12345",
        estado=EstadoDespacho.ENTREGADO,
        resuelto_en=timezone.now(),
        clave_operacion=uuid4(),
        creado_por=dueno,
    )
    LineaDespacho.objects.create(despacho=d1, lote=lote, cantidad=40)
    d2 = Despacho.objects.create(
        pedido=pedido,
        fecha=date(2026, 11, 20),
        medio=MedioDespacho.RETIRO,
        bultos=1,
        estado=EstadoDespacho.EN_TRANSITO,
        clave_operacion=uuid4(),
        creado_por=dueno,
    )
    LineaDespacho.objects.create(despacho=d2, lote=lote, cantidad=30)
    return pedido, d1, d2


def test_ficha_operativa_disponible_desde_confirmado_y_sin_importes(
    client, crear_usuario, empresa, variante
):
    dueno = crear_usuario(rol=Rol.DUENO)
    operario = crear_usuario(rol=Rol.OPERARIO)
    Estacion.objects.create(nombre="Corte", orden=1, activa=True, responsable=operario)
    pedido, _, _ = _escenario_con_entregas(dueno, empresa, variante)

    client.force_login(operario)
    resp = client.get(reverse("flujo:doc_ficha_trabajo", args=[pedido.numero]))
    assert resp.status_code == 200
    html = resp.content.decode()
    assert f"Pedido N° {pedido.numero}" in html
    assert empresa.razon_social in html
    assert "28-11-2026" in html
    assert str(variante) in html
    assert "100" in html
    assert "Corte" in html
    assert "10000" not in html
    assert "10.000" not in html
    assert "Sin validez tributaria" in html

    # Antes de confirmado redirige a la ficha con mensaje.
    pendiente = Pedido.objects.create(
        numero=951, cliente=empresa, canal=Canal.PRESENCIAL, estado=EstadoPedido.EVALUADO
    )
    jefe_prod = crear_usuario(rol=Rol.JEFE_PRODUCCION)
    client.force_login(jefe_prod)
    resp_no = client.get(reverse("flujo:doc_ficha_trabajo", args=[pendiente.numero]))
    assert resp_no.status_code == 302


def test_boleta_operativa_entregas_parciales_sin_dte_y_permiso_importes(
    client, crear_usuario, con_totp, empresa, variante
):
    dueno = crear_usuario(rol=Rol.DUENO)
    bodega = crear_usuario(rol=Rol.JEFE_BODEGA)
    finanzas = con_totp(crear_usuario(rol=Rol.FINANZAS))
    pedido, _, _ = _escenario_con_entregas(dueno, empresa, variante)

    with patch("apps.facturacion.openfactura.enviar") as mock_dte:
        # Bodega: ve cantidades, entrega confirmada (40) y saldo pendiente (60), SIN importes.
        client.force_login(bodega)
        resp_bodega = client.get(reverse("flujo:doc_boleta_operativa", args=[pedido.numero]))
        assert resp_bodega.status_code == 200
        html_bodega = resp_bodega.content.decode()
        assert "Sin validez tributaria" in html_bodega
        assert "40 de 100 correas" in html_bodega
        assert "60 correas" in html_bodega
        assert "Precio neto" not in html_bodega
        assert "476000" not in html_bodega

        # Finanzas: sí ve importes referenciales (40 x 10.000 = 400.000 neto).
        client.force_login(finanzas)
        resp_fin = client.get(reverse("flujo:doc_boleta_operativa", args=[pedido.numero]))
        assert resp_fin.status_code == 200
        html_fin = resp_fin.content.decode()
        assert "Precio neto" in html_fin
        assert "400000" in html_fin or "400.000" in html_fin

        # Nunca crea DTE ni llama al emisor.
        assert DocumentoTributario.objects.count() == 0
        mock_dte.assert_not_called()


def test_datos_envio_por_despacho_retiro_permisos_y_aislamiento_de_pedido(
    client, crear_usuario, con_totp, empresa, variante
):
    dueno = con_totp(crear_usuario(rol=Rol.DUENO))
    bodega = crear_usuario(rol=Rol.JEFE_BODEGA)
    finanzas = con_totp(crear_usuario(rol=Rol.FINANZAS))
    operario = crear_usuario(rol=Rol.OPERARIO)
    admin = con_totp(crear_usuario(rol=Rol.ADMINISTRACION))
    pedido, d_courier, d_retiro = _escenario_con_entregas(dueno, empresa, variante)
    otro_pedido = Pedido.objects.create(numero=952, cliente=empresa, canal=Canal.PRESENCIAL)

    # Bodega accede a envío courier (dirección del cliente) y a retiro (punto de retiro).
    client.force_login(bodega)
    r_courier = client.get(reverse("flujo:doc_datos_envio", args=[pedido.numero, d_courier.pk]))
    assert r_courier.status_code == 200
    html_c = r_courier.content.decode()
    assert empresa.razon_social in html_c
    assert empresa.direccion in html_c
    assert "SEG-12345" in html_c

    r_retiro = client.get(reverse("flujo:doc_datos_envio", args=[pedido.numero, d_retiro.pk]))
    assert r_retiro.status_code == 200
    assert "Punto de retiro" in r_retiro.content.decode()

    # Despacho de otro pedido devuelve 404.
    assert (
        client.get(
            reverse("flujo:doc_datos_envio", args=[otro_pedido.numero, d_courier.pk])
        ).status_code
        == 404
    )

    # Roles no autorizados reciben 403.
    for usuario_denegado in (finanzas, operario, admin):
        client.force_login(usuario_denegado)
        assert (
            client.get(
                reverse("flujo:doc_datos_envio", args=[pedido.numero, d_courier.pk])
            ).status_code
            == 403
        )


def test_descarga_pdf_y_fallback_si_falta_generador(
    client, crear_usuario, con_totp, empresa, variante
):
    dueno = con_totp(crear_usuario(rol=Rol.DUENO))
    pedido, d1, _ = _escenario_con_entregas(dueno, empresa, variante)
    client.force_login(dueno)

    for url in (
        reverse("flujo:doc_ficha_trabajo", args=[pedido.numero]),
        reverse("flujo:doc_boleta_operativa", args=[pedido.numero]),
        reverse("flujo:doc_datos_envio", args=[pedido.numero, d1.pk]),
    ):
        with patch("apps.flujo.views_documentos.generar_pdf", return_value=b"%PDF-1.4 demo"):
            resp_pdf = client.get(f"{url}?formato=pdf")
            assert resp_pdf.status_code == 200
            assert resp_pdf["Content-Type"] == "application/pdf"
            assert resp_pdf.content.startswith(b"%PDF-1.4")

        with patch("apps.flujo.views_documentos.generar_pdf", return_value=None):
            resp_fb = client.get(f"{url}?formato=pdf")
            assert resp_fb.status_code == 302
            assert resp_fb["Location"] == url
