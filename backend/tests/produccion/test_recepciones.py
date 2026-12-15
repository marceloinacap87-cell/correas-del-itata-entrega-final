"""Pruebas de recepción de producto terminado en Bodega y despacho (HU-106, T16.9 y T16.10)."""

from concurrent.futures import ThreadPoolExecutor
from decimal import Decimal
from threading import Barrier
from uuid import uuid4

import pytest
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import connection, connections
from django.db.migrations.executor import MigrationExecutor
from django.urls import reverse

from apps.catalogo.models import Material, TipoMaterial, Unidad
from apps.cuentas.models import Bitacora, Rol
from apps.flujo.bandejas import por_atender
from apps.flujo.etapas import Etapa
from apps.flujo.trazabilidad import linea_de_tiempo
from apps.inventario.models import MovimientoInventario
from apps.notificaciones.models import Aviso, Recepcion
from apps.notificaciones.services import procesar_pendientes
from apps.planificacion.models import Estacion
from apps.produccion.avances import registrar_avance
from apps.produccion.models import (
    Defecto,
    MotivoDiferenciaRecepcion,
    RecepcionLote,
)
from apps.produccion.recepciones import (
    recibidas_conformes,
    recibir_lote,
)
from apps.produccion.services import generar_orden
from apps.ventas.despachos import registrar_despacho, saldos_despacho
from apps.ventas.models import Canal, Despacho, EstadoPedido, LineaPedido, MedioDespacho, Pedido

pytestmark = pytest.mark.django_db


@pytest.fixture
def escenario_recepcion(crear_usuario, con_totp, empresa, variante):
    dueno = con_totp(crear_usuario(rol=Rol.DUENO, nombre="Daniel Dueño"))
    bodega = crear_usuario(rol=Rol.JEFE_BODEGA, nombre="Berta Bodega")
    comercial = crear_usuario(rol=Rol.JEFE_COMERCIAL, nombre="Camila Comercial")
    operario = crear_usuario(rol=Rol.OPERARIO, nombre="Óscar Operario")

    corte = Estacion.objects.create(nombre="Corte", orden=1, responsable=operario)
    costura = Estacion.objects.create(nombre="Costura", orden=2, responsable=operario)
    material = Material.objects.create(
        codigo="CU-106",
        nombre="Cuero HU106",
        tipo=TipoMaterial.CUERO,
        unidad=Unidad.PIEL,
        stock_fisico=Decimal("15.00"),
    )

    pedido = Pedido.objects.create(
        numero=1060,
        cliente=empresa,
        creado_por=comercial,
        canal=Canal.PORTAL,
        estado=EstadoPedido.CONFIRMADO,
    )
    LineaPedido.objects.create(
        pedido=pedido, variante=variante, cantidad=50, precio_neto=Decimal("10000")
    )
    orden = generar_orden(usuario=dueno, numero_pedido=pedido.numero, maximo=50, clave=uuid4())
    lote = orden.lotes.get()

    for estacion in (corte, costura):
        for tipo in ("inicio", "termino"):
            registrar_avance(
                usuario=operario,
                codigo=lote.codigo_qr,
                estacion_id=estacion.pk,
                tipo=tipo,
                cantidad=50,
                clave=uuid4(),
            )
    lote.refresh_from_db()
    return {
        "dueno": dueno,
        "bodega": bodega,
        "comercial": comercial,
        "operario": operario,
        "material": material,
        "pedido": pedido,
        "orden": orden,
        "lote": lote,
    }


def test_lote_terminado_aparece_en_bandeja_bodega_y_recepcion_es_idempotente_sin_tocar_inventario(
    client, escenario_recepcion
):
    """CA-106.1, CA-106.3, CA-106.5 y CA-106.7: bandeja, recepción idempotente y saldo."""
    bodega = escenario_recepcion["bodega"]
    comercial = escenario_recepcion["comercial"]
    material = escenario_recepcion["material"]
    pedido = escenario_recepcion["pedido"]
    lote = escenario_recepcion["lote"]

    # CA-106.1: el lote terminado aparece en la bandeja del jefe de bodega como Por recibir.
    tareas = por_atender(bodega)
    assert any(t.etapa == Etapa.RECEPCION and "Por recibir" in t.detalle for t in tareas)

    # CA-106.3: antes de recibir en bodega, terminadas=50 pero disponibles=0 (recibidas=0).
    (saldo_antes,) = saldos_despacho(pedido)
    assert saldo_antes.terminadas == 50
    assert saldo_antes.recibidas == 0
    assert saldo_antes.disponibles == 0

    with pytest.raises(ValidationError, match="solo 0 correas recibidas conformes"):
        registrar_despacho(
            usuario=comercial,
            numero=pedido.numero,
            cantidades={lote.pk: 1},
            medio=MedioDespacho.RETIRO,
            bultos=1,
            guia="",
            seguimiento="",
            clave=uuid4(),
        )

    # CA-106.7: recepción idempotente por clave.
    clave = uuid4()
    recepcion = recibir_lote(
        usuario=bodega,
        lote_id=lote.pk,
        conformes=50,
        motivo="Contadas y embaladas en bodega",
        clave=clave,
    )
    reintento = recibir_lote(
        usuario=bodega,
        lote_id=lote.pk,
        conformes=50,
        motivo="Contadas y embaladas en bodega",
        clave=clave,
    )
    assert reintento.pk == recepcion.pk
    assert RecepcionLote.objects.filter(lote=lote).count() == 1
    assert recibidas_conformes(lote) == 50

    with pytest.raises(ValidationError, match="clave ya fue utilizada"):
        recibir_lote(
            usuario=bodega,
            lote_id=lote.pk,
            conformes=40,
            clave=clave,
        )

    # CA-106.5: el inventario de materiales no cambia.
    material.refresh_from_db()
    assert material.stock_fisico == Decimal("15.00")
    assert not MovimientoInventario.objects.exists()

    # Sale de la bandeja de Bodega, avisa a Comercial y habilita el saldo despachable.
    assert not any(t.etapa == Etapa.RECEPCION for t in por_atender(bodega))
    (saldo_despues,) = saldos_despacho(pedido)
    assert saldo_despues.recibidas == 50
    assert saldo_despues.disponibles == 50

    procesar_pendientes(limite=20)
    aviso = Aviso.objects.filter(tipo="lote_recibido", pedido=pedido).first()
    assert aviso is not None
    assert Recepcion.objects.for_user(comercial).filter(aviso=aviso).exists()

    hitos = {h.clave: h for h in linea_de_tiempo(pedido, bodega)}
    assert hitos["recepcion"].estado == "completado"
    assert hitos["recepcion"].responsable == "Berta Bodega"


