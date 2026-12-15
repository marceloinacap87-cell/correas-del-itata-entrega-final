import pytest
from django.urls import reverse
from django.utils import timezone

from apps.cuentas.models import Rol
from apps.facturacion.models import DocumentoTributario, EstadoDocumento, TipoDocumento
from apps.ventas.models import Cliente, TipoCliente

pytestmark = pytest.mark.django_db


def test_portal_solo_muestra_facturas_emitidas_de_la_empresa(client, crear_usuario, empresa):
    otra = Cliente.objects.create(
        codigo="CL-OTRA", razon_social="Otra empresa", tipo=TipoCliente.EMPRESA
    )
    ahora = timezone.now()
    hoy = timezone.localdate()
    datos = {
        "periodo": hoy.replace(day=1),
        "fecha_emision": hoy,
        "siguiente_envio": ahora,
        "tipo": TipoDocumento.FACTURA,
        "neto": 1000,
        "iva": 190,
        "total": 1190,
        "detalle": {"interno": "detalle-interno"},
        "ambiente": "falso",
    }
    DocumentoTributario.objects.create(
        **datos, cliente=empresa, estado=EstadoDocumento.EMITIDO, folio=72341
    )
    DocumentoTributario.objects.create(
        **datos, cliente=otra, estado=EstadoDocumento.EMITIDO, folio=72342
    )
    DocumentoTributario.objects.create(
        **datos, cliente=empresa, estado=EstadoDocumento.PENDIENTE, folio=72343
    )

    url = reverse("portal:facturas")
    assert client.get(url).status_code == 302
    comprador = crear_usuario(rol=Rol.CLIENTE_EMPRESA, cliente=empresa)
    client.force_login(comprador)
    respuesta = client.get(url, {"cliente": otra.pk})
    assert respuesta.status_code == 200
    contenido = respuesta.content.decode()
    assert "72341" in contenido
    assert "72342" not in contenido
    assert "72343" not in contenido
    assert "detalle-interno" not in contenido
    assert "no-store" in respuesta["Cache-Control"]
    client.force_login(crear_usuario(rol=Rol.CONSUMIDOR))
    assert client.get(url).status_code == 403
