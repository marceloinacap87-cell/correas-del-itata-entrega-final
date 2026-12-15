"""M5: merma real sobre stock totalmente reservado.

La merma se registra siempre que alcance con la reserva vigente del propio pedido; la
diferencia se descuenta de esa reserva, queda como faltante visible y abre una alerta de
compra. Nunca se tocan reservas de otros pedidos y el consumo posterior del corte no supera
lo reservado.
"""

from concurrent.futures import ThreadPoolExecutor
from decimal import Decimal
from threading import Barrier
from uuid import uuid4

import pytest
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import connection, connections, transaction
from django.db.models import Sum
from django.test import Client
from django.urls import reverse
from django.utils import timezone

from apps.catalogo.models import LineaLista, ListaMateriales, Material, TipoMaterial, Unidad
from apps.compras.alertas import alertar_faltante_reserva
from apps.compras.models import AlertaAbastecimiento
from apps.compras.tasks import actualizar_alertas
from apps.cuentas.models import Bitacora, Rol
from apps.inventario.models import EstadoReserva, MovimientoInventario, Reserva, TipoMovimiento
from apps.inventario.reservas import (
    faltantes_vigentes,
    reservar_materiales,
    reservas_con_faltante,
)
from apps.planificacion.models import Estacion
from apps.produccion.avances import registrar_avance
from apps.produccion.defectos import registrar_defecto
from apps.produccion.models import Conflicto, Defecto, ResolucionDefecto
from apps.produccion.services import generar_orden
from apps.ventas.models import Canal, EstadoPedido, LineaPedido, Pedido

pytestmark = pytest.mark.django_db


def _pedido(numero, cliente, dueno, variante, cantidad):
    pedido = Pedido.objects.create(
        numero=numero,
        cliente=cliente,
        canal=Canal.PRESENCIAL,
        creado_por=dueno,
        estado=EstadoPedido.CONFIRMADO,
    )
    LineaPedido.objects.create(
        pedido=pedido, variante=variante, cantidad=cantidad, precio_neto=10000
    )
    with transaction.atomic():
        reservar_materiales(Pedido.objects.select_for_update().get(pk=pedido.pk))
    return pedido


@pytest.fixture
def escenario(crear_usuario, con_totp, empresa, variante):
    """Hebilla de una unidad por correa con todo el físico reservado por el pedido 500."""
    dueno = con_totp(crear_usuario(rol=Rol.DUENO))
    operario = crear_usuario(rol=Rol.OPERARIO)
    corte = Estacion.objects.create(nombre="Corte", orden=1, responsable=operario)
    material = Material.objects.create(
        codigo="HEB-M5",
        nombre="Hebilla de prueba",
        tipo=TipoMaterial.HEBILLA,
        unidad=Unidad.UNIDAD,
        stock_fisico=20,
    )
    lista = ListaMateriales.objects.create(
        variante=variante, version=1, vigente_desde=timezone.localdate()
    )
    LineaLista.objects.create(lista=lista, material=material, cantidad=1)
    pedido = _pedido(500, empresa, dueno, variante, 20)
    orden = generar_orden(usuario=dueno, numero_pedido=pedido.numero, maximo=50, clave=uuid4())
    lote = orden.lotes.get()
    registrar_avance(
        usuario=operario,
        codigo=lote.codigo_qr,
        estacion_id=corte.pk,
        tipo="inicio",
        cantidad=20,
        clave=uuid4(),
    )
    material.refresh_from_db()
    assert material.stock_fisico == material.stock_reservado == 20
    return {
        "dueno": dueno,
        "operario": operario,
        "corte": corte,
        "material": material,
        "pedido": pedido,
        "orden": orden,
        "lote": lote,
        "variante": variante,
    }


def _defecto(escenario, merma, *, clave=None, resolucion=ResolucionDefecto.REPARAR, cantidad=1):
    return registrar_defecto(
        usuario=escenario["operario"],
        codigo=escenario["lote"].codigo_qr,
        estacion_id=escenario["corte"].pk,
        causa="Hebilla rota",
        cantidad=cantidad,
        resolucion=resolucion,
        clave=clave or uuid4(),
        material_id=escenario["material"].pk,
        merma=Decimal(merma),
    )


def _termino(escenario, cantidad):
    return registrar_avance(
        usuario=escenario["operario"],
        codigo=escenario["lote"].codigo_qr,
        estacion_id=escenario["corte"].pk,
        tipo="termino",
        cantidad=cantidad,
        clave=uuid4(),
    )


def _invariantes(material):
    material.refresh_from_db()
    pendientes = sum(
        (r.pendiente for r in Reserva.objects.filter(material=material, estado="vigente")),
        Decimal(0),
    )
    assert 0 <= material.stock_reservado <= material.stock_fisico
    assert material.stock_reservado == pendientes


