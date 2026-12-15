"""Conciliación solo hasta lo que entra y disponible real (cambios 1 y 2 sobre D-40).

Regla 1: una recepción aceptada o un ajuste positivo concilian solo hasta su cantidad,
repartida entre las reservas con faltante del material de la más antigua a la más nueva
(pk). En cada reserva cubre primero los cortes pendientes (vuelve a la reserva, `repuesta`)
y luego lo ya cortado sin existencia. Un conteo concilia lo cortado sin existencia, porque
deja el físico igual a lo contado. La misma operación nunca concilia dos veces.

Regla 2: el disponible real descuenta lo cortado sin existencia aún sin conciliar, para
evaluar, reservar y comprar.
"""

from datetime import timedelta
from decimal import Decimal
from uuid import uuid4

import pytest
from django.core.exceptions import ValidationError
from django.db import transaction
from django.urls import reverse
from django.utils import timezone

from apps.catalogo.services import materiales_de_pedido
from apps.compras import tasks
from apps.compras.models import AlertaAbastecimiento, EstadoCompra, OrdenCompra, Proveedor
from apps.compras.ordenes import recibir_linea
from apps.cuentas.models import Bitacora
from apps.inventario.disponible import (
    cortado_sin_existencia,
    disponible_real,
    disponibles_reales,
    para_mostrar,
)
from apps.inventario.models import (
    ConciliacionFaltante,
    MovimientoInventario,
    Reserva,
    TipoMovimiento,
)
from apps.inventario.movimientos import aprobar_ajuste, registrar_conteo, registrar_movimiento
from apps.inventario.reservas import conciliar_faltantes, faltantes_vigentes
from apps.produccion.avances import registrar_avance
from apps.produccion.services import generar_orden
from apps.ventas.models import Canal, EstadoPedido, LineaPedido, Pedido
from tests.produccion import test_merma_reserva as base

escenario = base.escenario
_defecto, _invariantes, _pedido, _termino = (
    base._defecto,
    base._invariantes,
    base._pedido,
    base._termino,
)

pytestmark = pytest.mark.django_db


def _reserva(escenario, pedido=None):
    return Reserva.objects.get(pedido=pedido or escenario["pedido"])


def _sin_cubrir_tres(escenario):
    _defecto(escenario, "3")
    _termino(escenario, 20)
    assert _reserva(escenario).sin_cubrir == 3


def _entrada(escenario, cantidad):
    registrar_movimiento(
        usuario=escenario["dueno"],
        material_id=escenario["material"].pk,
        tipo=TipoMovimiento.ENTRADA,
        cantidad=Decimal(cantidad),
        clave=uuid4(),
        referencia="Entrada manual",
    )


def _ajuste(escenario, cantidad):
    return registrar_movimiento(
        usuario=escenario["dueno"],
        material_id=escenario["material"].pk,
        tipo=TipoMovimiento.AJUSTE,
        cantidad=Decimal(cantidad),
        clave=uuid4(),
        motivo="Ajuste de prueba",
    )


def _linea_compra(escenario, cantidad):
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
    return orden.lineas.create(material=escenario["material"], cantidad=cantidad, precio_neto=500)


def _recibir(escenario, linea, aceptada, clave=None):
    recibir_linea(
        usuario=escenario["dueno"],
        linea_id=linea.pk,
        aceptada=Decimal(aceptada),
        rechazada=Decimal(0),
        motivo="Llega por partes" if aceptada < linea.pendiente else "",
        clave=clave or uuid4(),
    )