def test_diferencia_con_faltante_o_defecto_y_correccion_sin_borrar_registros(
    escenario_recepcion,
):
    """CA-106.2 y CA-106.5: diferencia exige motivo, defecto crea Defecto y corrección suma fila."""
    bodega = escenario_recepcion["bodega"]
    lote = escenario_recepcion["lote"]
    pedido = escenario_recepcion["pedido"]

    # Diferencia sin motivo_diferencia -> error.
    with pytest.raises(ValidationError, match="faltante o a un defecto"):
        recibir_lote(
            usuario=bodega,
            lote_id=lote.pk,
            conformes=45,
            diferencia=5,
            clave=uuid4(),
        )

    # Superar lo terminado (50) -> error.
    with pytest.raises(ValidationError, match="supera las 50 correas terminadas"):
        recibir_lote(
            usuario=bodega,
            lote_id=lote.pk,
            conformes=48,
            diferencia=3,
            motivo_diferencia=MotivoDiferenciaRecepcion.FALTANTE,
            clave=uuid4(),
        )

    # Recepción con 46 conformes y 4 con defecto -> crea registro Defecto (CA-106.2).
    rec_inicial = recibir_lote(
        usuario=bodega,
        lote_id=lote.pk,
        conformes=46,
        diferencia=4,
        motivo_diferencia=MotivoDiferenciaRecepcion.DEFECTO,
        motivo="Costura suelta en 4 correas",
        clave=uuid4(),
    )
    assert rec_inicial.defecto is not None
    assert Defecto.objects.filter(pk=rec_inicial.defecto_id, lote=lote, cantidad=4).exists()
    assert Bitacora.objects.filter(
        accion="registrar_defecto", entidad_id=rec_inicial.defecto_id
    ).exists()
    assert recibidas_conformes(lote) == 46
    (saldo,) = saldos_despacho(pedido)
    assert saldo.disponibles == 46

    # CA-106.5: una corrección es una fila nueva con motivo obligatorio; no borra ni edita.
    with pytest.raises(ValidationError, match="motivo de la corrección"):
        recibir_lote(
            usuario=bodega,
            lote_id=lote.pk,
            conformes=2,
            diferencia=-2,
            corrige_id=rec_inicial.pk,
            motivo="   ",
            clave=uuid4(),
        )

    rec_correccion = recibir_lote(
        usuario=bodega,
        lote_id=lote.pk,
        conformes=2,
        diferencia=-2,
        corrige_id=rec_inicial.pk,
        motivo="2 correas reparadas y aceptadas en reconteo",
        clave=uuid4(),
    )
    assert rec_correccion.corrige_id == rec_inicial.pk
    rec_inicial.refresh_from_db()
    assert rec_inicial.conformes == 46 and rec_inicial.diferencia == 4
    assert RecepcionLote.objects.filter(lote=lote).count() == 2
    assert recibidas_conformes(lote) == 48
    (saldo_corregido,) = saldos_despacho(pedido)
    assert saldo_corregido.disponibles == 48


