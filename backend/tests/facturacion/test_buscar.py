"""Consulta de facturas emitidas de Finanzas."""

from datetime import date

import pytest
from django.urls import reverse

from apps.cuentas.models import Rol
from apps.facturacion.models import DocumentoTributario, EstadoDocumento, TipoDocumento
from tests.facturacion.test_impresion import dueno, entrega, factura  # noqa: F401

pytestmark = pytest.mark.django_db


def test_finanzas_busca_facturas_por_folio_cliente_y_fecha(
    client,
    crear_usuario,
    con_totp,
    factura,  # noqa: F811
):
    usuario = con_totp(crear_usuario(rol=Rol.FINANZAS))
    client.force_login(usuario)
    factura.fecha_emision = date(2026, 12, 4)
    factura.save(update_fields=["fecha_emision"])
    empresa = factura.despacho.pedido.cliente
    agrupada = DocumentoTributario.objects.create(
        cliente=empresa,
        periodo=date(2026, 11, 1),
        tipo=TipoDocumento.FACTURA,
        estado=EstadoDocumento.EMITIDO,
        folio=8000,
        neto=5000,
        iva=950,
        total=5950,
        detalle={},
        ambiente="falso",
        fecha_emision=date(2026, 12, 7),
        siguiente_envio=factura.siguiente_envio,
    )
    pendiente = DocumentoTributario.objects.create(
        cliente=empresa,
        periodo=date(2026, 10, 1),
        tipo=TipoDocumento.FACTURA,
        estado=EstadoDocumento.PENDIENTE,
        neto=5000,
        iva=950,
        total=5950,
        detalle={},
        ambiente="falso",
        fecha_emision=date(2026, 12, 4),
        siguiente_envio=factura.siguiente_envio,
    )
    ruta = reverse("buscar_facturas")

    def resultados(**filtros):
        respuesta = client.get(ruta, filtros)
        assert respuesta.status_code == 200
        return [item.pk for item in respuesta.context["pagina"]]

    assert resultados(mes="2026-12", cliente=empresa.rut) == [agrupada.pk, factura.pk]
    assert resultados(folio=factura.folio, cliente=empresa.razon_social) == [factura.pk]
    assert resultados(desde="2026-12-04", hasta="2026-12-04") == [factura.pk]
    assert resultados(mes="2026-11") == []
    assert pendiente.pk not in resultados()
    vista = client.get(ruta, {"folio": agrupada.folio})
    assert reverse("imprimir_documento", args=[agrupada.pk]) in vista.content.decode()
    assert "Período 11-2026" in vista.content.decode()
    invalida = client.get(ruta, {"desde": "2026-12-07", "hasta": "2026-12-04"})
    assert "hasta" in invalida.context["formulario"].errors
    assert not invalida.context["pagina"].object_list


def test_comercial_no_puede_consultar_facturas(client, crear_usuario):
    client.force_login(crear_usuario(rol=Rol.JEFE_COMERCIAL))
    assert client.get(reverse("buscar_facturas")).status_code == 403