def test_merma_con_stock_reservado_por_el_propio_pedido_descuenta_la_reserva(escenario):
    material = escenario["material"]
    clave = uuid4()
    defecto = _defecto(escenario, "3", clave=clave)
    material.refresh_from_db()
    reserva = Reserva.objects.get(pedido=escenario["pedido"])
    assert material.stock_fisico == material.stock_reservado == 17
    assert reserva.descontada == 3 and reserva.faltante == 3 and reserva.pendiente == 17
    assert reserva.estado == EstadoReserva.VIGENTE
    assert defecto.movimiento.cantidad == Decimal("-3")
    assert defecto.movimiento.tipo == TipoMovimiento.MERMA
    bitacora = Bitacora.objects.get(accion="descontar_reserva_merma", entidad_id=reserva.pk)
    assert "descontado 3" in bitacora.motivo and "faltante 3" in bitacora.motivo
    alerta = AlertaAbastecimiento.objects.get(material=material, cerrada_en__isnull=True)
    assert alerta.fecha_quiebre == timezone.localdate()
    assert alerta.punto_reorden == 20  # 17 reservado + 3 faltante
    assert faltantes_vigentes() == {material.pk: Decimal(3)}

    # Reintento con la misma clave: no descuenta dos veces ni duplica la merma.
    assert _defecto(escenario, "3", clave=clave).pk == defecto.pk
    reserva.refresh_from_db()
    material.refresh_from_db()
    assert reserva.descontada == 3 and material.stock_fisico == 17
    assert MovimientoInventario.objects.filter(tipo=TipoMovimiento.MERMA).count() == 1
    assert Bitacora.objects.filter(accion="descontar_reserva_merma").count() == 1
    assert AlertaAbastecimiento.objects.count() == 1
    with pytest.raises(ValidationError, match="otra operación"):
        _defecto(escenario, "2", clave=clave)
    _invariantes(material)


def test_consumo_posterior_no_supera_lo_reservado_ni_bloquea(escenario):
    material = escenario["material"]
    _defecto(escenario, "3")
    _termino(escenario, 10)
    reserva = Reserva.objects.get(pedido=escenario["pedido"])
    assert reserva.consumida == 10 and reserva.sin_cubrir == 0 and reserva.faltante == 3
    _invariantes(material)
    _termino(escenario, 10)  # Faltan 3 hebillas: no es un error para el operario.
    reserva.refresh_from_db()
    material.refresh_from_db()
    # Sin stock libre, las 3 hebillas quedan sin cubrir y el faltante NO baja por eso.
    assert reserva.consumida == 7 + 10 and reserva.sin_cubrir == 3 and reserva.faltante == 3
    assert reserva.pendiente == 0 and reserva.estado == EstadoReserva.CONSUMIDA
    assert material.stock_fisico == material.stock_reservado == 0
    consumo = MovimientoInventario.objects.filter(tipo=TipoMovimiento.CONSUMO).aggregate(
        total=Sum("cantidad")
    )["total"]
    assert consumo == -17
    assert Bitacora.objects.filter(accion="corte_sin_reserva", entidad_id=reserva.pk).count() == 1
    # Consumida, pero sigue visible y alertada hasta conciliar.
    assert faltantes_vigentes() == {material.pk: Decimal(3)}
    assert reservas_con_faltante(escenario["pedido"]) == [reserva]
    assert AlertaAbastecimiento.objects.filter(material=material, cerrada_en=None).exists()
    _invariantes(material)


def test_descarte_no_libera_y_el_recorte_usa_la_misma_regla(escenario):
    material = escenario["material"]
    _defecto(escenario, "4", resolucion=ResolucionDefecto.DESCARTAR, cantidad=2)
    reserva = Reserva.objects.get(pedido=escenario["pedido"])
    material.refresh_from_db()
    # Regla 3: no se libera nada por las descartadas; la merma de 4 descuenta 4 de la reserva.
    assert reserva.liberada == 0 and reserva.descontada == 4
    assert material.stock_fisico == material.stock_reservado == 16
    _termino(escenario, 18)
    reserva.refresh_from_db()
    assert reserva.consumida == 16 and reserva.sin_cubrir == 2 and reserva.faltante == 4
    assert reserva.estado == EstadoReserva.VIGENTE  # Aún faltan las 2 correas repuestas.
    registrar_avance(
        usuario=escenario["operario"],
        codigo=escenario["lote"].codigo_qr,
        estacion_id=escenario["corte"].pk,
        tipo="inicio",
        cantidad=2,
        clave=uuid4(),
    )
    _termino(escenario, 2)
    reserva.refresh_from_db()
    assert reserva.sin_cubrir == 4 and reserva.faltante == 4
    assert reserva.estado == EstadoReserva.CONSUMIDA
    escenario["lote"].refresh_from_db()
    assert escenario["lote"].estado == "terminado"
    _invariantes(material)


