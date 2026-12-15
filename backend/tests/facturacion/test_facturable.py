"""Pruebas de despacho facturable y factura con información validada (HU-107, T16.11)."""

from decimal import Decimal
from uuid import uuid4

import pytest
from django.core.exceptions import ValidationError
from django.db import connection
from django.db.migrations.executor import MigrationExecutor
from django.urls import reverse
from django.utils import timezone

from apps.cuentas.models import Rol
from apps.facturacion.documentos import solicitar_documento
from apps.facturacion.facturable import despachos_facturables, es_facturable
from apps.facturacion.models import DocumentoTributario
from apps.facturacion.periodo import (
    despachos_facturables as despachos_facturables_periodo,
)
from apps.facturacion.periodo import (
    emitir_factura_periodo,
)
from apps.planificacion.models import Estacion
from apps.produccion.avances import registrar_avance
from apps.produccion.recepciones import recibir_lote
from apps.produccion.services import generar_orden
from apps.ventas.despachos import registrar_despacho, resolver_despacho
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
def escenario_facturable(crear_usuario, con_totp, empresa, variante):
    empresa.rut = "10000013-K"
    empresa.giro = "Venta de accesorios"
    empresa.direccion = "Calle Uno 123"
    empresa.ciudad = "Chillán"
    empresa.save()

    dueno = con_totp(crear_usuario(rol=Rol.DUENO, nombre="Daniel Dueño"))
    bodega = crear_usuario(rol=Rol.JEFE_BODEGA, nombre="Berta Bodega")
    comercial = crear_usuario(rol=Rol.JEFE_COMERCIAL, nombre="Camila Comercial")
    finanzas = con_totp(crear_usuario(rol=Rol.FINANZAS, nombre="Felipe Finanzas"))
    operario = crear_usuario(rol=Rol.OPERARIO, nombre="Óscar Operario")

    estacion = Estacion.objects.create(nombre="Corte", orden=1, responsable=operario)
    pedido = Pedido.objects.create(
        numero=1070,
        cliente=empresa,
        creado_por=comercial,
        canal=Canal.PORTAL,
        estado=EstadoPedido.CONFIRMADO,
    )
    LineaPedido.objects.create(
        pedido=pedido, variante=variante, cantidad=20, precio_neto=Decimal("10000")
    )
    orden = generar_orden(usuario=dueno, numero_pedido=pedido.numero, maximo=20, clave=uuid4())
    lote = orden.lotes.get()
    for tipo in ("inicio", "termino"):
        registrar_avance(
            usuario=operario,
            codigo=lote.codigo_qr,
            estacion_id=estacion.pk,
            tipo=tipo,
            cantidad=20,
            clave=uuid4(),
        )
    return {
        "dueno": dueno,
        "bodega": bodega,
        "comercial": comercial,
        "finanzas": finanzas,
        "empresa": empresa,
        "pedido": pedido,
        "lote": lote,
    }


def test_despacho_registrado_fija_validacion_recepcion_y_muestra_responsables_a_finanzas(
    client, escenario_facturable
):
    """CA-107.1 y CA-107.2: recepción -> despacho (RECEPCION) -> entrega -> facturable."""
    bodega = escenario_facturable["bodega"]
    comercial = escenario_facturable["comercial"]
    finanzas = escenario_facturable["finanzas"]
    pedido = escenario_facturable["pedido"]
    lote = escenario_facturable["lote"]

    recibir_lote(
        usuario=bodega,
        lote_id=lote.pk,
        conformes=20,
        motivo="Contadas en bodega",
        clave=uuid4(),
    )
    despacho = registrar_despacho(
        usuario=comercial,
        numero=pedido.numero,
        cantidades={lote.pk: 20},
        medio=MedioDespacho.RETIRO,
        bultos=1,
        guia="",
        seguimiento="",
        clave=uuid4(),
    )
    assert despacho.validacion == ValidacionDespacho.RECEPCION
    # En tránsito aún no es facturable.
    assert not es_facturable(despacho)

    resolver_despacho(
        usuario=comercial,
        numero=pedido.numero,
        despacho_id=despacho.pk,
        estado=EstadoDespacho.ENTREGADO,
        motivo="",
    )
    despacho.refresh_from_db()
    assert es_facturable(despacho)
    assert list(despachos_facturables()) == [despacho]

    # CA-107.2: Finanzas ve recepción de bodega, entrega, responsables y enlace a trazabilidad.
    client.force_login(finanzas)
    html = client.get(reverse("ventas:documentos", args=[pedido.numero])).content.decode()
    assert "Recepción en bodega confirmada por Berta Bodega" in html
    from apps.produccion.models import RecepcionLote

    recepcion = RecepcionLote.objects.order_by("-pk").first()
    hora_chile = timezone.localtime(recepcion.creada_en).strftime("%d-%m-%Y %H:%M")
    assert f"Berta Bodega ({hora_chile})" in html
    assert "Camila Comercial" in html
    assert reverse("ventas:trazabilidad", args=[pedido.numero]) in html
    assert "Emitir factura" in html


