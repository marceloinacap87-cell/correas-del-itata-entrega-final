"""Correcciones de la revisión independiente (A1, A2, M1-M4, B2, B3, B6)."""

from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from decimal import Decimal
from threading import Barrier
from uuid import uuid4

import pytest
from django.core.exceptions import ValidationError
from django.db import connection, connections, transaction
from django.test import Client
from django.urls import reverse
from django.utils import timezone

from apps.catalogo.models import LineaLista, ListaMateriales, Material, TipoMaterial, Unidad
from apps.catalogo.services import materiales_de_pedido
from apps.compras.models import AlertaAbastecimiento, EstadoCompra, OrdenCompra, Proveedor
from apps.compras.ordenes import _bloquear_bodega, recibir_linea
from apps.cuentas.models import Bitacora
from apps.indicadores.operacion import consumo_de_cortes
from apps.inventario.models import EstadoReserva, MovimientoInventario, Reserva, TipoMovimiento
from apps.inventario.movimientos import aprobar_ajuste, registrar_conteo, registrar_movimiento
from apps.inventario.reservas import liberar_materiales, reservas_con_faltante
from apps.planificacion.models import Estacion
from apps.produccion.avances import registrar_avance
from apps.produccion.defectos import registrar_defecto
from apps.produccion.models import ResolucionDefecto, TipoAvance
from apps.ventas.models import Pedido

from . import test_merma_reserva as base

escenario = base.escenario
_defecto, _invariantes, _pedido, _termino = (
    base._defecto,
    base._invariantes,
    base._pedido,
    base._termino,
)

pytestmark = pytest.mark.django_db

concurrente = pytest.mark.skipif(
    connection.vendor != "postgresql", reason="Requiere bloqueo de filas real"
)


def _reserva(pedido):
    return Reserva.objects.get(pedido=pedido)


def _entrada(escenario, cantidad):
    registrar_movimiento(
        usuario=escenario["dueno"],
        material_id=escenario["material"].pk,
        tipo=TipoMovimiento.ENTRADA,
        cantidad=Decimal(cantidad),
        clave=uuid4(),
        referencia="Entrada manual",
    )


def _linea_compra(escenario, cantidad, material=None):
    proveedor, _ = Proveedor.objects.get_or_create(
        nombre="Hebillas SpA", defaults={"condicion_pago": "Contado"}
    )
    orden = OrdenCompra.objects.create(
        proveedor=proveedor,
        aprobado_por=escenario["dueno"],
        estado=EstadoCompra.EMITIDA,
        fecha_estimada=timezone.localdate() + timedelta(days=3),
        clave_operacion=uuid4(),
    )
    return orden.lineas.create(
        material=material or escenario["material"], cantidad=cantidad, precio_neto=500
    )


def _recibir(escenario, linea, aceptada):
    recibir_linea(
        usuario=escenario["dueno"],
        linea_id=linea.pk,
        aceptada=Decimal(aceptada),
        rechazada=Decimal(0),
        motivo="" if aceptada == linea.pendiente else "Llega por partes",
        clave=uuid4(),
    )


def _en_paralelo(*tareas):
    barrera = Barrier(len(tareas), timeout=10)

    def correr(tarea):
        try:
            barrera.wait()
            tarea()
        finally:
            connections.close_all()

    with ThreadPoolExecutor(max_workers=len(tareas)) as hilos:
        for futuro in [hilos.submit(correr, tarea) for tarea in tareas]:
            futuro.result(timeout=20)


# A1 y A2: reservas leídas con bloqueo -------------------------------------------------------


@pytest.mark.django_db(transaction=True)
@concurrente
def test_corte_y_recepcion_simultaneos_no_inmovilizan_reservado(escenario):
    material = escenario["material"]
    _defecto(escenario, "3")  # Reservado 17, faltan 3 para los cortes pendientes.
    linea = _linea_compra(escenario, 3)
    _en_paralelo(lambda: _recibir(escenario, linea, 3), lambda: _termino(escenario, 20))
    material.refresh_from_db()
    reserva = _reserva(escenario["pedido"])
    # En cualquier orden: la reserva repuesta se consume o el corte sin cubrir se concilia
    # con su consumo diferido. Nunca queda una reserva cerrada con pendiente.
    assert material.stock_fisico == 0 and material.stock_reservado == 0
    assert reserva.pendiente == 0 and reserva.estado == EstadoReserva.CONSUMIDA
    assert reserva.faltante == 0
    _invariantes(material)