def test_merma_que_tocaria_reservas_de_otros_pedidos_se_rechaza(escenario, empresa):
    material = escenario["material"]
    Material.objects.filter(pk=material.pk).update(stock_fisico=30)
    otro = _pedido(501, empresa, escenario["dueno"], escenario["variante"], 10)
    material.refresh_from_db()
    assert material.stock_reservado == material.stock_fisico == 30
    with pytest.raises(ValidationError, match="afectaría las reservas"):
        _defecto(escenario, "21")
    assert not Defecto.objects.exists()
    material.refresh_from_db()
    assert material.stock_fisico == 30 and material.stock_reservado == 30
    assert Reserva.objects.get(pedido=otro).pendiente == 10
    assert not AlertaAbastecimiento.objects.exists()
    _defecto(escenario, "20")  # Justo toda la reserva propia: se acepta.
    material.refresh_from_db()
    assert material.stock_fisico == material.stock_reservado == 10
    assert Reserva.objects.get(pedido=otro).pendiente == 10
    assert Reserva.objects.get(pedido=escenario["pedido"]).pendiente == 0
    _invariantes(material)


def test_merma_sin_reserva_propia_o_mayor_que_el_fisico_se_rechaza(escenario):
    material = escenario["material"]
    Reserva.objects.update(estado=EstadoReserva.LIBERADA)
    with pytest.raises(ValidationError, match="afectaría las reservas"):
        _defecto(escenario, "1")
    Material.objects.filter(pk=material.pk).update(stock_reservado=0, stock_fisico=1)
    with pytest.raises(ValidationError, match="supera el stock físico"):
        _defecto(escenario, "2")
    assert not Defecto.objects.exists()


def test_alerta_diaria_mantiene_abierta_la_alerta_del_faltante(escenario):
    material = escenario["material"]
    _defecto(escenario, "3")
    AlertaAbastecimiento.objects.update(cerrada_en=timezone.now())
    assert actualizar_alertas() == 0  # Sin mezcla de colores no hay proyección.
    alerta = AlertaAbastecimiento.objects.get(material=material, cerrada_en__isnull=True)
    assert alerta.fecha_quiebre == timezone.localdate()


def test_faltante_visible_en_pedido_e_inventario(client, escenario, crear_usuario):
    _defecto(escenario, "3")
    client.force_login(escenario["dueno"])
    detalle = client.get(reverse("ventas:detalle", args=[escenario["pedido"].numero]))
    html = detalle.content.decode()
    assert "Faltante de reserva por merma" in html and "HEB-M5" in html
    assert "faltan 3 sin conciliar (3 para los cortes pendientes)" in html
    inventario = client.get(reverse("inventario")).content.decode()
    assert "Faltantes de reserva por merma" in inventario and "N° 500" in inventario
    client.force_login(escenario["operario"])
    assert client.get(reverse("inventario")).status_code == 403


def test_sincronizacion_sin_conexion_aplica_la_misma_regla(escenario):
    material = escenario["material"]
    navegador = Client()
    navegador.force_login(escenario["operario"])
    evento = {
        "codigo": str(escenario["lote"].codigo_qr),
        "estacion": escenario["corte"].pk,
        "cantidad": 1,
        "tipo": "defecto",
        "causa": "Hebilla rota",
        "resolucion": "reparar",
        "material": material.pk,
        "merma": "3",
        "clave": str(uuid4()),
        "ts_dispositivo": "2026-11-10T13:00:00Z",
    }
    excesivo = {**evento, "merma": "21", "clave": str(uuid4())}
    datos = {"usuario": escenario["operario"].pk, "eventos": [excesivo, evento]}
    url = reverse("taller_sincronizar_api")
    primera = navegador.post(url, datos, content_type="application/json").json()
    segunda = navegador.post(url, datos, content_type="application/json").json()
    assert [r["estado"] for r in primera["resultados"]] == ["conflicto", "aplicado"]
    assert [r["estado"] for r in segunda["resultados"]] == ["conflicto", "duplicado"]
    assert "supera el stock físico" in Conflicto.objects.get().detalle
    reserva = Reserva.objects.get(pedido=escenario["pedido"])
    material.refresh_from_db()
    assert reserva.descontada == 3 and material.stock_fisico == 17
    assert MovimientoInventario.objects.filter(tipo=TipoMovimiento.MERMA).count() == 1
    _invariantes(material)


