"""M5 corregido: cortes sin reserva, stock libre, conciliación y alerta de compra.

Regla: lo que la reserva ya no cubre se corta con stock libre del material (consumo real
contra el físico); solo lo que ni así alcanza queda en `sin_cubrir`. El faltante no baja por
cortar sin reserva y la reserva sigue visible y alertada, aunque esté consumida, hasta que
una compra recibida o un conteo o ajuste aprobado del material la concilie.
"""

from datetime import timedelta
from decimal import Decimal
from uuid import NAMESPACE_URL, uuid4, uuid5

import pytest
from django.core.exceptions import ValidationError
from django.urls import reverse
from django.utils import timezone

from apps.compras import tasks
from apps.compras.models import AlertaAbastecimiento, EstadoCompra, OrdenCompra, Proveedor
from apps.compras.ordenes import recibir_linea
from apps.cuentas.models import Bitacora
from apps.inventario.models import EstadoReserva, MovimientoInventario, Reserva, TipoMovimiento
from apps.inventario.movimientos import aprobar_ajuste, registrar_conteo, registrar_movimiento
from apps.inventario.reservas import faltantes_vigentes, reservas_con_faltante
from apps.planificacion.models import Estacion
from apps.produccion import services
from apps.produccion.avances import registrar_avance
from apps.produccion.defectos import registrar_defecto
from apps.produccion.models import ResolucionDefecto
from apps.produccion.services import generar_orden
from motores.reorden import Reorden

from . import test_merma_reserva as base

# Mismo escenario del pedido 500 con todo el físico reservado (fixture compartida).
escenario = base.escenario
_defecto, _invariantes, _pedido, _termino = (
    base._defecto,
    base._invariantes,
    base._pedido,
    base._termino,
)

pytestmark = pytest.mark.django_db


def _entrada(escenario, cantidad):
    """Entrada manual: suma stock libre, pero no es una compra recibida y no concilia."""
    registrar_movimiento(
        usuario=escenario["dueno"],
        material_id=escenario["material"].pk,
        tipo=TipoMovimiento.ENTRADA,
        cantidad=Decimal(cantidad),
        clave=uuid4(),
        referencia="Entrada manual",
    )


def _reserva(escenario):
    return Reserva.objects.get(pedido=escenario["pedido"])


def _sin_cubrir_tres(escenario):
    _defecto(escenario, "3")
    _termino(escenario, 20)
    assert _reserva(escenario).sin_cubrir == 3


def _reorden(punto, requiere):
    return Reorden(
        proveedor="Hebillas SpA",
        punto_reorden=Decimal(punto),
        fecha_quiebre=timezone.localdate() + timedelta(days=30),
        requiere_alerta=requiere,
        cantidad_objetivo=Decimal(0),
        cantidad_posible=Decimal(0),
        costo_neto=Decimal(0),
        restricciones=(),
    )


def test_corte_con_stock_libre_descuenta_el_fisico(escenario):
    material = escenario["material"]
    _defecto(escenario, "3")  # Físico 17, reservado 17, descontado 3.
    _entrada(escenario, "5")  # Stock libre 5.
    _termino(escenario, 20)
    reserva = _reserva(escenario)
    material.refresh_from_db()
    assert reserva.consumida == 17 and reserva.recuperada == 3 and reserva.sin_cubrir == 0
    assert reserva.faltante == 0 and reserva.estado == EstadoReserva.CONSUMIDA
    assert material.stock_fisico == 2 and material.stock_reservado == 0
    bitacora = Bitacora.objects.get(accion="consumir_stock_libre", entidad_id=reserva.pk)
    assert "3.00 de stock libre" in bitacora.motivo
    libre = MovimientoInventario.objects.get(referencia__endswith="(stock libre)")
    assert libre.tipo == TipoMovimiento.CONSUMO and libre.cantidad == -3
    evento = bitacora.motivo.rsplit(" ", 1)[-1]
    assert libre.clave_operacion == uuid5(
        NAMESPACE_URL, f"consumo-libre:avance:{evento}:material:{material.pk}"
    )
    assert not Bitacora.objects.filter(accion="corte_sin_reserva").exists()
    # Sin faltante: el stock libre lo cubrió y la reserva ya no se muestra como faltante.
    assert faltantes_vigentes() == {}
    assert reservas_con_faltante() == []
    _invariantes(material)