def test_pantalla_recepciones_y_despacho_por_jefe_de_bodega(
    client, escenario_recepcion, crear_usuario
):
    """CA-106.4 y CA-106.6: pantalla /bodega/recepciones/ y despacho por Jefe de bodega."""
    bodega = escenario_recepcion["bodega"]
    operario = escenario_recepcion["operario"]
    pedido = escenario_recepcion["pedido"]
    lote = escenario_recepcion["lote"]

    # Operario y Jefe de producción no pueden recibir en bodega.
    jefe_prod = crear_usuario(rol=Rol.JEFE_PRODUCCION)
    for no_autorizado in (operario, jefe_prod):
        with pytest.raises(PermissionDenied):
            recibir_lote(
                usuario=no_autorizado,
                lote_id=lote.pk,
                conformes=10,
                clave=uuid4(),
            )
        client.force_login(no_autorizado)
        assert client.get(reverse("recepciones_bodega")).status_code == 403

    # Jefe de bodega recibe 35 conformes desde /bodega/recepciones/.
    client.force_login(bodega)
    html = client.get(reverse("recepciones_bodega")).content.decode()
    assert f'data-lote-por-recibir="{lote.pk}"' in html

    respuesta = client.post(
        reverse("recepciones_bodega"),
        {
            "lote": lote.pk,
            "conformes": 35,
            "diferencia": 0,
            "motivo": "Primera entrega parcial a bodega",
            "clave": str(uuid4()),
        },
        follow=True,
    )
    assert respuesta.status_code == 200
    assert recibidas_conformes(lote) == 35

    # CA-106.4 y CA-106.6: Jefe de bodega puede despachar hasta las 35 recibidas conformes, no 36.
    url_desp = reverse("ventas:despachos", args=[pedido.numero])
    assert client.get(url_desp).status_code == 200
    campo = f"lote_{lote.pk}"
    Intento36 = client.post(
        url_desp,
        {"medio": "retiro", "bultos": 1, "clave": str(uuid4()), campo: 36},
    )
    assert "solo 35 correas" in Intento36.content.decode()
    assert not Despacho.objects.exists()

    ok_desp = client.post(
        url_desp,
        {"medio": "retiro", "bultos": 1, "clave": str(uuid4()), campo: 35},
    )
    assert ok_desp.status_code == 302
    despacho = Despacho.objects.get(pedido=pedido)
    assert despacho.creado_por == bodega


@pytest.mark.django_db(transaction=True)
@pytest.mark.skipif(connection.vendor != "postgresql", reason="Requiere bloqueo de filas real")
def test_dos_recepciones_simultaneas_del_mismo_lote_no_superan_lo_terminado(
    escenario_recepcion,
):
    """T16.9: 2 recepciones simultáneas de 30 sobre un lote de 50 terminado -> solo 1 prospera."""
    bodega = escenario_recepcion["bodega"]
    lote = escenario_recepcion["lote"]
    barrera = Barrier(2, timeout=10)

    def intentar() -> bool:
        try:
            barrera.wait()
            recibir_lote(
                usuario=bodega,
                lote_id=lote.pk,
                conformes=30,
                clave=uuid4(),
            )
        except ValidationError as error:
            assert "supera las 50 correas" in str(error)
            return False
        finally:
            connections.close_all()
        return True

    with ThreadPoolExecutor(max_workers=2) as hilos:
        resultados = [hilos.submit(intentar) for _ in range(2)]
        assert sum(futuro.result(timeout=15) for futuro in resultados) == 1
    assert recibidas_conformes(lote) == 30


@pytest.mark.django_db(transaction=True)
@pytest.mark.skipif(connection.vendor != "postgresql", reason="Requiere bloqueo de filas real")
def test_dos_despachos_simultaneos_no_superan_lo_recibido_conforme(
    escenario_recepcion,
):
    """CA-106.4 y T16.10: 2 despachos simultáneos de 25 sobre 40 recibidas -> solo 1 prospera."""
    bodega = escenario_recepcion["bodega"]
    pedido = escenario_recepcion["pedido"]
    lote = escenario_recepcion["lote"]
    recibir_lote(usuario=bodega, lote_id=lote.pk, conformes=40, clave=uuid4())
    barrera = Barrier(2, timeout=10)

    def despachar() -> bool:
        try:
            barrera.wait()
            registrar_despacho(
                usuario=bodega,
                numero=pedido.numero,
                cantidades={lote.pk: 25},
                medio=MedioDespacho.RETIRO,
                bultos=1,
                guia="",
                seguimiento="",
                clave=uuid4(),
            )
        except ValidationError as error:
            assert "solo 15 correas" in str(error)
            return False
        finally:
            connections.close_all()
        return True

    with ThreadPoolExecutor(max_workers=2) as hilos:
        resultados = [hilos.submit(despachar) for _ in range(2)]
        assert sum(futuro.result(timeout=15) for futuro in resultados) == 1
    assert Despacho.objects.filter(pedido=pedido).count() == 1


@pytest.mark.django_db(transaction=True)
@pytest.mark.usefixtures("restaurar_migraciones")
def test_migracion_0008_recepcionlote_es_reversible():
    """Verifica que la migración produccion.0008_recepcionlote sea reversible."""
    executor = MigrationExecutor(connection)
    app = "produccion"
    anterior = [(app, "0007_retazo")]
    actual = [(app, "0008_recepcionlote")]

    executor.migrate(anterior)
    assert "produccion_recepcionlote" not in set(connection.introspection.table_names())

    executor = MigrationExecutor(connection)
    executor.migrate(actual)
    assert "produccion_recepcionlote" in set(connection.introspection.table_names())