def test_rechaza_facturar_despacho_sin_validacion_y_no_llama_al_adaptador_dte(
    client, escenario_facturable, monkeypatch
):
    """CA-107.3 y CA-107.5: despacho sin validacion se rechaza sin llamar al adaptador DTE."""
    finanzas = escenario_facturable["finanzas"]
    dueno = escenario_facturable["dueno"]
    empresa = escenario_facturable["empresa"]
    pedido = escenario_facturable["pedido"]
    lote = escenario_facturable["lote"]

    llamadas_dte: list[int] = []
    monkeypatch.setattr(
        "apps.facturacion.openfactura.enviar",
        lambda doc: llamadas_dte.append(doc.pk),
    )

    sin_validar = Despacho.objects.create(
        pedido=pedido,
        creado_por=dueno,
        fecha=timezone.localdate(),
        medio=MedioDespacho.RETIRO,
        bultos=1,
        estado=EstadoDespacho.ENTREGADO,
        validacion=None,
        resuelto_en=timezone.now(),
        clave_operacion=uuid4(),
    )
    LineaDespacho.objects.create(despacho=sin_validar, lote=lote, cantidad=10)

    assert not es_facturable(sin_validar)
    assert sin_validar not in despachos_facturables()

    mes = timezone.localdate().replace(day=1)
    assert sin_validar not in despachos_facturables_periodo(empresa, mes)

    with pytest.raises(ValidationError, match="recepción de bodega y entrega confirmada"):
        solicitar_documento(
            finanzas,
            pedido.numero,
            despacho_id=sin_validar.pk,
            clave=uuid4(),
        )
    assert not DocumentoTributario.objects.exists()
    assert llamadas_dte == []

    with pytest.raises(ValidationError, match="no pertenecen al período"):
        emitir_factura_periodo(
            finanzas,
            empresa,
            mes,
            [sin_validar.pk],
            uuid4(),
        )
    assert not DocumentoTributario.objects.exists()
    assert llamadas_dte == []

    # La pantalla de documentos de Finanzas oculta el botón si el despacho no es facturable.
    client.force_login(finanzas)
    html = client.get(reverse("ventas:documentos", args=[pedido.numero])).content.decode()
    assert "Sin validación de bodega" in html
    assert "Emitir factura" not in html


@pytest.mark.django_db(transaction=True)
@pytest.mark.usefixtures("restaurar_migraciones")
def test_migracion_0011_despacho_validacion_marca_historicos_como_migracion_y_es_reversible(
    crear_usuario, empresa
):
    """CA-107.4: la migración de datos marca despachos previos como MIGRACION y es reversible."""
    dueno = crear_usuario(rol=Rol.DUENO)
    pedido = Pedido.objects.create(
        numero=1079,
        cliente=empresa,
        creado_por=dueno,
        canal=Canal.PORTAL,
        estado=EstadoPedido.ENTREGADO,
    )
    despacho = Despacho.objects.create(
        pedido=pedido,
        creado_por=dueno,
        fecha=timezone.localdate(),
        medio=MedioDespacho.RETIRO,
        bultos=1,
        estado=EstadoDespacho.ENTREGADO,
        validacion=None,
        resuelto_en=timezone.now(),
        clave_operacion=uuid4(),
    )

    executor = MigrationExecutor(connection)
    app = "ventas"
    anterior = [(app, "0010_cliente_telefono")]
    actual = [(app, "0011_despacho_validacion")]

    executor.migrate(anterior)
    executor = MigrationExecutor(connection)
    executor.migrate(actual)

    despacho.refresh_from_db()
    assert despacho.validacion == ValidacionDespacho.MIGRACION
    assert es_facturable(despacho)
