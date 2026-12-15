"""Pruebas de facturación por período (HU-92, T13.1 a T13.5)."""

import json
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, time
from decimal import Decimal
from uuid import uuid4

import httpx
import pytest
import time_machine
from django.core.exceptions import ValidationError
from django.db import IntegrityError, close_old_connections, connection
from django.db.migrations.executor import MigrationExecutor
from django.urls import reverse
from django.utils import timezone

from apps.cuentas.models import Bitacora, Rol
from apps.facturacion.documentos import solicitar_documento
from apps.facturacion.facturable import despachos_facturables as facturables_global
from apps.facturacion.models import (
    DocumentoDespacho,
    DocumentoTributario,
    EstadoDocumento,
    TipoDocumento,
)
from apps.facturacion.openfactura import URL_DESARROLLO, enviar
from apps.facturacion.periodo import (
    despachos_facturables,
    emitir_factura_periodo,
    plazo_emision,
    previsualizar_seleccion,
)
from apps.notificaciones.models import Aviso
from apps.produccion.models import EstadoProduccion, Lote, OrdenTrabajo
from apps.produccion.recepciones import lote_recibido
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


def _crear_despacho_con_guia(
    *,
    dueno,
    empresa,
    variante,
    numero: int,
    fecha_entrega: date,
    cantidad: int = 2,
    precio: Decimal = Decimal("1000"),
    validacion: str | None = ValidacionDespacho.RECEPCION,
    con_guia: bool = True,
    ambiente: str = "falso",
    folio_guia: int = 5201,
) -> Despacho:
    empresa.rut = "76086428-5"
    empresa.giro = "Ferretería"
    empresa.direccion = "Calle 100"
    empresa.ciudad = "Chillán"
    empresa.save()
    pedido = Pedido.objects.create(
        numero=numero,
        cliente=empresa,
        canal=Canal.PORTAL,
        estado=EstadoPedido.ENTREGADO,
    )
    linea = LineaPedido.objects.create(
        pedido=pedido,
        variante=variante,
        cantidad=cantidad,
        precio_neto=precio,
        cantidad_entregada=cantidad,
    )
    orden = OrdenTrabajo.objects.create(
        numero=numero,
        pedido=pedido,
        creada_por=dueno,
        estado=EstadoProduccion.TERMINADO,
        clave_operacion=uuid4(),
    )
    lote = Lote.objects.create(
        orden=orden,
        linea_pedido=linea,
        posicion=1,
        cantidad=cantidad,
        estado=EstadoProduccion.TERMINADO,
    )
    if validacion == ValidacionDespacho.RECEPCION:
        lote_recibido(lote, usuario=dueno)
    resuelto = timezone.make_aware(datetime.combine(fecha_entrega, time(15, 0)))
    despacho = Despacho.objects.create(
        pedido=pedido,
        fecha=fecha_entrega,
        medio=MedioDespacho.RUTA_PROPIA,
        bultos=1,
        estado=EstadoDespacho.ENTREGADO,
        validacion=validacion,
        resuelto_en=resuelto,
        clave_operacion=uuid4(),
        creado_por=dueno,
    )
    LineaDespacho.objects.create(despacho=despacho, lote=lote, cantidad=cantidad)
    if con_guia:
        DocumentoTributario.objects.create(
            despacho=despacho,
            tipo=TipoDocumento.GUIA,
            estado=EstadoDocumento.EMITIDO,
            folio=folio_guia,
            neto=int(cantidad * precio),
            iva=int(cantidad * precio * Decimal("0.19")),
            total=int(cantidad * precio * Decimal("1.19")),
            detalle={"dte": {"Encabezado": {"Emisor": {}, "Receptor": {}}}},
            ambiente=ambiente,
            fecha_emision=fecha_entrega,
            siguiente_envio=resuelto,
        )
    return despacho


def test_documento_despacho_unicidad_y_solicitar_documento_actualiza_facturable(
    crear_usuario, con_totp, empresa, variante
):
    """T13.1 y T13.2: DocumentoDespacho impide duplicar base y facturable.py lee de esa tabla."""
    dueno = con_totp(crear_usuario(rol=Rol.DUENO))
    hoy = timezone.localdate()
    despacho = _crear_despacho_con_guia(
        dueno=dueno,
        empresa=empresa,
        variante=variante,
        numero=1301,
        fecha_entrega=hoy,
        con_guia=False,
    )
    assert despacho.pk in set(facturables_global().values_list("pk", flat=True))

    doc = solicitar_documento(dueno, despacho.pedido.numero, despacho_id=despacho.pk, clave=uuid4())
    assert DocumentoDespacho.objects.filter(documento=doc, despacho=despacho, es_base=True).exists()
    assert despacho.pk not in set(facturables_global().values_list("pk", flat=True))

    otro_doc = DocumentoTributario.objects.create(
        cliente=empresa,
        periodo=hoy.replace(day=1),
        tipo=TipoDocumento.FACTURA,
        estado=EstadoDocumento.PENDIENTE,
        neto=1000,
        iva=190,
        total=1190,
        detalle={},
        ambiente="falso",
        fecha_emision=hoy,
        siguiente_envio=timezone.now(),
    )
    with pytest.raises(IntegrityError):
        DocumentoDespacho.objects.create(documento=otro_doc, despacho=despacho, es_base=True)


