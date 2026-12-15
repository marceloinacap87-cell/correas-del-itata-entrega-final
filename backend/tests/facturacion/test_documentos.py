import json
from datetime import timedelta
from decimal import Decimal
from uuid import uuid4

import httpx
import pytest
from django.core.exceptions import ValidationError
from django.urls import reverse
from django.utils import timezone

from apps.cuentas.models import Bitacora, Rol
from apps.facturacion.documentos import (
    conciliar_documento,
    reintentar_documento,
    solicitar_documento,
)
from apps.facturacion.models import DocumentoTributario, EstadoDocumento, TipoDocumento
from apps.facturacion.openfactura import URL_DESARROLLO
from apps.facturacion.tasks import enviar_documento
from apps.produccion.services import generar_orden
from apps.ventas.models import (
    Canal,
    Despacho,
    EstadoDespacho,
    EstadoPedido,
    LineaDespacho,
    LineaPedido,
    MedioDespacho,
    Pedido,
    ValidacionDespacho,
)

pytestmark = pytest.mark.django_db


@pytest.fixture
def dueno(crear_usuario, con_totp):
    return con_totp(crear_usuario(rol=Rol.DUENO))


def _entrega(dueno, cliente, variante, *, numero=123):
    pedido = Pedido.objects.create(
        numero=numero,
        cliente=cliente,
        creado_por=dueno,
        canal=Canal.PRESENCIAL,
        estado=EstadoPedido.CONFIRMADO,
    )
    LineaPedido.objects.create(pedido=pedido, variante=variante, cantidad=4, precio_neto="1000.25")
    orden = generar_orden(usuario=dueno, numero_pedido=numero, maximo=4, clave=uuid4())
    despacho = Despacho.objects.create(
        pedido=pedido,
        fecha=timezone.localdate(),
        medio=MedioDespacho.RETIRO,
        bultos=1,
        creado_por=dueno,
        estado=EstadoDespacho.ENTREGADO,
        validacion=ValidacionDespacho.RECEPCION,
        resuelto_en=timezone.now(),
        clave_operacion=uuid4(),
    )
    LineaDespacho.objects.create(despacho=despacho, lote=orden.lotes.get(), cantidad=2)
    return despacho


@pytest.fixture
def entrega(dueno, empresa, variante):
    empresa.rut = "10000013-K"
    empresa.giro = "Venta de accesorios"
    empresa.direccion = "Calle Uno 123"
    empresa.ciudad = "Chillán"
    empresa.save()
    return _entrega(dueno, empresa, variante)


def test_factura_por_entrega_y_notas_referenciadas(
    client, dueno, entrega, django_capture_on_commit_callbacks
):
    client.force_login(dueno)
    url = reverse("ventas:documentos", args=[entrega.pedido.numero])
    respuesta = client.get(url)
    assert "Entrega" in respuesta.content.decode()
    with django_capture_on_commit_callbacks(execute=True):
        client.post(url, {"accion": "solicitar", "clave": uuid4(), "despacho": entrega.pk})
    factura = DocumentoTributario.objects.get()
    assert factura.estado == EstadoDocumento.EMITIDO and factura.tipo == TipoDocumento.FACTURA
    assert (factura.neto, factura.iva, factura.total) == (2001, 380, 2381)
    assert (
        solicitar_documento(dueno, entrega.pedido.numero, despacho_id=entrega.pk, clave=uuid4())
        == factura
    )
    for tipo in (TipoDocumento.CREDITO, TipoDocumento.DEBITO):
        with django_capture_on_commit_callbacks(execute=True):
            nota = solicitar_documento(
                dueno,
                entrega.pedido.numero,
                despacho_id=entrega.pk,
                clave=uuid4(),
                tipo=tipo,
                original_id=factura.pk,
                monto=1000,
                motivo="Corrección de monto",
            )
        nota.refresh_from_db()
        assert nota.estado == EstadoDocumento.EMITIDO
        assert nota.detalle["dte"]["Referencia"][0]["FolioRef"] == str(factura.folio)
    with pytest.raises(ValidationError, match="supera"):
        solicitar_documento(
            dueno,
            entrega.pedido.numero,
            despacho_id=entrega.pk,
            clave=uuid4(),
            tipo=TipoDocumento.CREDITO,
            original_id=factura.pk,
            monto=1002,
            motivo="Exceso",
        )
    assert DocumentoTributario.objects.count() == 3


