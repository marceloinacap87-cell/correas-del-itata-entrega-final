"""HU-46, HU-50 y CA-13: tareas de envío, folio repetido y acceso a documentos."""

from datetime import timedelta
from uuid import uuid4

import httpx
import pytest
from django.urls import reverse
from django.utils import timezone

from apps.cuentas.models import Rol
from apps.facturacion import tasks
from apps.facturacion.documentos import solicitar_documento
from apps.facturacion.models import DocumentoTributario, EstadoDocumento
from apps.facturacion.openfactura import URL_DESARROLLO
from tests.facturacion.test_documentos import _entrega

pytestmark = pytest.mark.django_db

EMISOR = {
    "RUTEmisor": "10000013-K",
    "RznSoc": "Emisor de prueba",
    "GiroEmis": "Ventas",
    "Acteco": 141009,
    "DirOrigen": "Calle Uno",
    "CmnaOrigen": "Chillán",
}


@pytest.fixture
def dueno(crear_usuario, con_totp):
    return con_totp(crear_usuario(rol=Rol.DUENO))


@pytest.fixture
def empresa_tributaria(empresa):
    empresa.rut = "10000013-K"
    empresa.giro = "Venta de accesorios"
    empresa.direccion = "Calle Uno 123"
    empresa.ciudad = "Chillán"
    empresa.save()
    return empresa


@pytest.fixture
def desarrollo(settings):
    settings.OPENFACTURA_MODO = "desarrollo"
    settings.OPENFACTURA_API_KEY = "solo-pruebas"
    settings.OPENFACTURA_EMISOR = EMISOR


def test_folio_repetido_por_el_proveedor_pasa_a_conciliacion(
    dueno, empresa_tributaria, variante, desarrollo, respx_mock
):
    respx_mock.post(URL_DESARROLLO).mock(
        return_value=httpx.Response(200, json={"FOLIO": 55, "TOKEN": "t"})
    )
    primero = solicitar_documento(
        dueno, 123, despacho_id=_entrega(dueno, empresa_tributaria, variante).pk, clave=uuid4()
    )
    tasks.enviar_documento(primero.pk)
    segunda = _entrega(dueno, empresa_tributaria, variante, numero=124)
    otro = solicitar_documento(dueno, 124, despacho_id=segunda.pk, clave=uuid4())
    tasks.enviar_documento(otro.pk)
    primero.refresh_from_db()
    otro.refresh_from_db()
    assert primero.estado == EstadoDocumento.EMITIDO and primero.folio == 55
    assert otro.estado == EstadoDocumento.CONCILIAR and otro.folio is None
    assert "ya está registrado" in otro.error
    # Volver a ejecutar la tarea no reenvía ni cambia el documento en conciliación.
    tasks.enviar_documento(otro.pk)
    otro.refresh_from_db()
    assert otro.estado == EstadoDocumento.CONCILIAR
    assert len(respx_mock.calls) == 2


def test_despacho_periodico_solo_encola_pendientes_vencidos(
    dueno, empresa_tributaria, variante, monkeypatch
):
    encolados: list[int] = []
    monkeypatch.setattr(tasks.enviar_documento, "delay", encolados.append)
    vencido = solicitar_documento(
        dueno, 123, despacho_id=_entrega(dueno, empresa_tributaria, variante).pk, clave=uuid4()
    )
    futuro = solicitar_documento(
        dueno,
        124,
        despacho_id=_entrega(dueno, empresa_tributaria, variante, numero=124).pk,
        clave=uuid4(),
    )
    ahora = timezone.now()
    DocumentoTributario.objects.filter(pk=vencido.pk).update(
        siguiente_envio=ahora - timedelta(minutes=1)
    )
    DocumentoTributario.objects.filter(pk=futuro.pk).update(
        siguiente_envio=ahora + timedelta(hours=1)
    )
    tasks.despachar_documentos_pendientes()
    assert encolados == [vencido.pk]
    DocumentoTributario.objects.filter(pk=vencido.pk).update(estado=EstadoDocumento.EMITIDO)
    encolados.clear()
    tasks.despachar_documentos_pendientes()
    assert encolados == []


@pytest.mark.parametrize(
    "rol", [Rol.CLIENTE_EMPRESA, Rol.CONSUMIDOR], ids=["cliente_empresa", "consumidor"]
)
def test_roles_externos_no_ven_ni_emiten_documentos(
    client, dueno, empresa_tributaria, variante, crear_usuario, rol
):
    entrega = _entrega(dueno, empresa_tributaria, variante)
    url = reverse("ventas:documentos", args=[entrega.pedido.numero])
    usuario = (
        crear_usuario(rol=rol, cliente=empresa_tributaria)
        if rol == Rol.CLIENTE_EMPRESA
        else (crear_usuario(rol=rol))
    )
    client.force_login(usuario)
    assert client.get(url).status_code in (403, 404)
    respuesta = client.post(url, {"accion": "solicitar", "clave": uuid4(), "despacho": entrega.pk})
    assert respuesta.status_code in (403, 404)
    assert not DocumentoTributario.objects.exists()


def test_anonimo_es_enviado_al_ingreso(client, dueno, empresa_tributaria, variante):
    entrega = _entrega(dueno, empresa_tributaria, variante)
    respuesta = client.get(reverse("ventas:documentos", args=[entrega.pedido.numero]))
    assert respuesta.status_code == 302 and "login" in respuesta["Location"]