def _otro_con_sin_cubrir(escenario, empresa, numero, merma):
    """Otro pedido del mismo material con `merma` cortada sin existencia."""
    material = escenario["material"]
    # Entra lo justo para reservar 10 con el disponible real (lo cortado antes ya no está).
    _entrada(escenario, str(10 + sum(cortado_sin_existencia().values(), Decimal(0))))
    otro = _pedido(numero, empresa, escenario["dueno"], escenario["variante"], 10)
    material.refresh_from_db()
    # La merma consume primero el stock libre registrado; el resto se descuenta de la reserva.
    libre = material.stock_fisico - material.stock_reservado
    orden = generar_orden(
        usuario=escenario["dueno"], numero_pedido=otro.numero, maximo=50, clave=uuid4()
    )
    datos = {
        "usuario": escenario["operario"],
        "codigo": orden.lotes.get().codigo_qr,
        "estacion_id": escenario["corte"].pk,
    }
    registrar_avance(**datos, tipo="inicio", cantidad=10, clave=uuid4())
    base.registrar_defecto(
        **datos,
        causa="Hebilla rota",
        cantidad=1,
        resolucion="reparar",
        clave=uuid4(),
        material_id=material.pk,
        merma=Decimal(merma) + libre,
    )
    registrar_avance(**datos, tipo="termino", cantidad=10, clave=uuid4())
    assert _reserva(escenario, otro).sin_cubrir == Decimal(merma)
    return otro


# Regla 1 ---------------------------------------------------------------------------------


def test_recepcion_parcial_concilia_solo_lo_recibido_y_mantiene_la_alerta(escenario, monkeypatch):
    material = escenario["material"]
    _sin_cubrir_tres(escenario)
    linea = _linea_compra(escenario, 10)
    _recibir(escenario, linea, 1)
    reserva = _reserva(escenario)
    assert reserva.conciliada_cantidad == 1 and reserva.faltante == 2
    assert reserva.conciliada_en is None and reserva.repuesta == 0
    assert faltantes_vigentes() == {material.pk: Decimal(2)}
    registro = ConciliacionFaltante.objects.get()
    assert registro.entrada == 1 and registro.conciliada == 1
    assert registro.origen.startswith("recepcion:")
    assert registro.detalle == {str(reserva.pk): "1.00"}
    bitacora = Bitacora.objects.get(accion="conciliar_faltante", entidad_id=reserva.pk)
    assert "conciliado 1" in bitacora.motivo and "queda 2" in bitacora.motivo
    # La alerta sigue abierta con el faltante parcial.
    monkeypatch.setattr(tasks, "_simular", lambda: ({}, set()))
    tasks.actualizar_alertas()
    assert AlertaAbastecimiento.objects.filter(material=material, cerrada_en=None).exists()

    _recibir(escenario, linea, 5)
    reserva = _reserva(escenario)
    assert reserva.conciliada_cantidad == 3 and reserva.faltante == 0
    assert reserva.conciliada_en is not None
    assert ConciliacionFaltante.objects.order_by("pk").last().conciliada == 2
    tasks.actualizar_alertas()
    assert not AlertaAbastecimiento.objects.filter(material=material, cerrada_en=None).exists()
    _invariantes(material)


def test_reparte_de_la_reserva_mas_antigua_a_la_mas_nueva(escenario, empresa):
    material = escenario["material"]
    _sin_cubrir_tres(escenario)
    otro = _otro_con_sin_cubrir(escenario, empresa, 507, "2")
    assert faltantes_vigentes() == {material.pk: Decimal(5)}
    _recibir(escenario, _linea_compra(escenario, 4), 4)
    antigua, nueva = _reserva(escenario), _reserva(escenario, otro)
    assert antigua.pk < nueva.pk
    assert antigua.conciliada_cantidad == 3 and antigua.conciliada_en is not None
    assert nueva.conciliada_cantidad == 1 and nueva.faltante == 1
    assert nueva.conciliada_en is None
    assert faltantes_vigentes() == {material.pk: Decimal(1)}
    _invariantes(material)


def test_la_misma_operacion_no_concilia_dos_veces(escenario):
    material = escenario["material"]
    _sin_cubrir_tres(escenario)
    linea = _linea_compra(escenario, 10)
    clave = uuid4()
    _recibir(escenario, linea, 1, clave=clave)
    _recibir(escenario, linea, 1, clave=clave)  # Reintento de la misma recepción.
    assert _reserva(escenario).conciliada_cantidad == 1
    origen = ConciliacionFaltante.objects.get().origen
    with transaction.atomic():
        material.refresh_from_db()
        repetida = conciliar_faltantes(
            material, escenario["dueno"], "Repetida", origen=origen, entrada=Decimal(5)
        )
    assert repetida == []
    assert _reserva(escenario).conciliada_cantidad == 1
    assert ConciliacionFaltante.objects.count() == 1
    assert Bitacora.objects.filter(accion="conciliar_faltante").count() == 1


