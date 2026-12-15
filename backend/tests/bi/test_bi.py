"""Pruebas del BI integrado: modelo, carga, conciliación, panel y rendimiento (HU-101, HU-102)."""

import time as reloj
from datetime import date, datetime, time, timedelta
from decimal import Decimal
from uuid import uuid4

import pytest
from django.db import connection
from django.db.migrations.executor import MigrationExecutor
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from django.utils import timezone

from apps.bi.carga import cargar
from apps.bi.conciliacion import conciliar
from apps.bi.consultas import FiltroBI, datos_panel, serie_ventas_mensuales
from apps.bi.models import (
    CargaBI,
    CodigoAreaBI,
    DimArea,
    EstadoCargaBI,
    HechoDespacho,
    HechoDocumento,
    HechoPago,
    HechoProduccion,
    HechoVenta,
    OrigenDato,
)
from apps.bi.tasks import cargar_nocturna
from apps.cuentas.models import Bitacora, Rol
from apps.facturacion.models import (
    DocumentoTributario,
    EstadoDocumento,
    EstadoPago,
    MedioPago,
    Pago,
    TipoDocumento,
)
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


def _sembrar_mes(dueno, empresa, variante, numero: int, dia: date, cantidad: int = 10) -> Pedido:
    instante = timezone.make_aware(datetime.combine(dia, time(12, 0)))
    pedido = Pedido.objects.create(
        numero=numero,
        cliente=empresa,
        canal=Canal.PORTAL,
        estado=EstadoPedido.ENTREGADO,
        fecha_comprometida=dia,
    )
    Pedido.objects.filter(pk=pedido.pk).update(creado_en=instante)
    linea = LineaPedido.objects.create(
        pedido=pedido,
        variante=variante,
        cantidad=cantidad,
        precio_neto=Decimal("1000"),
        cantidad_entregada=cantidad,
    )
    ot = OrdenTrabajo.objects.create(
        numero=numero,
        pedido=pedido,
        creada_por=dueno,
        estado=EstadoProduccion.TERMINADO,
        clave_operacion=uuid4(),
    )
    OrdenTrabajo.objects.filter(pk=ot.pk).update(creada_en=instante)
    lote = Lote.objects.create(
        orden=ot,
        linea_pedido=linea,
        posicion=1,
        cantidad=cantidad,
        estado=EstadoProduccion.TERMINADO,
    )
    lote_recibido(lote, usuario=dueno)
    despacho = Despacho.objects.create(
        pedido=pedido,
        fecha=dia,
        medio=MedioDespacho.RETIRO,
        bultos=1,
        estado=EstadoDespacho.ENTREGADO,
        validacion=ValidacionDespacho.RECEPCION,
        resuelto_en=instante + timedelta(hours=6),
        clave_operacion=uuid4(),
        creado_por=dueno,
    )
    LineaDespacho.objects.create(despacho=despacho, lote=lote, cantidad=cantidad)
    neto = cantidad * 1000
    iva = int(neto * Decimal("0.19"))
    total = neto + iva
    DocumentoTributario.objects.create(
        despacho=despacho,
        tipo=TipoDocumento.FACTURA,
        estado=EstadoDocumento.EMITIDO,
        folio=50000 + numero,
        neto=neto,
        iva=iva,
        total=total,
        detalle={},
        ambiente="falso",
        fecha_emision=dia,
        siguiente_envio=instante,
    )
    Pago.objects.create(
        pedido=pedido,
        medio=MedioPago.TRANSFERENCIA,
        monto=Decimal(total),
        estado=EstadoPago.AUTORIZADO,
        pagado_en=instante + timedelta(hours=12),
    )
    return pedido