@pytest.mark.django_db(transaction=True)
@pytest.mark.skipif(connection.vendor != "postgresql", reason="Requiere bloqueo de filas real")
def test_mermas_simultaneas_de_dos_pedidos_respetan_las_reservas(escenario, empresa):
    material = escenario["material"]
    Material.objects.filter(pk=material.pk).update(stock_fisico=30)
    otro = _pedido(502, empresa, escenario["dueno"], escenario["variante"], 10)
    orden = generar_orden(
        usuario=escenario["dueno"], numero_pedido=otro.numero, maximo=50, clave=uuid4()
    )
    lote_otro = orden.lotes.get()
    registrar_avance(
        usuario=escenario["operario"],
        codigo=lote_otro.codigo_qr,
        estacion_id=escenario["corte"].pk,
        tipo="inicio",
        cantidad=10,
        clave=uuid4(),
    )
    barrera = Barrier(2, timeout=10)

    def enviar(lote):
        try:
            barrera.wait()
            registrar_defecto(
                usuario=escenario["operario"],
                codigo=lote.codigo_qr,
                estacion_id=escenario["corte"].pk,
                causa="Hebilla rota",
                cantidad=1,
                resolucion=ResolucionDefecto.REPARAR,
                clave=uuid4(),
                material_id=material.pk,
                merma=Decimal(5),
            )
        finally:
            connections.close_all()

    with ThreadPoolExecutor(max_workers=2) as hilos:
        futuros = [hilos.submit(enviar, lote) for lote in (escenario["lote"], lote_otro)]
        for futuro in futuros:
            futuro.result(timeout=15)
    material.refresh_from_db()
    assert material.stock_fisico == material.stock_reservado == 20
    assert Reserva.objects.get(pedido=escenario["pedido"]).descontada == 5
    assert Reserva.objects.get(pedido=otro).descontada == 5
    _invariantes(material)


def test_segunda_merma_actualiza_la_misma_alerta(escenario):
    material = escenario["material"]
    assert alertar_faltante_reserva(material) is None
    _defecto(escenario, "2")
    _defecto(escenario, "1")
    alerta = AlertaAbastecimiento.objects.get()
    assert alerta.punto_reorden == 20 and alerta.fecha_quiebre == timezone.localdate()
    assert Reserva.objects.get(pedido=escenario["pedido"]).faltante == 3


@pytest.mark.parametrize(
    ("cambios", "error"),
    [
        ({"cantidad": 30}, "correas en proceso"),
        ({"causa": " "}, "causa y una resolución"),
        ({"material_id": None}, "cantidad de merma positiva"),
        ({"merma": Decimal(0)}, "cantidad de merma positiva"),
        (
            {"resolucion": ResolucionDefecto.DESCARTAR, "material_id": None, "merma": None},
            "descartar",
        ),
        ({"material_id": 0}, "lista vigente"),
    ],
)
def test_defecto_valida_sus_datos_antes_de_tocar_el_stock(escenario, cambios, error):
    datos = {
        "usuario": escenario["operario"],
        "codigo": escenario["lote"].codigo_qr,
        "estacion_id": escenario["corte"].pk,
        "causa": "Hebilla rota",
        "cantidad": 1,
        "resolucion": ResolucionDefecto.REPARAR,
        "clave": uuid4(),
        "material_id": escenario["material"].pk,
        "merma": Decimal(1),
        **cambios,
    }
    with pytest.raises(ValidationError, match=error):
        registrar_defecto(**datos)
    assert not Defecto.objects.exists()
    assert not Reserva.objects.filter(descontada__gt=0).exists()


def test_defecto_exige_permiso_y_lote_en_proceso(escenario, crear_usuario):
    datos = {
        "codigo": escenario["lote"].codigo_qr,
        "estacion_id": escenario["corte"].pk,
        "causa": "Hebilla rota",
        "cantidad": 1,
        "resolucion": ResolucionDefecto.REPARAR,
        "clave": uuid4(),
    }
    with pytest.raises(PermissionDenied):
        registrar_defecto(usuario=crear_usuario(rol=Rol.CLIENTE_EMPRESA), **datos)
    otro_operario = crear_usuario(rol=Rol.OPERARIO)
    assert registrar_defecto(usuario=otro_operario, **datos).usuario == otro_operario
    Pedido.objects.filter(pk=escenario["pedido"].pk).update(estado=EstadoPedido.CANCELADO)
    with pytest.raises(ValidationError, match="en proceso"):
        registrar_defecto(usuario=escenario["operario"], **{**datos, "clave": uuid4()})
