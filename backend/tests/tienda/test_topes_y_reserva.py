"""Topes del checkout público y reserva de materiales al autorizar el pago."""

from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from decimal import Decimal
from threading import Barrier
from uuid import uuid4

import pytest
from django.core.exceptions import ValidationError
from django.db import IntegrityError, connection, connections, transaction
from django.test import Client
from django.urls import reverse
from django.utils import timezone

from apps.catalogo.models import Material
from apps.compras.models import AlertaAbastecimiento
from apps.cuentas.models import Bitacora, Rol
from apps.facturacion.models import EstadoPago, Pago
from apps.inventario.models import EstadoReserva, Reserva
from apps.inventario.reservas import reservar_materiales
from apps.planificacion.models import ParametrosPlanificacion
from apps.tienda import checkout
from apps.tienda.models import EncargoTienda, ParametrosTienda
from apps.tienda.tasks import conciliar_pagos_vencidos
from apps.tienda.views import CLAVE_SESION
from apps.ventas.models import EstadoPedido, Pedido

from .conftest import con_sesion, nueva_cuenta

pytestmark = pytest.mark.django_db


@pytest.fixture(autouse=True)
def _sin_temporada_alta(db):
    """Los topes usan el cupo normal: en meses de temporada alta el cupo sube y la prueba
    dependería de la fecha en que se ejecuta."""
    ParametrosPlanificacion.objects.update_or_create(pk=1, defaults={"meses_peak": ""})


DATOS = {
    "nombre": "Ana Compradora",
    "direccion": "Calle Uno 123",
    "ciudad": "Chillán",
    "opcion_pago": "abono",
}


def _agregar(navegador, variante, cantidad):
    return navegador.post(
        reverse("tienda:inicio"),
        {"accion": "agregar", "variante": variante.pk, "cantidad": cantidad},
        follow=True,
    )


def _encargo(variante, cantidad, numero=0):
    """Crea un encargo de `cantidad` correas por el checkout, con un contacto propio."""
    navegador = con_sesion(Client())
    _agregar(navegador, variante, cantidad)
    url = reverse("tienda:checkout")
    respuesta = navegador.get(url)
    datos = {
        **DATOS,
        "clave": respuesta.context["formulario"]["clave"].value(),
        "telefono": f"9100000{numero:02d}",
    }
    return navegador.post(url, datos), navegador


def _con_carro(variante, cantidad):
    """Navegador con un carro escrito directo en la sesión (sin pasar por la vista)."""
    navegador = con_sesion(Client())
    sesion = navegador.session
    sesion[CLAVE_SESION] = {str(variante.pk): cantidad}
    sesion.save()
    return navegador


# 1) Tope por encargo.


def test_tope_por_encargo_al_agregar_y_actualizar_el_carro(client, variante, material):
    texto = _agregar(client, variante, 21).content.decode()
    assert "hasta 20 correas por encargo" in texto and "portal de empresas" in texto
    assert not client.session.get(CLAVE_SESION)
    _agregar(client, variante, 15)
    # El tope cuenta todo el carro, no solo la cantidad agregada.
    texto = _agregar(client, variante, 6).content.decode()
    assert "hasta 20 correas por encargo" in texto
    assert client.session[CLAVE_SESION] == {str(variante.pk): 15}
    respuesta = client.post(
        reverse("tienda:inicio"),
        {"accion": "actualizar", "variante": variante.pk, "cantidad": 21},
        follow=True,
    )
    assert "hasta 20 correas por encargo" in respuesta.content.decode()
    assert client.session[CLAVE_SESION] == {str(variante.pk): 15}
    _agregar(client, variante, 5)
    assert client.session[CLAVE_SESION] == {str(variante.pk): 20}
    assert 'max="20"' in client.get(reverse("tienda:inicio")).content.decode()


def test_tope_es_editable(client, variante, material):
    ParametrosTienda.objects.update_or_create(pk=1, defaults={"max_correas_encargo": 30})
    _agregar(client, variante, 25)
    assert client.session[CLAVE_SESION] == {str(variante.pk): 25}