def test_stock_libre_parcial_solo_deja_sin_cubrir_el_resto(escenario):
    material = escenario["material"]
    _defecto(escenario, "3")
    _entrada(escenario, "1")
    _termino(escenario, 20)
    reserva = _reserva(escenario)
    material.refresh_from_db()
    assert reserva.recuperada == 1 and reserva.sin_cubrir == 2 and reserva.faltante == 2
    assert material.stock_fisico == material.stock_reservado == 0
    assert faltantes_vigentes() == {material.pk: Decimal(2)}
    _invariantes(material)


def test_stock_libre_no_toca_reservas_de_otros_pedidos(escenario, empresa):
    material = escenario["material"]
    _defecto(escenario, "3")
    _entrada(escenario, "10")
    otro = _pedido(503, empresa, escenario["dueno"], escenario["variante"], 10)
    material.refresh_from_db()
    assert material.stock_fisico == material.stock_reservado == 27  # Sin stock libre.
    _termino(escenario, 20)
    material.refresh_from_db()
    assert material.stock_reservado == material.stock_fisico == 10
    assert Reserva.objects.get(pedido=otro).pendiente == 10
    assert _reserva(escenario).sin_cubrir == 3
    _invariantes(material)


def test_descartadas_se_recortan_con_stock_libre(escenario):
    material = escenario["material"]
    _defecto(escenario, "3")
    _termino(escenario, 17)  # La reserva queda en cero con 3 correas aún en proceso.
    _entrada(escenario, "5")
    _defecto(escenario, "1", resolucion=ResolucionDefecto.DESCARTAR, cantidad=3)
    reserva = _reserva(escenario)
    material.refresh_from_db()
    # El descarte no recupera ni libera nada: las 3 correas se vuelven a cortar.
    assert reserva.recuperada == 0 and reserva.liberada == 0 and reserva.faltante == 3
    assert material.stock_fisico == 4  # Solo baja la merma medida de 1.
    registrar_avance(
        usuario=escenario["operario"],
        codigo=escenario["lote"].codigo_qr,
        estacion_id=escenario["corte"].pk,
        tipo="inicio",
        cantidad=3,
        clave=uuid4(),
    )
    _termino(escenario, 3)
    reserva = _reserva(escenario)
    material.refresh_from_db()
    assert reserva.recuperada == 3 and reserva.sin_cubrir == 0 and reserva.faltante == 0
    assert reserva.estado == EstadoReserva.CONSUMIDA
    assert material.stock_fisico == 1
    assert not Bitacora.objects.filter(accion="descarte_sin_reserva").exists()
    _invariantes(material)


def test_alerta_no_se_cierra_hasta_conciliar_con_conteo(escenario, monkeypatch):
    material = escenario["material"]
    _sin_cubrir_tres(escenario)
    # Hay proyección y el material no está en la mezcla: sin faltante se cerraría.
    monkeypatch.setattr(tasks, "_simular", lambda: ({}, set()))
    tasks.actualizar_alertas()
    alerta = AlertaAbastecimiento.objects.get(material=material, cerrada_en__isnull=True)
    assert alerta.fecha_quiebre == timezone.localdate()
    assert alerta.punto_reorden >= 3  # 0 reservado + 3 faltante.

    # El conteo con diferencia propone un ajuste: aún no concilia.
    conteo = registrar_conteo(escenario["dueno"], material.pk, Decimal(2), "Conteo M5", uuid4())
    tasks.actualizar_alertas()
    assert _reserva(escenario).conciliada_en is None
    assert AlertaAbastecimiento.objects.filter(material=material, cerrada_en=None).exists()

    aprobar_ajuste(usuario=escenario["dueno"], movimiento_id=conteo.movimiento_id)
    reserva = _reserva(escenario)
    assert reserva.conciliada_en is not None and reserva.conciliada_por == escenario["dueno"]
    assert reserva.conciliada_referencia == f"Ajuste {conteo.movimiento_id}"
    assert reserva.faltante == 0 and reserva.sin_cubrir == 3  # La historia no se borra.
    bitacora = Bitacora.objects.get(accion="conciliar_faltante", entidad_id=reserva.pk)
    assert "faltante 3" in bitacora.motivo
    assert faltantes_vigentes() == {} and reservas_con_faltante() == []
    tasks.actualizar_alertas()
    assert not AlertaAbastecimiento.objects.filter(material=material, cerrada_en=None).exists()
    _invariantes(material)


