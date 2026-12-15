import hashlib
import hmac
import json
import time
from datetime import timedelta
from decimal import Decimal
from uuid import uuid4

import pytest
import time_machine
from django.core.exceptions import ValidationError
from django.urls import reverse
from django.utils import timezone

from apps.catalogo.models import Material, TipoMaterial, Unidad
from apps.compras.models import EstadoCompra, FacturaProveedor, LineaCompra, OrdenCompra, Proveedor
from apps.cuentas.models import Rol
from apps.facturacion.models import EstadoDocumento, Pago, TipoDocumento
from apps.inventario.models import ConteoFisico
from apps.inventario.movimientos import aprobar_ajuste
from apps.planificacion.models import Estacion, TiempoEstandar
from apps.produccion.models import RegistroAvance, Retazo
from apps.produccion.services import generar_orden
from apps.ventas.models import (
    AvisoPedido,
    Canal,
    Despacho,
    EstadoDespacho,
    EstadoPedido,
    LineaDespacho,
    LineaPedido,
    MedioDespacho,
    Pedido,
    ReclamoEntrega,
    SolicitudDatos,
    ValidacionDespacho,
)

pytestmark = pytest.mark.django_db


@pytest.fixture
def dueno(crear_usuario, con_totp):
    return con_totp(crear_usuario(rol=Rol.DUENO))


@pytest.fixture
def pedido(dueno, empresa, variante):
    empresa.rut = "10000013-K"
    empresa.direccion = "Calle Uno"
    empresa.ciudad = "Chillán"
    empresa.giro = "Ventas"
    empresa.correo_contacto = "cliente@example.test"
    empresa.save()
    pedido = Pedido.objects.create(
        cliente=empresa,
        numero=124,
        canal=Canal.PRESENCIAL,
        creado_por=dueno,
        estado=EstadoPedido.CONFIRMADO,
        fecha_comprometida=timezone.localdate(),
    )
    LineaPedido.objects.create(pedido=pedido, variante=variante, cantidad=5, precio_neto=10000)
    return pedido


@pytest.fixture
def despacho(dueno, pedido):
    orden = generar_orden(usuario=dueno, numero_pedido=pedido.numero, maximo=5, clave=uuid4())
    despacho = Despacho.objects.create(
        pedido=pedido,
        fecha=timezone.localdate(),
        medio=MedioDespacho.COURIER,
        bultos=1,
        creado_por=dueno,
        seguimiento="ABC-1",
        validacion=ValidacionDespacho.RECEPCION,
        clave_operacion=uuid4(),
    )
    LineaDespacho.objects.create(despacho=despacho, lote=orden.lotes.get(), cantidad=3)
    return despacho


@pytest.fixture
def material():
    return Material.objects.create(
        codigo="CU-TEST",
        nombre="Cuero",
        tipo=TipoMaterial.CUERO,
        unidad=Unidad.PIEL,
        stock_fisico=Decimal("8.00"),
    )


def test_conteo_conserva_saldo_hasta_aprobacion(client, dueno, material):
    client.force_login(dueno)
    datos = {"material": material.pk, "contado": "6.00", "motivo": "Conteo", "clave": uuid4()}
    for _ in range(2):
        assert client.post(reverse("conteos"), datos).status_code == 302
    conteo = ConteoFisico.objects.get()
    assert conteo.diferencia == -2 and conteo.movimiento.aplicado_en is None
    assert Material.objects.get(pk=material.pk).stock_fisico == 8
    aprobar_ajuste(usuario=dueno, movimiento_id=conteo.movimiento_id)
    assert Material.objects.get(pk=material.pk).stock_fisico == 6
    datos["clave"] = uuid4()
    datos["contado"] = "5.00"
    client.post(reverse("conteos"), datos)
    Material.objects.filter(pk=material.pk).update(stock_fisico=7)
    with pytest.raises(ValidationError, match="El stock cambió"):
        aprobar_ajuste(usuario=dueno, movimiento_id=ConteoFisico.objects.latest("pk").movimiento_id)


def test_rutas_del_dueno_y_acceso_operario(client, dueno, pedido, despacho, crear_usuario):
    client.force_login(dueno)
    linea = despacho.lineas.get()
    urls = [
        reverse("bitacora"),
        reverse("tablero"),
        reverse("planificacion:gantt"),
        reverse("planificacion:recalibracion"),
        reverse("temporada"),
        reverse("ventas:costo_real", args=[pedido.numero]),
        reverse("produccion:historial_lote", args=[linea.lote.orden.numero, linea.lote.posicion]),
    ]
    for url in urls:
        assert client.get(url).status_code == 200, url
    client.force_login(crear_usuario(rol=Rol.OPERARIO))
    for url in urls:
        assert client.get(url).status_code == 403, url