def test_carga_idempotente_conciliacion_cero_y_hechos_i16(
    crear_usuario, con_totp, empresa, variante
):
    """T15.2 y T15.3: recarga sin duplicados, hechos I16 (recepción/horas) y conciliación = 0."""
    dueno = con_totp(crear_usuario(rol=Rol.DUENO))
    dia = date(2026, 10, 15)
    _sembrar_mes(dueno, empresa, variante, 1501, dia, cantidad=20)
    _sembrar_mes(dueno, empresa, variante, 1502, dia + timedelta(days=2), cantidad=30)

    clave = uuid4()
    c1 = cargar(desde=date(2026, 10, 1), hasta=date(2026, 10, 31), clave=clave, usuario=dueno)
    assert c1.estado == EstadoCargaBI.COMPLETADA
    assert c1.version == 1
    assert c1.filas_por_hecho["ventas"] == 2
    assert c1.filas_por_hecho["despachos"] == 2
    assert c1.filas_por_hecho["documentos"] == 2
    assert c1.filas_por_hecho["pagos"] == 2
    assert c1.filas_por_hecho["produccion"] == 2
    assert Bitacora.objects.filter(accion="ejecutar_carga_bi", entidad_id=c1.pk).exists()

    # Hechos I16: recepción de Bodega y horas de flujo presentes.
    hecho_d = HechoDespacho.objects.first()
    assert hecho_d is not None
    assert hecho_d.unidades_recibidas_bodega > 0
    assert hecho_d.validacion_bodega == ValidacionDespacho.RECEPCION
    assert hecho_d.horas_flujo == Decimal("6.00")

    hecho_p = HechoProduccion.objects.first()
    assert hecho_p is not None
    assert hecho_p.unidades_recibidas_bodega == hecho_p.unidades_plan

    # Idempotencia por clave.
    c1_reintento = cargar(desde=date(2026, 10, 1), hasta=date(2026, 10, 31), clave=clave)
    assert c1_reintento.pk == c1.pk

    # Recarga con nueva clave sobre la misma ventana reemplaza hechos sin duplicarlos.
    c2 = cargar(desde=date(2026, 10, 1), hasta=date(2026, 10, 31), clave=uuid4())
    assert c2.version == 2
    assert HechoVenta.objects.count() == 2
    assert HechoDocumento.objects.count() == 2
    assert HechoPago.objects.count() == 2

    # CA-101.3: conciliación con diferencia 0 en montos y 0 en unidades.
    res = conciliar(desde=date(2026, 10, 1), hasta=date(2026, 10, 31))
    assert res.conciliado is True
    assert res.diferencias == []
    assert res.ventas_netas_bi == res.ventas_netas_fuente == 50000
    assert res.unidades_bi == res.unidades_fuente == 50
    assert res.pagos_bi == res.pagos_fuente == 59500

    # CA-101.6: serie mensual desde BI coincide con los totales de pedidos.
    serie = serie_ventas_mensuales(desde=date(2026, 10, 1), hasta=date(2026, 10, 31))
    assert serie == [{"periodo": "2026-10", "unidades": 50, "neto": 50000}]


def test_tarea_nocturna_eager_y_boton_actualizar_ahora(
    client, crear_usuario, con_totp, empresa, variante
):
    """T15.4: tarea Celery cargar_nocturna en modo eager y botón Actualizar ahora del dueño."""
    dueno = con_totp(crear_usuario(rol=Rol.DUENO))
    finanzas = con_totp(crear_usuario(rol=Rol.FINANZAS))
    hoy = timezone.localdate()
    _sembrar_mes(dueno, empresa, variante, 1510, hoy, cantidad=10)

    carga_id = cargar_nocturna.delay().get()
    assert CargaBI.objects.filter(pk=carga_id, estado=EstadoCargaBI.COMPLETADA).exists()
    # Reintento el mismo día devuelve la misma carga (idempotente).
    assert cargar_nocturna.delay().get() == carga_id

    # Solo el dueño puede presionar «Actualizar ahora».
    client.force_login(finanzas)
    assert client.post(reverse("bi:actualizar")).status_code == 403

    client.force_login(dueno)
    resp = client.post(reverse("bi:actualizar"), {"clave": str(uuid4())}, follow=True)
    assert resp.status_code == 200
    assert "BI actualizado" in resp.content.decode()