def test_tope_por_encargo_al_cotizar_y_en_un_post_directo(variante, material):
    navegador = _con_carro(variante, 25)
    inicio = navegador.get(reverse("tienda:inicio"))
    assert (
        inicio.context["sobre_tope"] and "Continuar con el encargo" not in inicio.content.decode()
    )
    url = reverse("tienda:checkout")
    assert "hasta 20 correas por encargo" in navegador.get(url).content.decode()
    # Un POST directo con un carro manipulado tampoco pasa: el servidor vuelve a cotizar.
    respuesta = navegador.post(url, {**DATOS, "clave": str(uuid4()), "telefono": "9"})
    assert "hasta 20 correas por encargo" in respuesta.content.decode()
    assert not Pedido.objects.exists()
    with pytest.raises(ValidationError, match="hasta 20 correas"):
        checkout.cotizar({str(variante.pk): 21}, timezone.localdate())
    with pytest.raises(ValidationError, match="hasta 20 correas"):
        checkout.preparar_encargo(
            uuid4(),
            {str(variante.pk): 21},
            {},
            {**DATOS, "telefono": "922222222"},
            nueva_cuenta(),
        )
    assert not Pedido.objects.exists()


@pytest.mark.parametrize("valor", [0, 50, 51])
def test_parametro_de_tope_nunca_llega_al_volumen_mayorista(valor):
    parametros = ParametrosTienda.vigentes()
    parametros.max_correas_encargo = valor
    with pytest.raises(ValidationError):
        parametros.full_clean()
    with pytest.raises(IntegrityError), transaction.atomic():
        ParametrosTienda.objects.filter(pk=1).update(max_correas_encargo=valor)


def test_parametros_por_defecto_y_porcentaje_valido():
    parametros = ParametrosTienda.vigentes()
    assert (parametros.max_correas_encargo, parametros.porcentaje_pendientes) == (20, 30)
    parametros.max_correas_encargo = 49
    parametros.full_clean()
    parametros.porcentaje_pendientes = 101
    with pytest.raises(ValidationError):
        parametros.full_clean()


# 2) Tope global de encargos esperando pago (30 % de 46 = 13,8 correas).


def test_tope_global_de_pendientes_considera_solo_los_no_vencidos(variante, material):
    assert _encargo(variante, 10, 1)[0].status_code == 200
    respuesta, _ = _encargo(variante, 4, 2)
    assert checkout.MENSAJE_PENDIENTES in respuesta.content.decode()
    assert Pedido.objects.count() == 1 and Pago.objects.count() == 1
    assert EncargoTienda.objects.count() == 1
    assert _encargo(variante, 3, 3)[0].status_code == 200  # 13 correas: cabe.
    assert Pedido.objects.count() == 2
    # Un encargo vencido ya no cuenta, aunque siga ocupando cupo hasta conciliarse.
    EncargoTienda.objects.update(vence_en=timezone.now() - timedelta(seconds=1))
    respuesta, _ = _encargo(variante, 13, 4)
    assert checkout.MENSAJE_PENDIENTES not in respuesta.content.decode()
    assert Pedido.objects.count() == 3
    # Ninguno de los pendientes reservó materiales.
    assert not Reserva.objects.exists()


def test_un_encargo_solo_pasa_aunque_supere_el_porcentaje(variante, material):
    assert _encargo(variante, 20, 1)[0].status_code == 200
    respuesta, _ = _encargo(variante, 1, 2)
    assert checkout.MENSAJE_PENDIENTES in respuesta.content.decode()
    ParametrosTienda.objects.update_or_create(pk=1, defaults={"porcentaje_pendientes": 100})
    assert checkout.MENSAJE_PENDIENTES not in _encargo(variante, 1, 3)[0].content.decode()
    assert Pedido.objects.count() == 2