def test_boleta_sin_rut_y_acceso_denegado(client, dueno, consumidor, variante, crear_usuario):
    entrega = _entrega(dueno, consumidor, variante)
    consumidor.rut = None
    consumidor.save()
    documento = solicitar_documento(
        dueno, entrega.pedido.numero, despacho_id=entrega.pk, clave=uuid4()
    )
    assert documento.tipo == TipoDocumento.BOLETA
    assert documento.detalle["dte"]["Encabezado"]["Receptor"]["RUTRecep"] == "66666666-6"
    enviar_documento(documento.pk)
    with pytest.raises(ValidationError, match="se emite sobre una factura"):
        solicitar_documento(
            dueno,
            entrega.pedido.numero,
            despacho_id=entrega.pk,
            clave=uuid4(),
            tipo=TipoDocumento.DEBITO,
            original_id=documento.pk,
            monto=500,
            motivo="Corrección",
        )
    client.force_login(crear_usuario(rol=Rol.OPERARIO))
    assert client.get(reverse("ventas:documentos", args=[entrega.pedido.numero])).status_code == 403


def test_rechazo_confirmado_y_perdida_de_respuesta_preservan_idempotencia(
    dueno,
    entrega,
    settings,
    respx_mock,
):
    settings.OPENFACTURA_MODO = "desarrollo"
    settings.OPENFACTURA_API_KEY = "solo-pruebas"
    settings.OPENFACTURA_EMISOR = {
        "RUTEmisor": "10000013-K",
        "RznSoc": "Emisor de prueba",
        "GiroEmis": "Ventas",
        "Acteco": 141009,
        "DirOrigen": "Calle Uno",
        "CmnaOrigen": "Chillán",
    }
    ruta = respx_mock.post(URL_DESARROLLO).mock(
        side_effect=[
            httpx.Response(400, json={"error": {"code": "OF-10", "message": "Dato inválido"}}),
            httpx.ReadTimeout("respuesta perdida"),
            httpx.Response(200, json={"FOLIO": 1234, "TOKEN": "token-prueba"}),
        ]
    )
    documento = solicitar_documento(
        dueno, entrega.pedido.numero, despacho_id=entrega.pk, clave=uuid4()
    )
    enviar_documento(documento.pk)
    documento.refresh_from_db()
    assert documento.estado == EstadoDocumento.RECHAZADO
    reintentar_documento(dueno, entrega.pedido.numero, documento.pk)
    enviar_documento(documento.pk)
    DocumentoTributario.objects.update(siguiente_envio=timezone.now() - timedelta(seconds=1))
    enviar_documento(documento.pk)
    enviar_documento(documento.pk)
    documento.refresh_from_db()
    assert documento.estado == EstadoDocumento.EMITIDO and documento.folio == 1234
    primero, segundo, tercero = [llamada.request for llamada in ruta.calls]
    assert primero.headers["Idempotency-Key"] != segundo.headers["Idempotency-Key"]
    assert segundo.headers["Idempotency-Key"] == tercero.headers["Idempotency-Key"]
    assert json.loads(segundo.content) == json.loads(tercero.content)
    assert json.loads(tercero.content, parse_float=Decimal)["dte"]["Detalle"][0][
        "PrcItem"
    ] == Decimal("1000.25")


def test_vencimiento_de_la_clave_pasa_a_conciliacion(dueno, entrega):
    documento = solicitar_documento(
        dueno, entrega.pedido.numero, despacho_id=entrega.pk, clave=uuid4()
    )
    DocumentoTributario.objects.update(primer_envio=timezone.now() - timedelta(hours=24))
    enviar_documento(documento.pk)
    documento.refresh_from_db()
    assert documento.estado == EstadoDocumento.CONCILIAR and documento.folio is None
    registro = Bitacora.objects.get(accion="resultado_documento", entidad_id=documento.pk)
    assert registro.usuario_id is None


def test_folio_se_recupera_del_registro_por_token_sin_volver_a_emitir(
    dueno,
    entrega,
    settings,
    respx_mock,
):
    documento = solicitar_documento(
        dueno, entrega.pedido.numero, despacho_id=entrega.pk, clave=uuid4()
    )
    settings.OPENFACTURA_MODO = "desarrollo"
    settings.OPENFACTURA_API_KEY = "solo-pruebas"
    DocumentoTributario.objects.filter(pk=documento.pk).update(
        estado=EstadoDocumento.CONCILIAR,
        ambiente="desarrollo",
        token_proveedor="token-original",
    )
    ruta = respx_mock.post(f"{URL_DESARROLLO}/issued").mock(
        return_value=httpx.Response(
            200,
            json={
                "last_page": 1,
                "data": [
                    {"Folio": 7, "TipoDTE": 33, "MntTotal": documento.total, "token": "otro"},
                    {
                        "Folio": 8,
                        "TipoDTE": 33,
                        "MntTotal": documento.total,
                        "token": "token-original",
                    },
                ],
            },
        )
    )
    conciliar_documento(dueno, entrega.pedido.numero, documento.pk)
    documento.refresh_from_db()
    assert documento.folio == 8 and documento.estado == EstadoDocumento.EMITIDO
    assert ruta.call_count == 1