@pytest.mark.django_db(transaction=True)
@concurrente
def test_liberacion_y_recepcion_simultaneas_devuelven_todo_el_reservado(escenario):
    material = escenario["material"]
    _defecto(escenario, "3")
    linea = _linea_compra(escenario, 3)

    def liberar():
        with transaction.atomic():
            liberar_materiales(Pedido.objects.select_for_update().get(pk=escenario["pedido"].pk))

    _en_paralelo(lambda: _recibir(escenario, linea, 3), liberar)
    material.refresh_from_db()
    reserva = _reserva(escenario["pedido"])
    assert reserva.estado == EstadoReserva.LIBERADA and reserva.pendiente == 0
    assert material.stock_reservado == 0 and material.stock_fisico == 20
    _invariantes(material)


def test_liberar_devuelve_lo_repuesto_por_una_recepcion(escenario):
    material = escenario["material"]
    _defecto(escenario, "3")
    _recibir(escenario, _linea_compra(escenario, 3), 3)
    assert _reserva(escenario["pedido"]).repuesta == 3
    with transaction.atomic():
        liberar_materiales(Pedido.objects.select_for_update().get(pk=escenario["pedido"].pk))
    material.refresh_from_db()
    assert material.stock_reservado == 0 and _reserva(escenario["pedido"]).liberada == 20
    # B2: cancelada y sin faltante real, ya no aparece como faltante.
    assert reservas_con_faltante() == []


# M1: faltante al otro pedido -----------------------------------------------------------------


def test_conteo_bajo_lo_reservado_descuenta_la_reserva_mas_reciente(escenario, empresa):
    """Caso del revisor: físico 10 reservado por B; A cortó 1 sin stock; se cuentan 9."""
    material = escenario["material"]
    _defecto(escenario, "1")
    _termino(escenario, 20)  # A: 19 de la reserva y 1 sin cubrir; físico 0.
    _entrada(escenario, "11")  # 11 registradas, pero en bodega hay 10.
    pedido_b = _pedido(512, empresa, escenario["dueno"], escenario["variante"], 5)
    pedido_c = _pedido(513, empresa, escenario["dueno"], escenario["variante"], 5)
    material.refresh_from_db()
    assert material.stock_fisico == 11 and material.stock_reservado == 10
    conteo = registrar_conteo(escenario["dueno"], material.pk, Decimal(9), "Conteo", uuid4())
    aprobar_ajuste(usuario=escenario["dueno"], movimiento_id=conteo.movimiento_id)
    material.refresh_from_db()
    assert material.stock_fisico == 9 and material.stock_reservado == 9
    reciente, antigua = _reserva(pedido_c), _reserva(pedido_b)
    # La más reciente (C) pierde 1; la de B queda intacta; lo cortado por A se concilia.
    assert reciente.descontada == 1 and reciente.faltante == 1
    assert antigua.descontada == 0 and antigua.pendiente == 5
    assert _reserva(escenario["pedido"]).conciliada_en is not None
    bitacora = Bitacora.objects.get(accion="descontar_reserva_conteo")
    assert bitacora.entidad_id == reciente.pk and "descontado 1" in bitacora.motivo
    assert AlertaAbastecimiento.objects.filter(material=material, cerrada_en=None).exists()
    assert reservas_con_faltante() == [reciente]
    _invariantes(material)


def test_conteo_reparte_el_descuento_entre_varias_reservas(escenario, empresa):
    material = escenario["material"]
    _termino(escenario, 20)
    _entrada(escenario, "6")
    pedido_b = _pedido(514, empresa, escenario["dueno"], escenario["variante"], 3)
    pedido_c = _pedido(515, empresa, escenario["dueno"], escenario["variante"], 3)
    conteo = registrar_conteo(escenario["dueno"], material.pk, Decimal(2), "Conteo", uuid4())
    aprobar_ajuste(usuario=escenario["dueno"], movimiento_id=conteo.movimiento_id)
    assert _reserva(pedido_c).descontada == 3 and _reserva(pedido_b).descontada == 1
    assert Bitacora.objects.filter(accion="descontar_reserva_conteo").count() == 2
    _invariantes(material)