def test_entrada_cubre_primero_los_cortes_pendientes_y_vuelve_a_la_reserva(escenario):
    material = escenario["material"]
    _defecto(escenario, "3")  # Físico 17, reservado 17, faltante 3 para cortes pendientes.
    _ajuste(escenario, "2")
    reserva = _reserva(escenario)
    material.refresh_from_db()
    assert reserva.repuesta == 2 and reserva.conciliada_cantidad == 2
    assert reserva.pendiente == 19 and reserva.por_cortar == 1 and reserva.faltante == 1
    assert material.stock_fisico == material.stock_reservado == 19
    _termino(escenario, 20)
    reserva = _reserva(escenario)
    # La reserva repuesta cubre 19 correas; la última queda sin cubrir.
    assert reserva.consumida == 19 and reserva.sin_cubrir == 1 and reserva.faltante == 1
    assert cortado_sin_existencia() == {material.pk: Decimal(1)}
    _invariantes(material)


def test_conteo_sin_diferencia_concilia_lo_cortado_pero_no_los_cortes_pendientes(escenario):
    material = escenario["material"]
    _defecto(escenario, "3")
    _termino(escenario, 18)  # 1 sin cubrir y 2 por cortar.
    registrar_conteo(escenario["dueno"], material.pk, Decimal(0), "Conteo confirma", uuid4())
    reserva = _reserva(escenario)
    assert reserva.sin_cubrir_pendiente == 0 and reserva.conciliada_cantidad == 1
    assert reserva.por_cortar == 2 and reserva.faltante == 2
    assert reserva.conciliada_en is None
    assert cortado_sin_existencia() == {}
    assert ConciliacionFaltante.objects.get().origen.startswith("conteo:")


def test_conteo_con_diferencia_positiva_concilia_y_repone_al_aprobarse(escenario):
    material = escenario["material"]
    _defecto(escenario, "3")
    _termino(escenario, 18)  # Físico 0: 1 sin cubrir y 2 por cortar.
    conteo = registrar_conteo(escenario["dueno"], material.pk, Decimal(1), "Conteo", uuid4())
    assert _reserva(escenario).conciliada_cantidad == 0  # Con diferencia, al aprobar.
    aprobar_ajuste(usuario=escenario["dueno"], movimiento_id=conteo.movimiento_id)
    reserva = _reserva(escenario)
    # Absorbe lo cortado (1) y la diferencia de 1 vuelve a la reserva para un corte pendiente.
    assert reserva.conciliada_cantidad == 2 and reserva.repuesta == 1
    assert reserva.faltante == 1 and reserva.conciliada_en is None
    _invariantes(material)


def test_ajuste_negativo_directo_no_concilia(escenario):
    _sin_cubrir_tres(escenario)
    _entrada(escenario, "5")
    _ajuste(escenario, "-1")
    assert _reserva(escenario).conciliada_cantidad == 0
    assert not ConciliacionFaltante.objects.exists()


def test_reserva_sin_faltante_se_marca_conciliada_sin_gastar_la_entrada(escenario, empresa):
    material = escenario["material"]
    _defecto(escenario, "3")
    _entrada(escenario, "5")
    _termino(escenario, 20)  # El stock libre cubre las 3: faltante 0, aún visible.
    assert _reserva(escenario).faltante == 0
    otro = _otro_con_sin_cubrir(escenario, empresa, 508, "2")
    _recibir(escenario, _linea_compra(escenario, 2), 2)
    assert _reserva(escenario).conciliada_en is not None
    assert _reserva(escenario).conciliada_cantidad == 0
    assert _reserva(escenario, otro).conciliada_cantidad == 2
    assert _reserva(escenario, otro).conciliada_en is not None
    _invariantes(material)


# Regla 2 ---------------------------------------------------------------------------------