def test_cambio_cancelacion_registra_motivo_una_vez(client, dueno, pedido):
    client.force_login(dueno)
    url = reverse("ventas:cambios", args=[pedido.numero])
    for _ in range(2):
        assert (
            client.post(url, {"accion": "cancelar", "motivo": "Cliente cancela"}).status_code == 302
        )
    pedido.refresh_from_db()
    assert pedido.estado == EstadoPedido.CANCELADO
    from apps.cuentas.models import Bitacora

    assert Bitacora.objects.filter(accion="cancelar_pedido", motivo="Cliente cancela").count() == 1


def test_datos_y_aviso_confirmado_se_guardan_sin_reenviar(
    client,
    dueno,
    pedido,
    mailoutbox,
    django_capture_on_commit_callbacks,
):
    client.force_login(dueno)
    url_datos = reverse("datos_personales", args=[pedido.cliente_id])
    datos = {
        "tipo": "rectificacion",
        "referencia": "Solicitud 1",
        "correo_contacto": "nuevo@example.test",
        "clave": uuid4(),
    }
    assert client.post(url_datos, datos).status_code == 200
    assert not SolicitudDatos.objects.exists()
    assert client.post(url_datos, {**datos, "verificada": "on"}).status_code == 302
    assert SolicitudDatos.objects.get().campos == "correo_contacto"
    url_aviso = reverse("ventas:avisos", args=[pedido.numero])
    aviso = {"asunto": "Cambio de fecha", "texto": "Se reprogramó la entrega.", "clave": uuid4()}
    for _ in range(2):
        with django_capture_on_commit_callbacks(execute=True):
            assert client.post(url_aviso, aviso).status_code == 302
    assert AvisoPedido.objects.get().enviado_en
    assert len(mailoutbox) == 1 and mailoutbox[0].to == ["nuevo@example.test"]


def test_abono_manual_protege_saldo_y_reenvios(client, dueno, pedido):
    client.force_login(dueno)
    url = reverse("ventas:cobranza", args=[pedido.numero])
    datos = {
        "monto": 50000,
        "medio": "transferencia",
        "referencia": "REF-1",
        "clave_registro": uuid4(),
    }
    for _ in range(2):
        assert client.post(url, datos).status_code == 302
    assert Pago.objects.get().monto == 50000
    assert client.post(url, {**datos, "monto": 10000, "clave_registro": uuid4()}).status_code == 200
    assert Pago.objects.count() == 1


def test_guia_y_documento_de_venta_comparten_entrega(
    client,
    dueno,
    despacho,
    django_capture_on_commit_callbacks,
):
    client.force_login(dueno)
    url = reverse("ventas:guia", args=[despacho.pedido.numero, despacho.pk])
    with django_capture_on_commit_callbacks(execute=True):
        respuesta = client.post(
            url,
            {
                "direccion": "Destino 123",
                "comuna": "Chillán",
                "transportista": "10000013-K",
                "rut_chofer": "10000013-K",
                "nombre_chofer": "Nombre de prueba",
                "clave": uuid4(),
            },
        )
    assert respuesta.status_code == 302
    guia = despacho.documentos.get()
    assert (guia.tipo, guia.estado) == (TipoDocumento.GUIA, EstadoDocumento.EMITIDO)
    assert guia.detalle["dte"]["Encabezado"]["Transporte"]["DirDest"] == "Destino 123"
    despacho.estado = EstadoDespacho.ENTREGADO
    despacho.save(update_fields=["estado"])
    with django_capture_on_commit_callbacks(execute=True):
        client.post(
            reverse("ventas:documentos", args=[despacho.pedido.numero]),
            {
                "accion": "solicitar",
                "clave": uuid4(),
                "despacho": despacho.pk,
            },
        )
    assert set(despacho.documentos.values_list("tipo", flat=True)) == {
        TipoDocumento.FACTURA,
        TipoDocumento.GUIA,
    }
    hoy = timezone.localdate()
    csv = client.get(reverse("exportar_contabilidad"), {"ano": hoy.year, "mes": hoy.month})
    assert "Venta;Factura" in csv.content.decode("utf-8-sig")
    assert "Guía de despacho" not in csv.content.decode("utf-8-sig")