def test_conteo_sin_diferencia_concilia_de_inmediato(escenario):
    material = escenario["material"]
    _sin_cubrir_tres(escenario)
    registrar_conteo(escenario["dueno"], material.pk, Decimal(0), "Conteo confirma", uuid4())
    assert _reserva(escenario).conciliada_referencia.startswith("Conteo ")
    assert faltantes_vigentes() == {}


def test_ajuste_directo_del_dueno_concilia_solo_su_cantidad(escenario):
    material = escenario["material"]
    _sin_cubrir_tres(escenario)
    movimiento = registrar_movimiento(
        usuario=escenario["dueno"],
        material_id=material.pk,
        tipo=TipoMovimiento.AJUSTE,
        cantidad=Decimal(1),
        clave=uuid4(),
        motivo="Hallazgo en bodega",
    )
    reserva = _reserva(escenario)
    assert reserva.conciliada_cantidad == 1 and reserva.faltante == 2
    assert reserva.conciliada_en is None
    registrar_movimiento(
        usuario=escenario["dueno"],
        material_id=material.pk,
        tipo=TipoMovimiento.AJUSTE,
        cantidad=Decimal(2),
        clave=uuid4(),
        motivo="Hallazgo en bodega",
    )
    reserva = _reserva(escenario)
    assert reserva.conciliada_cantidad == 3 and reserva.faltante == 0
    assert reserva.conciliada_referencia != f"Ajuste {movimiento.pk}"
    _invariantes(material)


def test_recepcion_de_compra_concilia_y_un_faltante_posterior_queda_abierto(escenario, empresa):
    material = escenario["material"]
    _sin_cubrir_tres(escenario)
    proveedor = Proveedor.objects.create(nombre="Hebillas SpA", condicion_pago="Contado")
    orden = OrdenCompra.objects.create(
        proveedor=proveedor,
        aprobado_por=escenario["dueno"],
        estado=EstadoCompra.EMITIDA,
        fecha_estimada=timezone.localdate() + timedelta(days=3),
        clave_operacion=uuid4(),
    )
    linea = orden.lineas.create(material=material, cantidad=13, precio_neto=500)
    recibir_linea(
        usuario=escenario["dueno"],
        linea_id=linea.pk,
        aceptada=Decimal(13),
        rechazada=Decimal(0),
        motivo="",
        clave=uuid4(),
    )
    reserva = _reserva(escenario)
    assert reserva.conciliada_en is not None
    assert reserva.conciliada_referencia.startswith(f"OC {orden.pk}, recepción ")
    assert faltantes_vigentes() == {}
    material.refresh_from_db()
    assert material.stock_fisico == 10  # 13 recibidas − 3 de consumo diferido.

    # Otro pedido con un faltante posterior a la recepción queda abierto por su cuenta.
    otro = _pedido(504, empresa, escenario["dueno"], escenario["variante"], 10)
    orden_otro = generar_orden(
        usuario=escenario["dueno"], numero_pedido=otro.numero, maximo=50, clave=uuid4()
    )
    datos = {
        "usuario": escenario["operario"],
        "codigo": orden_otro.lotes.get().codigo_qr,
        "estacion_id": escenario["corte"].pk,
    }
    registrar_avance(**datos, tipo="inicio", cantidad=10, clave=uuid4())
    registrar_defecto(
        **datos,
        causa="Hebilla rota",
        cantidad=1,
        resolucion=ResolucionDefecto.REPARAR,
        clave=uuid4(),
        material_id=material.pk,
        merma=Decimal(2),
    )
    registrar_avance(**datos, tipo="termino", cantidad=10, clave=uuid4())
    nueva = Reserva.objects.get(pedido=otro)
    assert nueva.sin_cubrir == 2 and nueva.conciliada_en is None and nueva.faltante == 2
    assert _reserva(escenario).conciliada_en is not None
    assert faltantes_vigentes() == {material.pk: Decimal(2)}
    _invariantes(material)


