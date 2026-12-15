"""D-38: el consumidor paga y recibe boleta por precio con IVA por correa × cantidad."""

from decimal import Decimal
from uuid import uuid4

import pytest
from django.core.exceptions import ValidationError
from django.utils import timezone
from hypothesis import given
from hypothesis import strategies as st

from apps.catalogo.services import con_iva, neto_desde_total, total_consumidor
from apps.cuentas.models import Rol
from apps.facturacion.documentos import montos_entrega, solicitar_documento
from apps.facturacion.models import DocumentoTributario, TipoDocumento
from apps.produccion.services import generar_orden
from apps.ventas.cobranza import saldos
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

# Neto con decimales cuyo precio publicado es $10.000: 8.403 × 1,19 = 9.999,57.
NETO = Decimal("8403.00")


def test_total_por_correa_no_por_neto_total():
    # Sobre el neto total serían $39.998; el cliente ve 4 × $10.000.
    assert con_iva(4 * NETO) == 39_998
    assert total_consumidor([(4, NETO)]) == 40_000
    assert neto_desde_total(Decimal(40_000)) == 33_613


@given(
    st.lists(
        st.tuples(
            st.integers(min_value=1, max_value=500),
            st.decimals(min_value=1, max_value=200_000, places=2),
        ),
        min_size=1,
        max_size=5,
    )
)
def test_neto_mas_iva_siempre_es_lo_cobrado(lineas):
    total = total_consumidor(lineas)
    neto = neto_desde_total(total)
    assert 0 < neto <= total
    assert neto + (total - neto) == total
    # El IVA desprendido no se aleja más de un peso del 19 % del neto.
    assert abs((total - neto) - neto * Decimal("0.19")) <= 1


@pytest.fixture
def dueno(crear_usuario, con_totp):
    return con_totp(crear_usuario(rol=Rol.DUENO))


def _entregas(dueno, cliente, variante, partes):
    pedido = Pedido.objects.create(
        numero=321,
        cliente=cliente,
        creado_por=dueno,
        canal=Canal.TIENDA,
        estado=EstadoPedido.CONFIRMADO,
    )
    LineaPedido.objects.create(
        pedido=pedido, variante=variante, cantidad=sum(partes), precio_neto=NETO
    )
    orden = generar_orden(usuario=dueno, numero_pedido=321, maximo=sum(partes), clave=uuid4())
    despachos = []
    for cantidad in partes:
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
        LineaDespacho.objects.create(despacho=despacho, lote=orden.lotes.get(), cantidad=cantidad)
        despachos.append(despacho)
    return pedido, despachos


@pytest.mark.django_db
def test_boletas_de_entregas_parciales_suman_lo_cobrado(dueno, consumidor, variante):
    pedido, despachos = _entregas(dueno, consumidor, variante, [1, 3])
    boletas = [
        solicitar_documento(dueno, pedido.numero, despacho_id=d.pk, clave=uuid4())
        for d in despachos
    ]
    assert {b.tipo for b in boletas} == {TipoDocumento.BOLETA}
    assert [b.total for b in boletas] == [10_000, 30_000]
    assert sum(b.total for b in boletas) == total_consumidor([(4, NETO)]) == 40_000
    for boleta in boletas:
        assert boleta.neto + boleta.iva == boleta.total
        dte = boleta.detalle["dte"]
        # Detalle con IVA incluido: sin IndMntNeto y con el precio publicado por correa.
        assert "IndMntNeto" not in dte["Encabezado"]["IdDoc"]
        assert dte["Detalle"][0]["PrcItem"] == 10_000
        assert sum(linea["MontoItem"] for linea in dte["Detalle"]) == boleta.total
        assert dte["Encabezado"]["Totales"]["MntTotal"] == boleta.total
    assert (boletas[1].neto, boletas[1].iva) == (25_210, 4_790)
    # La cobranza parte del mismo total que la boleta y el checkout.
    assert saldos(pedido)[0] == 40_000
    assert montos_entrega(consumidor, [("x", 4, NETO)]).total == 40_000


@pytest.mark.django_db
def test_la_factura_de_empresa_no_cambia(dueno, empresa, variante):
    empresa.rut = "10000013-K"
    empresa.giro = "Venta de accesorios"
    empresa.direccion = "Calle Uno 123"
    empresa.ciudad = "Chillán"
    empresa.save()
    pedido, despachos = _entregas(dueno, empresa, variante, [4])
    factura = solicitar_documento(dueno, pedido.numero, despacho_id=despachos[0].pk, clave=uuid4())
    assert factura.tipo == TipoDocumento.FACTURA
    # Neto primero: 4 × 8.403 = 33.612 y su IVA redondeado.
    assert (factura.neto, factura.iva, factura.total) == (33_612, 6_386, 39_998)
    assert montos_entrega(empresa, [("x", 4, NETO)]).total == 39_998


def _emitida(documento):
    from apps.facturacion.models import EstadoDocumento

    documento.estado = EstadoDocumento.EMITIDO
    documento.folio = 1000 + documento.pk
    documento.save(update_fields=["estado", "folio"])
    return documento


@pytest.mark.django_db
def test_nota_de_credito_sobre_boleta_se_indica_con_iva_y_cuadra_al_peso(
    dueno, consumidor, variante
):
    from apps.facturacion.documentos import reintentar_documento
    from apps.facturacion.models import EstadoDocumento

    # Boleta de $10.500: neto 8.824. Antes, anular el neto completo daba $10.501.
    pedido, despachos = _entregas(dueno, consumidor, variante, [1])
    LineaPedido.objects.filter(pedido=pedido).update(precio_neto=Decimal("8823.53"))
    boleta = _emitida(
        solicitar_documento(dueno, pedido.numero, despacho_id=despachos[0].pk, clave=uuid4())
    )
    assert (boleta.neto, boleta.iva, boleta.total) == (8_824, 1_676, 10_500)

    def nota(monto, clave=None):
        return solicitar_documento(
            dueno,
            pedido.numero,
            despacho_id=despachos[0].pk,
            clave=clave or uuid4(),
            tipo=TipoDocumento.CREDITO,
            original_id=boleta.pk,
            monto=monto,
            motivo="Devolución",
        )

    parcial = nota(4_000)
    assert (parcial.neto, parcial.iva, parcial.total) == (3_361, 639, 4_000)
    with pytest.raises(ValidationError, match="supera el total de la boleta"):
        nota(6_501)
    resto = nota(6_500)
    # La anulación completa toma el neto y el IVA restantes: suma exactamente la boleta.
    assert (parcial.neto + resto.neto, parcial.iva + resto.iva) == (boleta.neto, boleta.iva)
    assert parcial.total + resto.total == boleta.total
    detalle = resto.detalle["dte"]
    assert detalle["Encabezado"]["Totales"]["MntTotal"] == 6_500
    assert detalle["Referencia"][0]["FolioRef"] == str(boleta.folio)
    # Reintentar una nota rechazada conserva sus montos y el tope por total.
    DocumentoTributario.objects.filter(pk=resto.pk).update(estado=EstadoDocumento.RECHAZADO)
    reintentar_documento(dueno, pedido.numero, resto.pk)
    resto.refresh_from_db()
    assert (resto.neto, resto.iva, resto.total) == (5_463, 1_037, 6_500)
