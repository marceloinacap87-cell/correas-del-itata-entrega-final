"""Conservación del caso, dinero, aislamiento e idempotencia del histórico sintético."""

from collections import Counter
from datetime import date
from io import StringIO
from unittest.mock import patch

import pytest
from django.core.exceptions import ValidationError
from django.core.management import CommandError, call_command
from django.db.models import Sum
from django.test import RequestFactory
from django.utils import timezone

from apps.catalogo.models import Material
from apps.cuentas.management.commands.cargar_caso import DEMANDA_POR_ANO
from apps.cuentas.models import Bitacora
from apps.facturacion.documentos import montos_entrega
from apps.facturacion.exportaciones import exportar
from apps.facturacion.models import DocumentoTributario, Pago
from apps.inventario.models import MovimientoInventario, Reserva
from apps.notificaciones.models import EventoNotificacion
from apps.produccion.models import Lote, OrdenTrabajo, RegistroAvance
from apps.sitio import historico_demo as historico
from apps.ventas.models import Cliente, EstadoPedido, Pedido


def test_plan_conserva_demanda_y_no_usa_proyecciones():
    plan = historico.plan_historico()
    cantidades = Counter()
    campanas = set()
    for pedido in plan:
        assert pedido.registrado < pedido.entregado < timezone.localdate()
        assert pedido.entregado.month == pedido.periodo.month
        assert pedido.entregado.year == pedido.periodo.year
        assert pedido.cantidad >= (1 if pedido.consumidor else 50)
        if not pedido.cancelado:
            cantidades[pedido.periodo] += pedido.cantidad
            campanas.add(pedido.campana)
    assert len(cantidades) == 24
    assert min(cantidades) == date(2024, 11, 1)
    assert max(cantidades) == date(2026, 10, 1)
    for mes, total in cantidades.items():
        assert total == DEMANDA_POR_ANO[mes.year][mes.month - 1]
    assert {"Fiestas Patrias", "Navidad", "CyberDay", "Black Friday", "Día del Padre"} <= campanas
    assert len({p.clave for p in plan}) == len(plan)
    assert plan == historico.plan_historico()


def test_rechaza_futuro_y_mes_sin_datos():
    config = historico.configuracion()
    config["fin"] = "2026-12-31"
    with pytest.raises(ValidationError, match="futuras"):
        historico.plan_historico(config)


@pytest.mark.django_db
@pytest.mark.parametrize("marca", [False, True])
def test_comando_no_admite_base_habitual(settings, marca):
    settings.ES_DEMO_LOCAL = marca
    with pytest.raises(CommandError, match="base separada"):
        call_command("cargar_historico_demo", stdout=StringIO())
    assert not Pedido.objects.exists()


@pytest.fixture
def caso(db):
    call_command("cargar_caso", forzar=True, stdout=StringIO())
    with patch.object(historico, "exigir_base_demo"):
        yield historico.plan_historico()


def test_importacion_completa_cuadra_y_repetir_no_altera(caso):
    iniciales = list(Pedido.objects.values())
    stock = list(Material.objects.values_list("pk", "stock_fisico"))
    nuevos = historico.importar_historico(caso)
    assert nuevos == len(caso)
    assert list(Pedido.objects.filter(pk__in=[p["id"] for p in iniciales]).values()) == iniciales
    assert list(Material.objects.values_list("pk", "stock_fisico")) == stock
    assert not MovimientoInventario.objects.exists()
    assert not Reserva.objects.exists()
    assert not RegistroAvance.objects.exists()
    assert not EventoNotificacion.objects.exists()
    assert Bitacora.objects.filter(accion="importar_historico_demo").count() == nuevos
    por_mes = Counter()
    for doc in DocumentoTributario.objects.select_related("despacho__pedido__cliente"):
        pedido = doc.despacho.pedido
        lineas = list(pedido.lineas.select_related("variante__producto"))
        montos = montos_entrega(
            pedido.cliente,
            [(str(linea.variante), linea.cantidad, linea.precio_neto) for linea in lineas],
        )
        assert (doc.neto, doc.iva, doc.total) == (montos.neto, montos.iva, montos.total)
        assert doc.neto + doc.iva == doc.total == pedido.pagos.get().monto
        assert doc.ambiente == "falso" and doc.detalle["simulacion"]
        assert all(linea.cantidad == linea.cantidad_entregada for linea in lineas)
        assert pedido.creado_en < pedido.orden_trabajo.creada_en <= doc.despacho.resuelto_en
        assert doc.fecha_emision == timezone.localdate(doc.despacho.resuelto_en)
        assert pedido.pagos.get().pagado_en >= doc.despacho.resuelto_en
        entregadas = doc.despacho.lineas.aggregate(total=Sum("cantidad"))["total"]
        assert entregadas == sum(linea.cantidad for linea in lineas)
        por_mes[doc.fecha_emision.replace(day=1)] += entregadas
    assert len(por_mes) == 24
    for mes, total in por_mes.items():
        assert total == DEMANDA_POR_ANO[mes.year][mes.month - 1]
    for pedido in Pedido.objects.filter(estado=EstadoPedido.CANCELADO):
        assert not pedido.pagos.exists() and not pedido.despachos.exists()
        assert not pedido.lineas.filter(cantidad_entregada__gt=0).exists()
    modelos = [Pedido, OrdenTrabajo, Lote, Pago, DocumentoTributario, Bitacora, Cliente]
    conteos = [m.objects.count() for m in modelos]
    assert historico.importar_historico(caso) == 0
    assert conteos == [m.objects.count() for m in modelos]
    # La exportación existente debe poder leer estos documentos sin un formato especial.
    request = RequestFactory().get("/", {"ano": 2025, "mes": 9})
    request.user = Pedido.objects.first().creado_por
    respuesta = exportar(request)
    assert respuesta.status_code == 200
    assert b"falso" in respuesta.content


def test_fallo_revierte_toda_la_importacion(caso):
    anteriores = Pedido.objects.count()
    with (
        patch.object(historico, "_cerrar_venta", side_effect=ValueError("fallo de prueba")),
        pytest.raises(ValueError, match="fallo de prueba"),
    ):
        historico.importar_historico(caso)
    assert Pedido.objects.count() == anteriores
    assert not Cliente.objects.filter(codigo="HDEMO-CONS").exists()
    assert not DocumentoTributario.objects.exists()
    assert not Bitacora.objects.filter(accion="importar_historico_demo").exists()


def test_simular_no_escribe(caso):
    anteriores = Pedido.objects.count()
    salida = StringIO()
    with patch("apps.sitio.management.commands.cargar_historico_demo.exigir_base_demo"):
        call_command("cargar_historico_demo", simular=True, stdout=salida)
    assert "Sin cambios" in salida.getvalue()
    assert Pedido.objects.count() == anteriores