def test_ajuste_directo_bajo_lo_reservado_se_sigue_rechazando(escenario):
    with pytest.raises(ValidationError, match="afectaría las reservas"):
        registrar_movimiento(
            usuario=escenario["dueno"],
            material_id=escenario["material"].pk,
            tipo=TipoMovimiento.AJUSTE,
            cantidad=Decimal(-1),
            clave=uuid4(),
            motivo="Ajuste directo",
        )
    assert not Reserva.objects.filter(descontada__gt=0).exists()


# M2: conteo desactualizado por cortes sin existencia ---------------------------------------


def test_conteo_rechaza_aprobar_si_hubo_cortes_sin_existencia_despues(escenario):
    material = escenario["material"]
    _defecto(escenario, "3")
    _termino(escenario, 18)  # 1 sin cubrir; físico 0.
    conteo = registrar_conteo(escenario["dueno"], material.pk, Decimal(1), "Conteo", uuid4())
    assert conteo.cortado_sin_existencia == 1
    _termino(escenario, 2)  # 2 cortes más sin existencia: el físico registrado no cambia.
    with pytest.raises(ValidationError, match="Registra un nuevo conteo"):
        aprobar_ajuste(usuario=escenario["dueno"], movimiento_id=conteo.movimiento_id)
    assert _reserva(escenario["pedido"]).conciliada_cantidad == 0


# M3: costo real y rendimiento ven todo el consumo del corte ---------------------------------


@pytest.fixture
def cuero(escenario):
    material = Material.objects.create(
        codigo="CUE-M3",
        nombre="Cuero de prueba",
        tipo=TipoMaterial.CUERO,
        unidad=Unidad.PIEL,
        stock_fisico=0,
    )
    lista = ListaMateriales.objects.get(variante=escenario["variante"])
    LineaLista.objects.create(lista=lista, material=material, cantidad=Decimal("0.10"))
    return material


def test_consumo_de_cortes_suma_stock_libre_y_diferido(escenario, cuero):
    avance = _termino(escenario, 20)
    pedido = escenario["pedido"]
    reserva = Reserva.objects.create(
        pedido=pedido, material=cuero, cantidad=1, consumida=1, estado=EstadoReserva.CONSUMIDA
    )
    for referencia, cantidad in (
        (f"Avance de corte {avance.pk}", "-1.00"),
        (f"Avance de corte {avance.pk} (stock libre)", "-0.50"),
        (f"Consumo diferido · reserva {reserva.pk} · OC 1", "-0.25"),
        ("Avance de corte 999999", "-9.00"),  # Otro corte: no cuenta.
    ):
        MovimientoInventario.objects.create(
            material=cuero,
            usuario=escenario["dueno"],
            tipo=TipoMovimiento.CONSUMO,
            cantidad=Decimal(cantidad),
            referencia=referencia,
            clave_operacion=uuid4(),
            aplicado_en=timezone.now(),
        )
    con_consumo, total = consumo_de_cortes([(avance.pk, 20, pedido.pk)])
    assert con_consumo == {avance.pk} and total == Decimal("1.75")


def test_costo_real_incluye_stock_libre_y_consumo_diferido(client, escenario):
    material = escenario["material"]
    _defecto(escenario, "3")
    _entrada(escenario, "1")
    _termino(escenario, 20)  # 17 de la reserva, 1 de stock libre y 2 sin cubrir.
    _recibir(escenario, _linea_compra(escenario, 2), 2)  # Consumo diferido de 2.
    referencias = set(
        MovimientoInventario.objects.filter(
            material=material, tipo=TipoMovimiento.CONSUMO
        ).values_list("referencia", flat=True)
    )
    assert any(r.endswith("(stock libre)") for r in referencias)
    assert any(r.startswith("Consumo diferido · reserva ") for r in referencias)
    client.force_login(escenario["dueno"])
    respuesta = client.get(reverse("ventas:costo_real", args=[escenario["pedido"].numero]))
    assert respuesta.status_code == 200
    vistas = {fila[4] for fila in respuesta.context["filas"]}
    assert referencias <= vistas