def test_periodo_excluye_sin_recepcion_permite_parcial_avisa_plazo_y_notifica(
    client, crear_usuario, con_totp, empresa, variante, django_capture_on_commit_callbacks
):
    """T13.3 y T13.5: CA-92.1 a 92.3, CA-92.5 a 92.8, plazo día 10 y negativos por rol."""
    dueno = con_totp(crear_usuario(rol=Rol.DUENO))
    finanzas = con_totp(crear_usuario(rol=Rol.FINANZAS))
    periodo = date(2026, 10, 1)

    with time_machine.travel(datetime(2026, 11, 15, 10, 0, tzinfo=timezone.get_current_timezone())):
        d1 = _crear_despacho_con_guia(
            dueno=dueno,
            empresa=empresa,
            variante=variante,
            numero=1311,
            fecha_entrega=date(2026, 10, 5),
            folio_guia=5211,
        )
        d2 = _crear_despacho_con_guia(
            dueno=dueno,
            empresa=empresa,
            variante=variante,
            numero=1312,
            fecha_entrega=date(2026, 10, 12),
            folio_guia=5212,
        )
        d3 = _crear_despacho_con_guia(
            dueno=dueno,
            empresa=empresa,
            variante=variante,
            numero=1313,
            fecha_entrega=date(2026, 10, 20),
            folio_guia=5213,
        )
        sin_bodega = _crear_despacho_con_guia(
            dueno=dueno,
            empresa=empresa,
            variante=variante,
            numero=1314,
            fecha_entrega=date(2026, 10, 22),
            validacion=None,
            folio_guia=5214,
        )

        # CA-92.1 / CA-107.5: el despacho sin recepción de bodega no aparece.
        visibles = list(despachos_facturables(empresa, periodo).values_list("pk", flat=True))
        assert set(visibles) == {d1.pk, d2.pk, d3.pk}
        assert sin_bodega.pk not in visibles

        # CA-92.7: plazo es 10-nov-2026 -> al 15-nov-2026 avisa fuera de plazo pero no bloquea.
        assert plazo_emision(periodo) == date(2026, 11, 10)
        client.force_login(finanzas)
        url = reverse("factura_periodo")
        resp = client.get(url, {"cliente": empresa.pk, "ano": 2026, "mes": 10})
        assert resp.status_code == 200
        assert resp.context["fuera_plazo"] is True

        # CA-92.2 y CA-92.3: selección parcial (solo d1 y d2) y vista previa.
        previa = previsualizar_seleccion(empresa, periodo, [d1.pk, d2.pk])
        assert previa.montos.neto == 4000
        assert previa.montos.iva == 760
        assert previa.montos.total == 4760

        clave = uuid4()
        with django_capture_on_commit_callbacks(execute=True):
            factura = emitir_factura_periodo(finanzas, empresa, periodo, [d1.pk, d2.pk], clave)
        factura.refresh_from_db()
        assert factura.estado == EstadoDocumento.EMITIDO

        # CA-92.6: reintento idempotente con misma clave no duplica.
        reintento = emitir_factura_periodo(finanzas, empresa, periodo, [d1.pk, d2.pk], clave)
        assert reintento.pk == factura.pk

        # CA-92.5: nuevo intento con otra clave sobre despacho ya facturado se rechaza.
        with pytest.raises(ValidationError, match="ya están facturados"):
            emitir_factura_periodo(finanzas, empresa, periodo, [d1.pk, d3.pk], uuid4())

        # CA-92.8: queda en bitácora y genera aviso para Finanzas.
        assert Bitacora.objects.filter(
            accion="solicitar_factura_periodo", entidad_id=factura.pk
        ).exists()
        assert Aviso.objects.filter(tipo="factura_periodo").exists()

        # d3 sigue disponible en el período.
        assert list(despachos_facturables(empresa, periodo).values_list("pk", flat=True)) == [d3.pk]

        # T13.5: pruebas negativas de acceso a /facturacion/periodo/ por rol.
        for rol in (
            Rol.JEFE_COMERCIAL,
            Rol.JEFE_BODEGA,
            Rol.JEFE_PRODUCCION,
            Rol.OPERARIO,
            Rol.ADMINISTRACION,
            Rol.CLIENTE_EMPRESA,
            Rol.CONSUMIDOR,
        ):
            usuario_neg = crear_usuario(rol=rol)
            if rol in (Rol.ADMINISTRACION,):
                con_totp(usuario_neg)
            client.force_login(usuario_neg)
            assert client.get(url).status_code == 403


