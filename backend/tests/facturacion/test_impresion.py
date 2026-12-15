"""D-77: representación impresa de documentos tributarios emitidos."""

import re
from uuid import uuid4

import pytest
from django.urls import reverse

from apps.cuentas.models import Rol
from apps.facturacion.documentos import solicitar_documento
from apps.facturacion.models import DocumentoTributario, EstadoDocumento, TipoDocumento
from tests.facturacion.test_documentos import dueno, entrega  # noqa: F401

pytestmark = pytest.mark.django_db


@pytest.fixture
def factura(client, dueno, entrega, django_capture_on_commit_callbacks):  # noqa: F811
    with django_capture_on_commit_callbacks(execute=True):
        documento = solicitar_documento(
            dueno, entrega.pedido.numero, despacho_id=entrega.pk, clave=uuid4()
        )
    documento.refresh_from_db()
    assert documento.estado == EstadoDocumento.EMITIDO and documento.folio
    return documento


def _texto(html: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", html))


def test_factura_se_ve_como_documento_con_datos_del_dte(client, dueno, factura, settings):  # noqa: F811
    settings.OPENFACTURA_EMISOR = {
        "RUTEmisor": "76000000-0",
        "RznSoc": "Correas del Itata SpA",
        "GiroEmis": "Fabricación de artículos de talabartería",
        "SucursalSII": "Chillán",
    }
    client.force_login(dueno)
    respuesta = client.get(reverse("imprimir_documento", args=[factura.pk]))
    assert respuesta.status_code == 200
    html = respuesta.content.decode()
    texto = _texto(html)
    assert "FACTURA ELECTRÓNICA" in texto
    assert f"N.º {factura.folio}" in texto
    assert "R.U.T.: 76000000-0" in texto
    assert "S.I.I. – CHILLÁN" in texto
    receptor = factura.detalle["dte"]["Encabezado"]["Receptor"]
    assert receptor["RznSocRecep"] in texto and receptor["RUTRecep"] in texto
    assert "Calle Uno 123" in texto
    # Montos del documento emitido, no recalculados: neto 2.001, IVA 380, total 2.381.
    assert "$2.001" in texto and "$380" in texto and "$2.381" in texto
    assert "data-imprimir" in html
    assert "imul" not in texto.lower()  # no dice «simulado» ni «simulación»
    assert "Sin validez tributaria" in texto


def test_sin_emisor_configurado_usa_la_razon_social_del_sitio(client, dueno, factura, settings):  # noqa: F811
    settings.OPENFACTURA_EMISOR = {}
    client.force_login(dueno)
    texto = _texto(client.get(reverse("imprimir_documento", args=[factura.pk])).content.decode())
    assert settings.RAZON_SOCIAL.upper() in texto.upper()
    # Sin RUT configurado no se inventa uno: el recuadro solo muestra tipo y folio.
    assert "R.U.T.: " not in texto


def test_nota_de_credito_muestra_su_referencia(
    client,
    dueno,  # noqa: F811
    entrega,  # noqa: F811
    factura,
    django_capture_on_commit_callbacks,
):
    with django_capture_on_commit_callbacks(execute=True):
        nota = solicitar_documento(
            dueno,
            entrega.pedido.numero,
            despacho_id=entrega.pk,
            clave=uuid4(),
            tipo=TipoDocumento.CREDITO,
            original_id=factura.pk,
            monto=1000,
            motivo="Devolución parcial",
        )
    client.force_login(dueno)
    texto = _texto(client.get(reverse("imprimir_documento", args=[nota.pk])).content.decode())
    assert "NOTA DE CRÉDITO ELECTRÓNICA" in texto
    assert f"Factura N.º {factura.folio}" in texto
    assert "Devolución parcial" in texto and "Corrige montos" in texto


def test_documentos_del_pedido_enlazan_a_la_impresion(client, dueno, factura):  # noqa: F811
    client.force_login(dueno)
    html = client.get(reverse("ventas:documentos", args=[factura.despacho.pedido.numero])).content
    assert reverse("imprimir_documento", args=[factura.pk]) in html.decode()


def test_documento_sin_folio_no_se_imprime(client, dueno, factura):  # noqa: F811
    DocumentoTributario.objects.filter(pk=factura.pk).update(
        estado=EstadoDocumento.PENDIENTE, folio=None
    )
    client.force_login(dueno)
    assert client.get(reverse("imprimir_documento", args=[factura.pk])).status_code == 404


@pytest.mark.parametrize("rol", [Rol.OPERARIO, Rol.JEFE_BODEGA, Rol.JEFE_COMERCIAL])
def test_otros_roles_no_pueden_ver_la_factura(client, crear_usuario, con_totp, factura, rol):
    client.force_login(con_totp(crear_usuario(rol=rol)))
    assert client.get(reverse("imprimir_documento", args=[factura.pk])).status_code == 403


def test_finanzas_puede_ver_la_factura(client, crear_usuario, con_totp, factura):
    client.force_login(con_totp(crear_usuario(rol=Rol.FINANZAS)))
    assert client.get(reverse("imprimir_documento", args=[factura.pk])).status_code == 200


def test_sin_sesion_redirige_al_ingreso(client, factura):
    respuesta = client.get(reverse("imprimir_documento", args=[factura.pk]))
    assert respuesta.status_code == 302


def test_solo_acepta_get(client, dueno, factura):  # noqa: F811
    client.force_login(dueno)
    assert client.post(reverse("imprimir_documento", args=[factura.pk])).status_code == 405