# M4: merma obligatoria solo en corte -----------------------------------------------------------


def test_descarte_despues_del_corte_no_exige_merma(escenario):
    costura = Estacion.objects.create(nombre="Costura", orden=2, responsable=escenario["operario"])
    datos = {
        "usuario": escenario["operario"],
        "codigo": escenario["lote"].codigo_qr,
        "estacion_id": costura.pk,
    }
    with pytest.raises(ValidationError, match="descartar en corte"):
        registrar_defecto(
            **{**datos, "estacion_id": escenario["corte"].pk},
            causa="Corte desviado",
            cantidad=1,
            resolucion=ResolucionDefecto.DESCARTAR,
            clave=uuid4(),
        )
    _termino(escenario, 20)
    registrar_avance(**datos, tipo=TipoAvance.INICIO, cantidad=20, clave=uuid4())
    defecto = registrar_defecto(
        **datos,
        causa="Costura torcida",
        cantidad=1,
        resolucion=ResolucionDefecto.DESCARTAR,
        clave=uuid4(),
    )
    assert defecto.movimiento is None
    assert not MovimientoInventario.objects.filter(tipo=TipoMovimiento.MERMA).exists()


def test_descarga_del_taller_marca_primera_y_corte(escenario):
    costura = Estacion.objects.create(nombre="Costura", orden=2, responsable=escenario["operario"])
    navegador = Client()
    navegador.force_login(escenario["operario"])
    (lote,) = navegador.get(reverse("taller_lotes_api")).json()["lotes"]
    marcas = {fila["id"]: (fila["primera"], fila["corte"]) for fila in lote["estaciones"]}
    assert marcas == {escenario["corte"].pk: (True, True), costura.pk: (False, False)}


def test_pantalla_del_taller_explica_la_merma_segun_la_estacion(client, escenario):
    Estacion.objects.create(nombre="Costura", orden=2, responsable=escenario["operario"])
    client.force_login(escenario["operario"])
    html = client.get(
        reverse("produccion:taller_lote", args=[escenario["lote"].codigo_qr])
    ).content.decode()
    assert "Para descartar en corte, registra la pérdida de material medida" in html


# B3 y B6 ------------------------------------------------------------------------------------


def test_pedido_confirmado_muestra_lo_reservado_que_ya_no_esta(escenario, empresa):
    _defecto(escenario, "3")
    _termino(escenario, 20)  # 3 cortadas sin existencia; físico y reservado en 0.
    material = escenario["material"]
    Material.objects.filter(pk=material.pk).update(stock_fisico=5, stock_reservado=5)
    pedido = _pedido_con_reserva_directa(escenario, empresa, 5)
    (fila,) = materiales_de_pedido(pedido).lineas
    # Real = 5 − 5 − 3 = −3: de las 5 reservadas solo hay 2 en bodega.
    assert fila.requerido == 5 and fila.disponible == 2 and fila.faltante == 3


def _pedido_con_reserva_directa(escenario, empresa, cantidad):
    pedido = Pedido.objects.create(
        numero=517,
        cliente=empresa,
        canal="presencial",
        creado_por=escenario["dueno"],
        estado="confirmado",
    )
    Reserva.objects.create(
        pedido=pedido,
        material=escenario["material"],
        cantidad=cantidad,
        distribucion={},
    )
    return pedido


def test_capacidad_de_bodega_no_cuenta_lo_cortado_sin_existencia(escenario, cuero):
    Material.objects.filter(pk=cuero.pk).update(stock_fisico=10)
    Reserva.objects.create(
        pedido=escenario["pedido"],
        material=cuero,
        cantidad=1,
        consumida=1,
        sin_cubrir=4,
        estado=EstadoReserva.CONSUMIDA,
    )
    with transaction.atomic():
        _, ocupado = _bloquear_bodega(cuero.pk, Unidad.PIEL)
    assert ocupado == 6
