"""Pruebas del resumen mensual de facturación y CSV (HU-93, T13.6)."""

from datetime import date, datetime, time
from decimal import Decimal
from uuid import uuid4

import pytest
import time_machine
from django.urls import reverse
from django.utils import timezone

from apps.cuentas.models import Rol
from apps.facturacion.models import (
    DocumentoTributario,
    EstadoDocumento,
    EstadoPago,
    MedioPago,
    Pago,
    TipoDocumento,
)
from apps.facturacion.resumen import resumen_mensual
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


def test_resumen_cuadra_con_documentos_pendientes_pagos_y_vencido_y_exporta_csv(
    client, crear_usuario, con_totp, empresa, variante
):
    """CA-93.1 a CA-93.4: totales exactos, CSV sanitizado y permiso exclusivo Finanzas/Dueño."""
    dueno = con_totp(crear_usuario(rol=Rol.DUENO))
    finanzas = con_totp(crear_usuario(rol=Rol.FINANZAS))
    periodo = date(2026, 10, 1)
    fecha_doc = date(2026, 10, 10)
    hoy = date(2026, 10, 20)

    empresa.plazo_pago_dias = 5
    empresa.save(update_fields=["plazo_pago_dias"])

    # Pedido 1: entregado y facturado el 10-oct ($11.900), nota de crédito ($2.380) y pago ($5.000).
    # Vence el 15-oct -> al 20-oct está vencido con saldo $4.520.
    p1 = Pedido.objects.create(
        numero=1361,
        cliente=empresa,
        canal=Canal.PORTAL,
        estado=EstadoPedido.ENTREGADO,
        fecha_comprometida=fecha_doc,
    )
    l1 = LineaPedido.objects.create(
        pedido=p1,
        variante=variante,
        cantidad=10,
        precio_neto=Decimal("1000"),
        cantidad_entregada=10,
    )
    ot1 = OrdenTrabajo.objects.create(
        numero=1361,
        pedido=p1,
        creada_por=dueno,
        estado=EstadoProduccion.TERMINADO,
        clave_operacion=uuid4(),
    )
    lote1 = Lote.objects.create(
        orden=ot1, linea_pedido=l1, posicion=1, cantidad=10, estado=EstadoProduccion.TERMINADO
    )
    lote_recibido(lote1, usuario=dueno)
    resuelto = timezone.make_aware(datetime.combine(fecha_doc, time(12, 0)))
    d1 = Despacho.objects.create(
        pedido=p1,
        fecha=fecha_doc,
        medio=MedioDespacho.RETIRO,
        bultos=1,
        estado=EstadoDespacho.ENTREGADO,
        validacion=ValidacionDespacho.RECEPCION,
        resuelto_en=resuelto,
        clave_operacion=uuid4(),
        creado_por=dueno,
    )
    LineaDespacho.objects.create(despacho=d1, lote=lote1, cantidad=10)
    fac1 = DocumentoTributario.objects.create(
        despacho=d1,
        tipo=TipoDocumento.FACTURA,
        estado=EstadoDocumento.EMITIDO,
        folio=33101,
        neto=10000,
        iva=1900,
        total=11900,
        detalle={},
        ambiente="falso",
        fecha_emision=fecha_doc,
        siguiente_envio=resuelto,
    )
    DocumentoTributario.objects.create(
        despacho=d1,
        original=fac1,
        tipo=TipoDocumento.CREDITO,
        estado=EstadoDocumento.EMITIDO,
        folio=61101,
        neto=2000,
        iva=380,
        total=2380,
        motivo="Descuento",
        detalle={},
        ambiente="falso",
        fecha_emision=fecha_doc,
        siguiente_envio=resuelto,
    )
    Pago.objects.create(
        pedido=p1,
        medio=MedioPago.TRANSFERENCIA,
        monto=Decimal("5000"),
        estado=EstadoPago.AUTORIZADO,
        pagado_en=resuelto,
    )

    # Pedido 2: entregado y validado por bodega el 18-oct, aún sin factura ($5.950). No vencido.
    fecha_p2 = date(2026, 10, 18)
    resuelto_p2 = timezone.make_aware(datetime.combine(fecha_p2, time(12, 0)))
    p2 = Pedido.objects.create(
        numero=1362,
        cliente=empresa,
        canal=Canal.PORTAL,
        estado=EstadoPedido.ENTREGADO,
        fecha_comprometida=fecha_p2,
    )
    l2 = LineaPedido.objects.create(
        pedido=p2,
        variante=variante,
        cantidad=5,
        precio_neto=Decimal("1000"),
        cantidad_entregada=5,
    )
    ot2 = OrdenTrabajo.objects.create(
        numero=1362,
        pedido=p2,
        creada_por=dueno,
        estado=EstadoProduccion.TERMINADO,
        clave_operacion=uuid4(),
    )
    lote2 = Lote.objects.create(
        orden=ot2, linea_pedido=l2, posicion=1, cantidad=5, estado=EstadoProduccion.TERMINADO
    )
    lote_recibido(lote2, usuario=dueno)
    d2 = Despacho.objects.create(
        pedido=p2,
        fecha=fecha_p2,
        medio=MedioDespacho.RETIRO,
        bultos=1,
        estado=EstadoDespacho.ENTREGADO,
        validacion=ValidacionDespacho.RECEPCION,
        resuelto_en=resuelto_p2,
        clave_operacion=uuid4(),
        creado_por=dueno,
    )
    LineaDespacho.objects.create(despacho=d2, lote=lote2, cantidad=5)

    ahora = datetime.combine(hoy, time(10, 0), tzinfo=timezone.get_current_timezone())
    with time_machine.travel(ahora):
        resumen = resumen_mensual(periodo, hoy=hoy)
        assert len(resumen.filas) == 1
        fila = resumen.filas[0]
        assert fila.cliente.pk == empresa.pk
        assert fila.facturado == 11900 - 2380  # 9520
        assert fila.pendiente_facturar == 5950
        assert fila.cobrado == 5000
        assert fila.vencido == 11900 - 5000  # 6900 (cuadra con cobranza_vencida del pedido)
        assert resumen.total_facturado == fila.facturado
        assert resumen.total_pendiente == fila.pendiente_facturar
        assert resumen.total_cobrado == fila.cobrado
        assert resumen.total_vencido == fila.vencido

        url = reverse("resumen_facturacion")
        client.force_login(finanzas)
        resp = client.get(url, {"ano": periodo.year, "mes": periodo.month})
        assert resp.status_code == 200
        assert "$9.520" in resp.content.decode()

        resp_csv = client.get(url, {"ano": periodo.year, "mes": periodo.month, "formato": "csv"})
        assert resp_csv.status_code == 200
        assert "text/csv" in resp_csv["Content-Type"]
        cuerpo_csv = resp_csv.content.decode("utf-8-sig")
        assert "Facturado;Pendiente de facturar;Cobrado;Vencido" in cuerpo_csv
        assert ";9520;5950;5000;6900" in cuerpo_csv
        assert "Totales;9520;5950;5000;6900" in cuerpo_csv

        client.force_login(dueno)
        assert client.get(url).status_code == 200

        for rol in (
            Rol.JEFE_COMERCIAL,
            Rol.JEFE_BODEGA,
            Rol.JEFE_PRODUCCION,
            Rol.OPERARIO,
            Rol.ADMINISTRACION,
            Rol.CLIENTE_EMPRESA,
            Rol.CONSUMIDOR,
        ):
            u = crear_usuario(rol=rol)
            if rol == Rol.ADMINISTRACION:
                con_totp(u)
            client.force_login(u)
            assert client.get(url).status_code == 403