def test_factura_periodo_consolida_y_referencia_guias(
    client,
    dueno,
    entrega,
    empresa,
    variante,
    crear_usuario,
    con_totp,
    django_capture_on_commit_callbacks,
):
    segunda = _entrega(dueno, empresa, variante, numero=124)
    mes = timezone.localdate().replace(day=1)
    with django_capture_on_commit_callbacks(execute=True):
        for despacho in (entrega, segunda):
            Despacho.objects.filter(pk=despacho.pk).update(estado=EstadoDespacho.EN_TRANSITO)
            solicitar_documento(
                dueno,
                despacho.pedido.numero,
                despacho_id=despacho.pk,
                clave=uuid4(),
                tipo=TipoDocumento.GUIA,
                transporte={"DirDest": empresa.direccion},
            )
    Despacho.objects.filter(pk__in=[entrega.pk, segunda.pk]).update(estado=EstadoDespacho.ENTREGADO)
    finanzas = con_totp(crear_usuario(rol=Rol.FINANZAS))
    client.force_login(finanzas)
    url = reverse("factura_periodo")
    clave = uuid4()
    datos = {
        "cliente": empresa.pk,
        "ano": mes.year,
        "mes": mes.month,
        "despachos": [entrega.pk, segunda.pk],
        "clave": clave,
    }
    assert (
        client.get(url, {"cliente": empresa.pk, "ano": mes.year, "mes": mes.month}).status_code
        == 200
    )
    previa = client.post(url, {**datos, "accion": "previsualizar"})
    assert previa.context["previa"].montos.neto == 4001
    with django_capture_on_commit_callbacks(execute=True):
        assert client.post(url, {**datos, "accion": "emitir"}).status_code == 302
    factura = DocumentoTributario.objects.get(clave=clave)
    assert factura.estado == EstadoDocumento.EMITIDO
    assert factura.despachos_facturados.count() == 2
    assert [ref["TpoDocRef"] for ref in factura.detalle["dte"]["Referencia"]] == ["52", "52"]
    assert client.post(url, {**datos, "accion": "emitir"}).status_code == 302
    assert DocumentoTributario.objects.filter(periodo=mes).count() == 1
    with pytest.raises(ValidationError, match="ya está incluido"):
        solicitar_documento(
            dueno,
            entrega.pedido.numero,
            despacho_id=entrega.pk,
            clave=uuid4(),
        )
    for rol in (Rol.JEFE_COMERCIAL, Rol.OPERARIO):
        client.force_login(con_totp(crear_usuario(rol=rol)))
        assert client.get(url).status_code == 403


def test_finanzas_emite_boleta_desde_pedidos_listos(
    client,
    dueno,
    consumidor,
    variante,
    crear_usuario,
    con_totp,
    django_capture_on_commit_callbacks,
):
    lista = _entrega(dueno, consumidor, variante, numero=101)
    pendiente = _entrega(dueno, consumidor, variante, numero=102)
    Despacho.objects.filter(pk=pendiente.pk).update(estado=EstadoDespacho.EN_TRANSITO)
    client.force_login(con_totp(crear_usuario(rol=Rol.FINANZAS)))
    url = reverse("finanzas")
    documentos = reverse("ventas:documentos", args=[101])
    respuesta = client.get(url, {"emision": 1})
    assert [pedido.numero for pedido in respuesta.context["pedidos"]] == [101]
    assert "Emitir boleta" in respuesta.content.decode()
    assert documentos in respuesta.content.decode()
    assert "Emitir boleta" in client.get(documentos).content.decode()
    with django_capture_on_commit_callbacks(execute=True):
        assert (
            client.post(
                documentos, {"accion": "solicitar", "clave": uuid4(), "despacho": lista.pk}
            ).status_code
            == 302
        )
    boleta = DocumentoTributario.objects.get(despacho=lista)
    assert (boleta.tipo, boleta.estado) == (TipoDocumento.BOLETA, EstadoDocumento.EMITIDO)
    assert not list(client.get(url, {"emision": 1}).context["pedidos"])