def test_reclamo_se_vincula_y_puede_cerrarse(client, dueno, despacho):
    client.force_login(dueno)
    url = reverse("ventas:reclamos", args=[despacho.pedido.numero, despacho.pk])
    assert client.get(url).status_code == 404
    despacho.estado = EstadoDespacho.ENTREGADO
    despacho.save(update_fields=["estado"])
    datos = {
        "linea": despacho.lineas.get().pk,
        "tipo": "garantia",
        "cantidad": 1,
        "motivo": "Hebilla",
        "clave": uuid4(),
    }
    for _ in range(2):
        assert client.post(url, datos).status_code == 302
    reclamo = ReclamoEntrega.objects.get()
    assert reclamo.linea.despacho == despacho
    assert (
        client.post(
            url,
            {
                "accion": "resolver",
                "reclamo": reclamo.pk,
                "resolucion": "Reposición",
                "resultado": "aceptado",
            },
        ).status_code
        == 302
    )
    assert ReclamoEntrega.objects.get().resuelto_en


def _evento_courier(despacho):
    return json.dumps(
        {
            "evento": str(uuid4()),
            "despacho": despacho.pk,
            "seguimiento": despacho.seguimiento,
            "estado": "entregado",
        }
    )


def _firmar_courier(secreto, datos, marca):
    return hmac.new(secreto.encode(), f"{marca}.{datos}".encode(), hashlib.sha256).hexdigest()


def _enviar_courier(client, datos, marca, firma):
    return client.post(
        reverse("evento_courier"),
        datos,
        content_type="application/json",
        HTTP_X_COURIER_FIRMA=firma,
        HTTP_X_COURIER_TIMESTAMP=str(marca),
    )


@pytest.fixture
def courier(settings):
    settings.COURIER_API_SECRETO = "secreto-de-prueba"
    settings.COURIER_API_SECRETO_ANTERIOR = ""
    settings.COURIER_NOMBRE = "Courier de prueba"
    return settings


def test_courier_firmado_idempotente_y_sin_confirmar_entrega(client, despacho, courier):
    datos = _evento_courier(despacho)
    marca = int(time.time())
    firma = _firmar_courier(courier.COURIER_API_SECRETO, datos, marca)
    url = reverse("evento_courier")
    assert client.post(url, datos, content_type="application/json").status_code == 403
    for esperado in ("registrado", "duplicado"):
        respuesta = _enviar_courier(client, datos, marca, firma)
        assert respuesta.json()["estado"] == esperado
    despacho.refresh_from_db()
    assert despacho.estado == EstadoDespacho.EN_TRANSITO and despacho.eventos_courier.count() == 1


def test_courier_rechaza_firma_solo_del_cuerpo_sin_timestamp(client, despacho, courier):
    """El formato antiguo (HMAC del cuerpo, sin marca de tiempo) ya no se acepta."""
    datos = _evento_courier(despacho)
    firma = hmac.new(b"secreto-de-prueba", datos.encode(), hashlib.sha256).hexdigest()
    respuesta = client.post(
        reverse("evento_courier"),
        datos,
        content_type="application/json",
        HTTP_X_COURIER_FIRMA=firma,
    )
    assert respuesta.status_code == 403
    assert despacho.eventos_courier.count() == 0


def test_courier_rechaza_timestamp_alterado(client, despacho, courier):
    datos = _evento_courier(despacho)
    marca = int(time.time())
    firma = _firmar_courier(courier.COURIER_API_SECRETO, datos, marca)
    assert _enviar_courier(client, datos, marca - 1, firma).status_code == 403
    assert _enviar_courier(client, datos, "abc", firma).status_code == 403


@pytest.mark.parametrize("desfase", [-301, 301, -3600])
def test_courier_rechaza_evento_fuera_de_la_ventana(client, despacho, courier, desfase):
    """Un evento capturado y reenviado después de 5 minutos se rechaza aunque la firma calce."""
    datos = _evento_courier(despacho)
    marca = int(time.time())
    firma = _firmar_courier(courier.COURIER_API_SECRETO, datos, marca)
    with time_machine.travel(marca - desfase, tick=False):
        respuesta = _enviar_courier(client, datos, marca, firma)
    assert respuesta.status_code == 403
    assert despacho.eventos_courier.count() == 0


def test_courier_acepta_evento_dentro_de_la_ventana(client, despacho, courier):
    datos = _evento_courier(despacho)
    marca = int(time.time())
    firma = _firmar_courier(courier.COURIER_API_SECRETO, datos, marca)
    with time_machine.travel(marca + 299, tick=False):
        respuesta = _enviar_courier(client, datos, marca, firma)
    assert respuesta.json()["estado"] == "registrado"