@pytest.mark.django_db(transaction=True)
@pytest.mark.skipif(connection.vendor != "postgresql", reason="Requiere bloqueo de filas real")
def test_dos_encargos_simultaneos_compiten_por_el_tope_global(variante, material):
    _encargo(variante, 7, 1)  # Ya hay correas esperando pago.
    cantidades = {str(variante.pk): 6}
    resumen = checkout.cotizar(cantidades, timezone.localdate()).resumen()
    barrera = Barrier(2, timeout=15)
    cuentas = [nueva_cuenta(), nueva_cuenta()]

    def crear(numero):
        barrera.wait()
        try:
            checkout.preparar_encargo(
                uuid4(),
                cantidades,
                resumen,
                {**DATOS, "telefono": f"93333333{numero}"},
                cuentas[numero],
            )
            return "creado"
        except ValidationError as error:
            return error.messages[0]
        finally:
            connections.close_all()

    with ThreadPoolExecutor(max_workers=2) as hilos:
        resultados = sorted(hilos.map(crear, range(2), timeout=30))
    # 7 + 6 = 13 cabe; 7 + 6 + 6 = 19 supera 13,8: solo uno de los dos pasa.
    assert resultados == sorted(["creado", checkout.MENSAJE_PENDIENTES])
    assert Pedido.objects.count() == 2


# 3) Reserva al pagar.


def _autorizar(navegador):
    return navegador.post(reverse("tienda:simular"), {"resultado": "autorizar"})


def _interno(crear_usuario, con_totp):
    navegador = Client()
    navegador.force_login(con_totp(crear_usuario(rol=Rol.JEFE_COMERCIAL)))
    return navegador


def test_autorizar_reserva_en_la_misma_transaccion(variante, material):
    _, navegador = _encargo(variante, 2, 1)
    material.refresh_from_db()
    assert material.stock_reservado == 0 and not Reserva.objects.exists()
    _autorizar(navegador)
    material.refresh_from_db()
    reserva = Reserva.objects.get()
    assert reserva.estado == EstadoReserva.VIGENTE and reserva.cantidad == Decimal("0.20")
    assert reserva.descontada == 0 and material.stock_reservado == Decimal("0.20")
    assert not EncargoTienda.objects.get().sin_material
    assert not Bitacora.objects.filter(accion=checkout.ACCION_SIN_MATERIAL).exists()


@pytest.mark.parametrize(("reservado", "falta"), [("0", "0.20"), ("0.15", "0.05")])
def test_autorizar_sin_material_confirma_marca_alerta_y_avisa(
    variante, material, crear_usuario, con_totp, reservado, falta
):
    _, navegador = _encargo(variante, 2, 1)
    # Mientras el cliente pagaba, otro pedido reservó 1 piel y solo queda `reservado` libre.
    Material.objects.filter(pk=material.pk).update(
        stock_fisico=Decimal(reservado) + 1, stock_reservado=1
    )
    _autorizar(navegador)
    pago = Pago.objects.get()
    pedido = Pedido.objects.get()
    encargo = EncargoTienda.objects.get()
    assert pago.estado == EstadoPago.AUTORIZADO and pedido.estado == EstadoPedido.CONFIRMADO
    assert pedido.fecha_comprometida is not None
    assert encargo.sin_material and "CU-TIENDA" in encargo.sin_material_detalle
    reserva = Reserva.objects.get()
    assert reserva.cantidad == Decimal("0.20") and reserva.descontada == Decimal(falta)
    assert reserva.faltante == Decimal(falta) and reserva.pendiente == Decimal(reservado)
    material.refresh_from_db()
    assert material.stock_reservado == 1 + Decimal(reservado)
    alerta = AlertaAbastecimiento.objects.get(material=material, cerrada_en__isnull=True)
    assert alerta.fecha_quiebre == timezone.localdate()
    registro = Bitacora.objects.get(accion=checkout.ACCION_SIN_MATERIAL)
    assert registro.entidad_id == pago.pk and "CU-TIENDA" in registro.motivo
    assert Bitacora.objects.filter(accion="autorizar_pago_webpay").count() == 1

    interno = _interno(crear_usuario, con_totp)
    detalle = interno.get(reverse("ventas:detalle", args=[pedido.numero])).content.decode()
    assert detalle.count("Pagado sin material reservado") == 1
    bandeja = interno.get(reverse("ventas:bandeja"))
    texto = bandeja.content.decode()
    assert "1 pedido de la tienda pagado sin material reservado" in texto
    filtrada = interno.get(reverse("ventas:bandeja") + "?sin_material=1")
    assert [p.pk for p in filtrada.context["pedidos"]] == [pedido.pk]