def test_disponible_real_descuenta_lo_cortado_sin_existencia(escenario):
    material = escenario["material"]
    _sin_cubrir_tres(escenario)
    material.refresh_from_db()
    assert material.disponible == 0  # RN-02 sin cambios: físico − reservado.
    assert disponible_real(material) == -3 and para_mostrar(disponible_real(material)) == 0
    _entrada(escenario, "5")
    material.refresh_from_db()
    assert disponibles_reales([material]) == {material.pk: Decimal(2)}
    assert material.stock_fisico == 5  # El físico no se toca.
    _ajuste(escenario, "1")  # Concilia 1 de lo cortado con su consumo diferido.
    material.refresh_from_db()
    assert material.stock_fisico == 5 and disponible_real(material) == 5 - 2


def test_reservar_al_aprobar_usa_el_disponible_real(escenario, empresa):
    _sin_cubrir_tres(escenario)
    _entrada(escenario, "5")  # Físico 5 libre, pero 3 ya se cortaron: quedan 2 reales.
    with pytest.raises(ValidationError, match="Stock insuficiente"):
        _pedido(509, empresa, escenario["dueno"], escenario["variante"], 3)
    assert not Reserva.objects.filter(pedido__numero=509).exists()
    _pedido(510, empresa, escenario["dueno"], escenario["variante"], 2)
    assert Reserva.objects.get(pedido__numero=510).cantidad == 2
    _invariantes(escenario["material"])


def test_materiales_del_pedido_muestran_el_disponible_real_sin_negativos(escenario, empresa):
    _sin_cubrir_tres(escenario)
    pedido = Pedido.objects.create(
        numero=511,
        cliente=empresa,
        canal=Canal.PRESENCIAL,
        creado_por=escenario["dueno"],
        estado=EstadoPedido.PENDIENTE_REVISION,
    )
    LineaPedido.objects.create(
        pedido=pedido, variante=escenario["variante"], cantidad=4, precio_neto=10000
    )
    (fila,) = materiales_de_pedido(pedido).lineas
    assert fila.disponible == 0 and fila.faltante == 4  # Nunca negativo en pantalla.
    _entrada(escenario, "5")
    (fila,) = materiales_de_pedido(pedido).lineas
    assert fila.disponible == 2 and fila.faltante == 2


def test_reserva_vigente_suma_su_pendiente_al_disponible_real(escenario):
    _entrada(escenario, "4")
    _defecto(escenario, "1")  # Sin descuento: el stock libre absorbe la merma.
    (fila,) = materiales_de_pedido(escenario["pedido"]).lineas
    assert fila.requerido == 20 and fila.disponible == 23


def test_inventario_muestra_lo_cortado_y_el_disponible_real(client, escenario):
    _sin_cubrir_tres(escenario)
    client.force_login(escenario["dueno"])
    respuesta = client.get(reverse("inventario"))
    (material,) = respuesta.context["materiales"]
    assert material.cortado_sin_existencia == 3 and material.disponible_real == 0
    html = respuesta.content.decode()
    assert "Cortado sin existencia" in html and "Conciliado" in html
    assert "-3" not in html.split("saldos-titulo")[1].split("</table>")[0]


# Consumo diferido -------------------------------------------------------------------------


def _consumos_diferidos():
    return MovimientoInventario.objects.filter(
        tipo=TipoMovimiento.CONSUMO, referencia__startswith="Consumo diferido"
    )


def test_recepcion_de_lo_cortado_sin_stock_deja_fisico_y_disponible_en_cero(escenario):
    material = escenario["material"]
    _sin_cubrir_tres(escenario)
    _recibir(escenario, _linea_compra(escenario, 3), 3)
    material.refresh_from_db()
    assert material.stock_fisico == 0 and material.stock_reservado == 0
    assert disponible_real(material) == 0
    (consumo,) = _consumos_diferidos()
    assert consumo.cantidad == -3 and "recepción" in consumo.referencia
    assert Bitacora.objects.filter(accion="consumo_diferido", entidad_id=consumo.pk).exists()
    assert _reserva(escenario).conciliada_en is not None
    _invariantes(material)


def test_recepcion_parcial_consume_solo_lo_conciliado(escenario):
    material = escenario["material"]
    _sin_cubrir_tres(escenario)
    linea = _linea_compra(escenario, 10)
    _recibir(escenario, linea, 2)
    material.refresh_from_db()
    assert material.stock_fisico == 0 and disponible_real(material) == -1
    assert [m.cantidad for m in _consumos_diferidos()] == [-2]
    _recibir(escenario, linea, 5)  # Concilia el 1 restante y deja 4 libres.
    material.refresh_from_db()
    assert material.stock_fisico == 4 and disponible_real(material) == 4
    assert sorted(m.cantidad for m in _consumos_diferidos()) == [-2, -1]
    _invariantes(material)