def test_panel_bi_permisos_por_area_csv_y_redirecciones_301(
    client, crear_usuario, con_totp, empresa, variante
):
    """T15.6 y T15.7: pestañas, filtros en URL, CSV, aislamiento por rol y 301."""
    dueno = con_totp(crear_usuario(rol=Rol.DUENO))
    comercial = crear_usuario(rol=Rol.JEFE_COMERCIAL)
    bodega = crear_usuario(rol=Rol.JEFE_BODEGA)
    produccion = crear_usuario(rol=Rol.JEFE_PRODUCCION)
    finanzas = con_totp(crear_usuario(rol=Rol.FINANZAS))
    admin = con_totp(crear_usuario(rol=Rol.ADMINISTRACION))
    operario = crear_usuario(rol=Rol.OPERARIO)

    hoy = timezone.localdate()
    _sembrar_mes(dueno, empresa, variante, 1520, hoy, cantidad=12)
    cargar(desde=hoy - timedelta(days=30), hasta=hoy, clave=uuid4())

    url = reverse("bi:panel")
    # Dueño ve las 5 pestañas y puede exportar CSV.
    client.force_login(dueno)
    resp = client.get(url, {"area": CodigoAreaBI.GENERAL})
    assert resp.status_code == 200
    assert len(resp.context["pestanas"]) == 5

    csv_resp = client.get(
        url, {"area": CodigoAreaBI.COMERCIAL, "formato": "csv", "tabla": "ventas"}
    )
    assert csv_resp.status_code == 200
    assert "text/csv" in csv_resp["Content-Type"]
    assert "Unidades;Neto (CLP)" in csv_resp.content.decode("utf-8-sig")

    # CA-102.5: redirecciones 301 de las rutas antiguas.
    r301_a = client.get(reverse("analisis_redirigir_bi"))
    assert r301_a.status_code == 301
    assert "area=general" in r301_a["Location"]
    r301_i = client.get(reverse("indicadores_redirigir_bi"))
    assert r301_i.status_code == 301
    assert "area=produccion" in r301_i["Location"]

    # CA-102.4: cada jefe ve solo su área y recibe 403 en las demás.
    areas_por_usuario = (
        (comercial, CodigoAreaBI.COMERCIAL, CodigoAreaBI.FINANZAS),
        (bodega, CodigoAreaBI.BODEGA, CodigoAreaBI.COMERCIAL),
        (produccion, CodigoAreaBI.PRODUCCION, CodigoAreaBI.BODEGA),
        (finanzas, CodigoAreaBI.FINANZAS, CodigoAreaBI.PRODUCCION),
    )
    for usuario, permitida, prohibida in areas_por_usuario:
        client.force_login(usuario)
        ok = client.get(url, {"area": permitida})
        assert ok.status_code == 200
        assert [p["codigo"] for p in ok.context["pestanas"]] == [permitida]
        assert client.get(url, {"area": prohibida}).status_code == 403
        assert client.get(url, {"area": CodigoAreaBI.GENERAL}).status_code == 403

    # Administración y Operario no tienen acceso al BI.
    for sin_acceso in (admin, operario):
        client.force_login(sin_acceso)
        assert client.get(url).status_code == 403


def test_rendimiento_bi_24_meses_bajo_un_segundo_y_medio_sin_n_mas_uno(
    client, crear_usuario, con_totp, empresa, variante
):
    """T15.8 y CA-102.6: con 24 meses de datos, /bi/ responde p95 < 1,5 s y en consultas fijas."""
    dueno = con_totp(crear_usuario(rol=Rol.DUENO))
    base = date(2024, 11, 15)
    for idx in range(24):
        mes_total = (base.year * 12 + (base.month - 1)) + idx
        dia = date(mes_total // 12, mes_total % 12 + 1, 15)
        _sembrar_mes(dueno, empresa, variante, 2000 + idx, dia, cantidad=10 + idx)

    cargar(desde=date(2024, 11, 1), hasta=date(2026, 10, 31), clave=uuid4())

    filtro = FiltroBI(desde=date(2024, 11, 1), hasta=date(2026, 10, 31), area=CodigoAreaBI.GENERAL)
    with CaptureQueriesContext(connection) as consultas:
        datos = datos_panel(filtro)
    assert len(datos["ventas_mes"]) == 24
    assert len(consultas) <= 12

    client.force_login(dueno)
    url = reverse("bi:panel")
    tiempos: list[float] = []
    for _ in range(10):
        t0 = reloj.perf_counter()
        resp = client.get(
            url, {"area": CodigoAreaBI.GENERAL, "desde": "2024-11-01", "hasta": "2026-10-31"}
        )
        tiempos.append(reloj.perf_counter() - t0)
        assert resp.status_code == 200
    tiempos.sort()
    p95 = tiempos[int(len(tiempos) * 0.95) - 1]
    assert p95 < 1.5, f"p95={p95:.3f}s >= 1.5s"


@pytest.mark.django_db(transaction=True)
@pytest.mark.usefixtures("restaurar_migraciones")
def test_migracion_bi_0001_es_reversible():
    """T15.1: la migración bi.0001_initial se revierte y vuelve a aplicar con las 5 áreas."""
    executor = MigrationExecutor(connection)
    app = "bi"

    executor.migrate([(app, None)])
    assert "bi_hechoventa" not in set(connection.introspection.table_names())

    executor = MigrationExecutor(connection)
    executor.migrate([(app, "0001_initial")])
    assert "bi_hechoventa" in set(connection.introspection.table_names())
    assert DimArea.objects.count() == 5
    assert OrigenDato.REAL in OrigenDato.values