def test_aviso_sin_material_sale_de_la_bandeja_al_cancelar(
    variante, material, crear_usuario, con_totp
):
    _, navegador = _encargo(variante, 2, 1)
    Material.objects.filter(pk=material.pk).update(stock_fisico=0)
    _autorizar(navegador)
    interno = _interno(crear_usuario, con_totp)
    assert interno.get(reverse("ventas:bandeja")).context["sin_material_pendientes"] == 1
    Pedido.objects.update(estado=EstadoPedido.CANCELADO)
    assert interno.get(reverse("ventas:bandeja")).context["sin_material_pendientes"] == 0


def test_autorizar_con_receta_rota_registra_el_pago_y_marca(monkeypatch, variante, material):
    _, navegador = _encargo(variante, 1, 1)

    def falla(pedido, **_):
        raise ValidationError("El pedido necesita listas de materiales completas para reservar.")

    monkeypatch.setattr(checkout, "reservar_materiales", falla)
    _autorizar(navegador)
    encargo = EncargoTienda.objects.get()
    assert encargo.pago.estado == EstadoPago.AUTORIZADO
    assert Pedido.objects.get().estado == EstadoPedido.CONFIRMADO
    assert encargo.sin_material and "listas de materiales" in encargo.sin_material_detalle
    assert not Reserva.objects.exists()
    assert Bitacora.objects.filter(accion=checkout.ACCION_SIN_MATERIAL).count() == 1


def test_rechazo_y_vencimiento_sin_reservas_que_liberar(variante, material):
    _, navegador = _encargo(variante, 1, 1)
    navegador.post(reverse("tienda:simular"), {"resultado": "rechazar"})
    _encargo(variante, 1, 2)
    EncargoTienda.objects.filter(pago__estado=EstadoPago.PENDIENTE).update(
        vence_en=timezone.now() - timedelta(minutes=3)
    )
    assert conciliar_pagos_vencidos() == 1
    assert set(Pedido.objects.values_list("estado", flat=True)) == {EstadoPedido.CANCELADO}
    assert set(Pago.objects.values_list("estado", flat=True)) == {EstadoPago.RECHAZADO}
    assert not Reserva.objects.exists()
    material.refresh_from_db()
    assert material.stock_reservado == 0


def _reservar_como_antes(pedido):
    """Encargo creado antes de reservar al pagar: tiene su reserva desde el checkout."""
    with transaction.atomic():
        reservar_materiales(Pedido.objects.select_for_update().get(pk=pedido.pk))


@pytest.mark.parametrize("cierre", ["rechazar", "vencer", "revision"])
def test_encargo_antiguo_con_reserva_se_sigue_liberando(variante, material, cierre):
    _, navegador = _encargo(variante, 1, 1)
    encargo = EncargoTienda.objects.get()
    _reservar_como_antes(encargo.pago.pedido)
    material.refresh_from_db()
    assert material.stock_reservado == Decimal("0.10")
    if cierre == "rechazar":
        navegador.post(reverse("tienda:simular"), {"resultado": "rechazar"})
    elif cierre == "vencer":
        EncargoTienda.objects.update(vence_en=timezone.now() - timedelta(minutes=3))
        conciliar_pagos_vencidos()
    else:
        with transaction.atomic():
            checkout._enviar_a_revision(
                checkout._bloquear_encargo(encargo.pk), "revisar_pago_webpay", "Prueba"
            )
    assert Pedido.objects.get().estado == EstadoPedido.CANCELADO
    assert Reserva.objects.get().estado == EstadoReserva.LIBERADA
    material.refresh_from_db()
    assert material.stock_reservado == 0


def test_encargo_antiguo_con_reserva_no_reserva_dos_veces_al_pagar(variante, material):
    _, navegador = _encargo(variante, 1, 1)
    _reservar_como_antes(EncargoTienda.objects.get().pago.pedido)
    _autorizar(navegador)
    assert Pedido.objects.get().estado == EstadoPedido.CONFIRMADO
    assert Reserva.objects.count() == 1
    material.refresh_from_db()
    assert material.stock_reservado == Decimal("0.10")
