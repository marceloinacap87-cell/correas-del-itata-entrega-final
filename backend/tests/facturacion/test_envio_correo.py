"""Envío de documentos tributarios por correo y su consulta desde el portal (04-12-2026)."""

import re
from uuid import uuid4

import pytest
from django.conf import settings as ajustes
from django.core import mail
from django.urls import reverse

from apps.cuentas.models import Bitacora, Rol
from apps.facturacion import envio
from apps.facturacion.impresion import representar
from apps.facturacion.models import TipoDocumento
from apps.produccion.etiquetas import generar_pdf
from apps.ventas.models import Cliente, TipoCliente
from tests.facturacion.test_documentos import dueno, entrega  # noqa: F401
from tests.facturacion.test_impresion import factura  # noqa: F401

pytestmark = pytest.mark.django_db


@pytest.fixture
def pdf_falso(monkeypatch):
    monkeypatch.setattr(envio, "generar_pdf", lambda html, estilos=None: b"%PDF-falso")


def _texto(html: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", html))


def test_envia_la_factura_con_pdf_y_queda_en_bitacora(client, dueno, factura, pdf_falso):  # noqa: F811
    cliente = factura.despacho.pedido.cliente
    cliente.correo_contacto = "compras@agroferreteria.cl"
    cliente.save()
    client.force_login(dueno)
    pagina = client.get(reverse("imprimir_documento", args=[factura.pk])).content.decode()
    assert "Enviar por correo" in pagina and "compras@agroferreteria.cl" in pagina

    url = reverse("enviar_documento_correo", args=[factura.pk])
    clave = uuid4()
    respuesta = client.post(url, {"clave": clave})
    assert respuesta.status_code == 302
    assert respuesta["Location"] == reverse("imprimir_documento", args=[factura.pk])
    assert len(mail.outbox) == 1
    correo = mail.outbox[0]
    assert correo.to == ["compras@agroferreteria.cl"]
    assert f"N.º {factura.folio}" in correo.subject
    assert f"{ajustes.RAZON_SOCIAL}, emitida el" in correo.body
    assert "por un total de $2.381." in correo.body
    assert correo.attachments == [
        (f"Factura_{factura.folio}.pdf", b"%PDF-falso", "application/pdf")
    ]
    registro = Bitacora.objects.get(accion=envio.ACCION)
    assert registro.entidad_id == factura.pk and registro.usuario == dueno
    assert "compras@" not in registro.motivo

    # Doble clic: la misma clave no manda un segundo correo.
    client.post(url, {"clave": clave})
    assert len(mail.outbox) == 1
    # Un envío nuevo (otra clave) sí se manda, y la página muestra el último envío.
    client.post(url, {"clave": uuid4(), "volver": "documentos"})
    assert len(mail.outbox) == 2
    pagina = client.get(reverse("imprimir_documento", args=[factura.pk])).content.decode()
    assert "Último envío" in pagina


def test_desde_la_lista_de_documentos_vuelve_a_la_lista(client, dueno, factura, pdf_falso):  # noqa: F811
    cliente = factura.despacho.pedido.cliente
    cliente.correo_contacto = "compras@agroferreteria.cl"
    cliente.save()
    client.force_login(dueno)
    lista = reverse("ventas:documentos", args=[factura.despacho.pedido.numero])
    assert "por correo al cliente" in client.get(lista).content.decode()
    respuesta = client.post(
        reverse("enviar_documento_correo", args=[factura.pk]),
        {"clave": uuid4(), "volver": "documentos"},
    )
    assert respuesta["Location"] == lista
    assert len(mail.outbox) == 1


def test_sin_correo_del_cliente_no_envia(client, dueno, factura, pdf_falso):  # noqa: F811
    client.force_login(dueno)
    pagina = client.get(reverse("imprimir_documento", args=[factura.pk])).content.decode()
    assert "no tiene un correo de contacto" in pagina
    client.post(reverse("enviar_documento_correo", args=[factura.pk]), {"clave": uuid4()})
    assert mail.outbox == []
    assert not Bitacora.objects.filter(accion=envio.ACCION).exists()


def test_prefiere_al_comprador_del_portal_y_redirige_cuentas_test(
    client,
    dueno,  # noqa: F811
    factura,  # noqa: F811
    crear_usuario,
    settings,
    pdf_falso,
):
    pedido = factura.despacho.pedido
    comprador = crear_usuario(
        rol=Rol.CLIENTE_EMPRESA, cliente=pedido.cliente, correo="compras@empresa.test"
    )
    pedido.creado_por = comprador
    pedido.save(update_fields=["creado_por"])
    pedido.cliente.correo_contacto = "otro@agroferreteria.cl"
    pedido.cliente.save()
    settings.DEFENSA_DESTINATARIOS_CORREO = ["revision@talabarteriachillan.cl"]
    client.force_login(dueno)
    client.post(reverse("enviar_documento_correo", args=[factura.pk]), {"clave": uuid4()})
    assert mail.outbox[0].to == ["revision@talabarteriachillan.cl"]
    # El cliente tiene cuenta en el portal: el correo trae el enlace para verla allí.
    assert reverse("portal:factura", args=[factura.pk]) in mail.outbox[0].body


def test_solo_quien_gestiona_documentos_puede_enviar(client, factura, crear_usuario):  # noqa: F811
    url = reverse("enviar_documento_correo", args=[factura.pk])
    assert client.post(url, {"clave": uuid4()}).status_code == 302  # sin sesión: al ingreso
    comprador = crear_usuario(rol=Rol.CLIENTE_EMPRESA, cliente=factura.despacho.pedido.cliente)
    client.force_login(comprador)
    assert client.post(url, {"clave": uuid4()}).status_code == 403
    assert client.get(url).status_code == 405
    assert mail.outbox == []


def test_el_cliente_ve_e_imprime_sus_facturas_en_el_portal(client, factura, crear_usuario):  # noqa: F811
    cliente = factura.despacho.pedido.cliente
    comprador = crear_usuario(rol=Rol.CLIENTE_EMPRESA, cliente=cliente)
    client.force_login(comprador)
    lista = client.get(reverse("portal:facturas")).content.decode()
    detalle = reverse("portal:factura", args=[factura.pk])
    assert detalle in lista and f"Pedido N.º {factura.despacho.pedido.numero}" in _texto(lista)
    assert 'target="_blank"' in lista

    respuesta = client.get(detalle)
    assert respuesta.status_code == 200
    assert "no-store" in respuesta["Cache-Control"]
    html = respuesta.content.decode()
    assert f"N.º {factura.folio}" in _texto(html)
    assert "data-imprimir" in html and "Volver a mis facturas" in html
    # El cliente no ve el botón de envío ni enlaces internos del negocio.
    assert "enviar_documento" not in html and "Enviar por correo" not in html
    assert reverse("ventas:documentos", args=[factura.despacho.pedido.numero]) not in html


def test_otra_empresa_no_ve_la_factura(client, factura, crear_usuario):  # noqa: F811
    otra = Cliente.objects.create(razon_social="Otra empresa", tipo=TipoCliente.EMPRESA)
    client.force_login(crear_usuario(rol=Rol.CLIENTE_EMPRESA, cliente=otra))
    assert client.get(reverse("portal:factura", args=[factura.pk])).status_code == 404
    assert (
        reverse("portal:factura", args=[factura.pk])
        not in client.get(reverse("portal:facturas")).content.decode()
    )
    client.force_login(crear_usuario(rol=Rol.CONSUMIDOR))
    assert client.get(reverse("portal:factura", args=[factura.pk])).status_code == 403


def test_la_guia_de_despacho_no_aparece_en_el_portal(factura):  # noqa: F811
    assert TipoDocumento.GUIA not in envio.TIPOS_PARA_CLIENTE
    assert list(envio.documentos_del_cliente(factura.despacho.pedido.cliente_id)) == [factura]


def test_pdf_real_de_la_factura(factura):  # noqa: F811
    from django.template.loader import render_to_string

    html = render_to_string(
        "facturacion/imprimir_pdf.html", {"documento": factura, "factura": representar(factura)}
    )
    pdf = generar_pdf(html, estilos=envio.ESTILOS_PDF)
    if pdf is None:
        pytest.skip("WeasyPrint no está disponible en este equipo (sin Pango).")
    assert pdf.startswith(b"%PDF")