def test_corte_sin_cubrir_reabre_una_conciliacion_previa(escenario):
    material = escenario["material"]
    _defecto(escenario, "3")
    _termino(escenario, 18)  # Consume 17 y deja 1 sin cubrir; 2 correas siguen en proceso.
    movimiento = registrar_movimiento(
        usuario=escenario["dueno"],
        material_id=material.pk,
        tipo=TipoMovimiento.AJUSTE,
        cantidad=Decimal(3),
        clave=uuid4(),
        motivo="Hallazgo en bodega",
    )
    reserva = _reserva(escenario)
    # 2 vuelven a la reserva para los cortes pendientes y 1 concilia lo cortado sin existencia.
    assert reserva.repuesta == 2 and reserva.conciliada_cantidad == 3
    assert reserva.conciliada_referencia == f"Ajuste {movimiento.pk}"
    # Una merma nueva que deja el físico bajo lo reservado reabre la conciliación.
    _defecto(escenario, "2")
    reserva = _reserva(escenario)
    # Físico 2 (3 del ajuste − 1 de consumo diferido) y reservado 2: descuenta las 2.
    assert reserva.conciliada_en is None and reserva.descontada == 5
    _termino(escenario, 2)
    reserva = _reserva(escenario)
    assert reserva.conciliada_en is None and reserva.conciliada_por is None
    assert reserva.sin_cubrir == 3 and reserva.faltante == 2
    assert Bitacora.objects.filter(accion="corte_sin_reserva", entidad_id=reserva.pk).count() == 2
    assert AlertaAbastecimiento.objects.filter(material=material, cerrada_en=None).exists()
    _invariantes(material)


def test_faltante_consumido_visible_en_pedido_e_inventario(client, escenario):
    _sin_cubrir_tres(escenario)
    client.force_login(escenario["dueno"])
    detalle = client.get(reverse("ventas:detalle", args=[escenario["pedido"].numero]))
    html = detalle.content.decode()
    assert "faltan 3 sin conciliar, 3 ya cortado sin existencia registrada" in html
    inventario = client.get(reverse("inventario")).content.decode()
    assert "Cortado sin existencia" in inventario and "Consumida" in inventario


@pytest.mark.parametrize(("simulado", "esperado"), [(1, 20), (50, 50)])
def test_punto_de_reorden_es_el_maximo_de_proyeccion_y_faltante(
    escenario, monkeypatch, simulado, esperado
):
    material = escenario["material"]
    _defecto(escenario, "3")  # Reservado 17 + faltante 3 = 20.
    resultado = _reorden(simulado, requiere=True)
    monkeypatch.setattr(tasks, "_simular", lambda: ({material.pk: resultado}, {material.codigo}))
    assert tasks.actualizar_alertas() == 1
    alerta = AlertaAbastecimiento.objects.get(material=material, cerrada_en=None)
    assert alerta.punto_reorden == esperado
    assert alerta.fecha_quiebre == timezone.localdate()


def test_alerta_por_proyeccion_sin_faltante_se_cierra_si_ya_no_hace_falta(escenario, monkeypatch):
    material = escenario["material"]
    AlertaAbastecimiento.objects.create(
        material=material, punto_reorden=5, fecha_quiebre=timezone.localdate()
    )
    resultado = _reorden(1, requiere=False)
    monkeypatch.setattr(tasks, "_simular", lambda: ({material.pk: resultado}, {material.codigo}))
    assert tasks.actualizar_alertas() == 0
    assert not AlertaAbastecimiento.objects.filter(cerrada_en=None).exists()


def test_generar_orden_sin_estaciones_activas_se_rechaza(escenario, empresa):
    _entrada(escenario, "1")
    otro = _pedido(505, empresa, escenario["dueno"], escenario["variante"], 1)
    Estacion.objects.update(activa=False)
    with pytest.raises(ValidationError, match="No hay estaciones activas"):
        generar_orden(
            usuario=escenario["dueno"], numero_pedido=otro.numero, maximo=5, clave=uuid4()
        )


def test_generar_orden_reintenta_si_la_estacion_se_desactiva_en_espera(
    escenario, empresa, monkeypatch
):
    corte = escenario["corte"]
    respuestas = iter([None, corte])
    _entrada(escenario, "1")
    otro = _pedido(506, empresa, escenario["dueno"], escenario["variante"], 1)
    monkeypatch.setattr(services, "_primera_activa", lambda: next(respuestas))
    orden = generar_orden(
        usuario=escenario["dueno"], numero_pedido=otro.numero, maximo=5, clave=uuid4()
    )
    assert orden.estacion_corte == corte