def test_openfactura_envia_referencias_a_guias_en_factura_periodo(
    crear_usuario, con_totp, empresa, variante, settings, respx_mock
):
    """T13.4 y CA-92.4: el cuerpo JSON enviado a OpenFactura incluye Referencia por cada guía 52."""
    settings.OPENFACTURA_MODO = "desarrollo"
    settings.OPENFACTURA_API_KEY = "clave-prueba-i13"
    settings.OPENFACTURA_EMISOR = {
        "RUTEmisor": "76086428-5",
        "RznSoc": "Correas del Itata SpA",
        "GiroEmis": "Fabricación de correas",
        "Acteco": 151200,
        "DirOrigen": "Av. O'Higgins 100",
        "CmnaOrigen": "Chillán",
    }
    dueno = con_totp(crear_usuario(rol=Rol.DUENO))
    finanzas = con_totp(crear_usuario(rol=Rol.FINANZAS))
    hoy = timezone.localdate()
    periodo = hoy.replace(day=1)

    d1 = _crear_despacho_con_guia(
        dueno=dueno,
        empresa=empresa,
        variante=variante,
        numero=1321,
        fecha_entrega=hoy,
        ambiente="desarrollo",
        folio_guia=9001,
    )
    d2 = _crear_despacho_con_guia(
        dueno=dueno,
        empresa=empresa,
        variante=variante,
        numero=1322,
        fecha_entrega=hoy,
        ambiente="desarrollo",
        folio_guia=9002,
    )
    factura = emitir_factura_periodo(finanzas, empresa, periodo, [d1.pk, d2.pk], uuid4())

    ruta = respx_mock.post(URL_DESARROLLO).mock(
        return_value=httpx.Response(200, json={"FOLIO": 33001, "TOKEN": "tok-periodo-1"})
    )
    resultado = enviar(factura)
    assert resultado.estado == EstadoDocumento.EMITIDO
    assert resultado.folio == 33001
    assert ruta.call_count == 1
    cuerpo = json.loads(ruta.calls.last.request.content.decode())
    refs = cuerpo["dte"]["Referencia"]
    assert refs == [
        {
            "NroLinRef": 1,
            "TpoDocRef": "52",
            "FolioRef": "9001",
            "FchRef": hoy.isoformat(),
        },
        {
            "NroLinRef": 2,
            "TpoDocRef": "52",
            "FolioRef": "9002",
            "FchRef": hoy.isoformat(),
        },
    ]


@pytest.mark.django_db(transaction=True)
def test_concurrencia_factura_periodo_no_duplica_despacho(
    crear_usuario, con_totp, empresa, variante
):
    """T13.3 y CA-92.5: 2 solicitudes simultáneas sobre los mismos despachos solo emiten 1."""
    if connection.vendor == "sqlite":
        pytest.skip("Requiere bloqueo de filas real en PostgreSQL")

    dueno = con_totp(crear_usuario(rol=Rol.DUENO))
    finanzas = con_totp(crear_usuario(rol=Rol.FINANZAS))
    hoy = timezone.localdate()
    periodo = hoy.replace(day=1)
    d1 = _crear_despacho_con_guia(
        dueno=dueno,
        empresa=empresa,
        variante=variante,
        numero=1331,
        fecha_entrega=hoy,
        folio_guia=5231,
    )

    def _emitir(_):
        close_old_connections()
        try:
            emitir_factura_periodo(finanzas, empresa, periodo, [d1.pk], uuid4())
            return "ok"
        except (ValidationError, IntegrityError):
            return "rechazada"
        finally:
            close_old_connections()

    with ThreadPoolExecutor(max_workers=2) as pool:
        resultados = list(pool.map(_emitir, range(2)))
    assert sorted(resultados) == ["ok", "rechazada"]
    assert DocumentoDespacho.objects.filter(despacho=d1, es_base=True).count() == 1


@pytest.mark.django_db(transaction=True)
@pytest.mark.usefixtures("restaurar_migraciones")
def test_migracion_facturacion_0004_es_reversible():
    """T13.1: la migración 0004_facturacion_periodo se revierte y vuelve a aplicar limpia."""
    executor = MigrationExecutor(connection)
    app = "facturacion"

    previa = "0003_remove_documentotributario_documento_base_unico_por_despacho_and_more"
    executor.migrate([(app, previa)])
    assert "facturacion_documentodespacho" not in set(connection.introspection.table_names())

    executor = MigrationExecutor(connection)
    executor.migrate([(app, "0004_facturacion_periodo")])
    assert "facturacion_documentodespacho" in set(connection.introspection.table_names())