def test_reintento_de_la_recepcion_no_duplica_el_consumo(escenario):
    material = escenario["material"]
    _sin_cubrir_tres(escenario)
    linea = _linea_compra(escenario, 10)
    clave = uuid4()
    _recibir(escenario, linea, 3, clave=clave)
    _recibir(escenario, linea, 3, clave=clave)
    origen = ConciliacionFaltante.objects.get().origen
    with transaction.atomic():
        material.refresh_from_db()
        conciliar_faltantes(
            material, escenario["dueno"], "Repetida", origen=origen, entrada=Decimal(3)
        )
    material.refresh_from_db()
    assert material.stock_fisico == 0 and _consumos_diferidos().count() == 1
    assert Bitacora.objects.filter(accion="consumo_diferido").count() == 1


def test_el_conteo_no_genera_consumo_diferido(escenario):
    material = escenario["material"]
    _sin_cubrir_tres(escenario)
    _entrada(escenario, "5")  # Físico 5 registrado; en bodega quedan 2.
    conteo = registrar_conteo(escenario["dueno"], material.pk, Decimal(2), "Conteo", uuid4())
    aprobar_ajuste(usuario=escenario["dueno"], movimiento_id=conteo.movimiento_id)
    material.refresh_from_db()
    assert material.stock_fisico == 2 and disponible_real(material) == 2
    assert not _consumos_diferidos().exists()
    assert _reserva(escenario).conciliada_en is not None


def test_ajuste_positivo_de_cortes_pendientes_no_genera_consumo(escenario):
    _defecto(escenario, "3")
    _ajuste(escenario, "2")  # Todo vuelve a la reserva para los cortes pendientes.
    assert not _consumos_diferidos().exists()


# Consumos y mermas manuales ---------------------------------------------------------------


@pytest.mark.parametrize("tipo", [TipoMovimiento.CONSUMO, TipoMovimiento.MERMA])
def test_consumo_o_merma_manual_respeta_el_disponible_real(escenario, tipo):
    material = escenario["material"]
    _sin_cubrir_tres(escenario)
    _entrada(escenario, "5")  # Físico 5, reservado 0, pero 3 ya se cortaron: quedan 2.
    with pytest.raises(ValidationError, match="disponible real de HEB-M5"):
        registrar_movimiento(
            usuario=escenario["dueno"],
            material_id=material.pk,
            tipo=tipo,
            cantidad=Decimal(-3),
            clave=uuid4(),
            referencia="Uso manual",
        )
    clave = uuid4()
    datos = {
        "usuario": escenario["dueno"],
        "material_id": material.pk,
        "tipo": tipo,
        "cantidad": Decimal(-2),
        "clave": clave,
        "referencia": "Uso manual",
    }
    primero = registrar_movimiento(**datos)
    assert registrar_movimiento(**datos) == primero  # El reintento no se vuelve a validar.
    material.refresh_from_db()
    assert material.stock_fisico == 3 and disponible_real(material) == 0


def test_lista_de_materiales_muestra_el_disponible_real(client, escenario):
    _sin_cubrir_tres(escenario)
    _entrada(escenario, "5")
    client.force_login(escenario["dueno"])
    respuesta = client.get(reverse("materiales:lista"))
    (material,) = respuesta.context["materiales"]
    assert material.disponible_real == 2


def test_detalle_del_pedido_ya_no_atribuye_nada_a_descartes(client, escenario):
    _defecto(escenario, "3")
    _entrada(escenario, "1")
    _termino(escenario, 20)
    _recibir(escenario, _linea_compra(escenario, 2), 1)
    client.force_login(escenario["dueno"])
    html = client.get(reverse("ventas:detalle", args=[escenario["pedido"].numero])).content
    texto = html.decode()
    assert "1 cubierto con stock libre" in texto and "descartadas" not in texto
    assert "1 conciliado con compras, ajustes o conteos" in texto