def test_courier_rotacion_acepta_secreto_anterior_y_vigente(client, despacho, courier):
    courier.COURIER_API_SECRETO = "secreto-nuevo"
    courier.COURIER_API_SECRETO_ANTERIOR = "secreto-de-prueba"
    marca = int(time.time())
    for secreto in ("secreto-nuevo", "secreto-de-prueba"):
        datos = _evento_courier(despacho)
        firma = _firmar_courier(secreto, datos, marca)
        assert _enviar_courier(client, datos, marca, firma).json()["estado"] == "registrado"
    datos = _evento_courier(despacho)
    firma = _firmar_courier("otro-secreto", datos, marca)
    assert _enviar_courier(client, datos, marca, firma).status_code == 403
    # Terminada la rotación, el secreto anterior deja de servir.
    courier.COURIER_API_SECRETO_ANTERIOR = ""
    datos = _evento_courier(despacho)
    firma = _firmar_courier("secreto-de-prueba", datos, marca)
    assert _enviar_courier(client, datos, marca, firma).status_code == 403
    assert despacho.eventos_courier.count() == 2


def test_factura_proveedor_y_pago_actualizan_deuda_una_vez(client, dueno, material):
    client.force_login(dueno)
    proveedor = Proveedor.objects.create(
        nombre="Proveedor prueba", condicion_pago="30 días", deuda_vigente=10000, cupo_credito=20000
    )
    hoy = timezone.localdate()
    orden = OrdenCompra.objects.create(
        proveedor=proveedor,
        aprobado_por=dueno,
        estado=EstadoCompra.RECIBIDA,
        fecha_estimada=hoy,
        clave_operacion=uuid4(),
    )
    LineaCompra.objects.create(
        orden=orden, material=material, cantidad=10, recibida=10, precio_neto=1000
    )
    url = reverse("cuentas_proveedores")
    datos = {
        "accion": "factura",
        "factura-orden": orden.pk,
        "factura-folio": 42,
        "factura-fecha": hoy.isoformat(),
        "factura-vence": (hoy + timedelta(days=30)).isoformat(),
        "factura-neto": "10000",
        "factura-clave": uuid4(),
    }
    assert client.post(url, datos).status_code == 302
    factura = FacturaProveedor.objects.get()
    pago = {
        "accion": "pago",
        "pago-factura": factura.pk,
        "pago-monto_neto": "3500",
        "pago-referencia": "REF-2",
        "pago-clave": uuid4(),
    }
    for _ in range(2):
        assert client.post(url, pago).status_code == 302
    proveedor.refresh_from_db()
    assert proveedor.deuda_vigente == 6500 and factura.pagos.count() == 1


def test_tanda_y_retazo_usan_responsable_y_tarifa(client, dueno, pedido, despacho, crear_usuario):
    lote = despacho.lineas.get().lote
    operario = crear_usuario(rol=Rol.OPERARIO)
    estacion = Estacion.objects.create(nombre="Corte", orden=1, responsable=operario)
    TiempoEstandar.objects.create(
        estacion=estacion,
        producto=lote.linea_pedido.variante.producto,
        minutos_100u=Decimal("30"),
        vigente_desde=timezone.localdate(),
    )
    inicio = timezone.localtime().replace(hour=8, minute=0, second=0, microsecond=0)
    for tipo, fecha in (("inicio", inicio), ("termino", inicio + timedelta(hours=1))):
        RegistroAvance.objects.create(
            lote=lote,
            estacion=estacion,
            usuario=operario,
            tipo=tipo,
            cantidad=3,
            clave_cliente=uuid4(),
            ocurrido_en=fecha,
        )
    url = reverse("produccion:retazos", args=[lote.codigo_qr])
    client.force_login(dueno)
    assert client.get(url).status_code == 403
    client.force_login(operario)
    datos = {"cantidad": "20.50", "destino": "Muestra", "clave": uuid4()}
    for _ in range(2):
        assert client.post(url, datos).status_code == 302
    assert Retazo.objects.get().cantidad == Decimal("20.50")
    client.force_login(dueno)
    assert (
        client.post(
            reverse("tarifas_laborales"),
            {
                "vigente_desde": inicio.date().isoformat(),
                "monto_hora": "6000.00",
            },
        ).status_code
        == 302
    )
    costo = client.get(reverse("ventas:costo_real", args=[pedido.numero]))
    assert "Mano de obra valorizada $6.000" in costo.content.decode()
    assert client.get(reverse("planificacion:gantt")).status_code == 200
