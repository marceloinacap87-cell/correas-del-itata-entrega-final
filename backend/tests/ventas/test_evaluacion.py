"""Evaluación interna y separación entre estimación, aprobación y reserva."""

from datetime import timedelta
from io import StringIO
from uuid import uuid4

import pytest
import time_machine
from django.core.management import call_command
from django.urls import reverse
from django.utils import timezone

from apps.catalogo.models import Material, Variante
from apps.compras.models import EstadoCompra, LineaCompra, OrdenCompra, ProveedorMaterial
from apps.cuentas.models import Bitacora, Rol
from apps.inventario.models import Reserva, ResultadoRevision
from apps.inventario.revisiones import revisar_materiales
from apps.planificacion.models import Calendario, Estacion, TiempoEstandar
from apps.ventas.models import Canal, Cliente, EstadoPedido, LineaPedido, Pedido
from apps.ventas.tasks import vencer_propuestas

pytestmark = pytest.mark.django_db


def test_dueno_configura_estacion_con_responsable_operario(client, crear_usuario, con_totp):
    client.force_login(con_totp(crear_usuario(rol=Rol.DUENO)))
    operario = crear_usuario(rol=Rol.OPERARIO)
    datos = {
        "accion": "estacion",
        "estacion-nombre": "Corte",
        "estacion-orden": 1,
        "estacion-responsable": operario.pk,
        "estacion-activa": "on",
    }
    assert client.post(reverse("planificacion:configurar"), datos).status_code == 302
    estacion = Estacion.objects.get(nombre="Corte")
    assert estacion.responsable_id == operario.pk
    editar = reverse("planificacion:estacion", args=[estacion.pk])
    assert client.post(editar, {**datos, "estacion-orden": 2}).status_code == 302
    estacion.refresh_from_db()
    assert estacion.orden == 2
    assert (
        Bitacora.objects.filter(accion="configurar_estacion", entidad_id=estacion.pk).count() == 2
    )


@time_machine.travel("2026-11-10 11:00:00+00:00", tick=False)
def test_configurar_tiempo_y_cierre_cambia_fecha(
    client, jefe_comercial, crear_usuario, con_totp, pedido
):
    configurar = reverse("planificacion:configurar")
    evaluar = reverse("ventas:evaluar", args=[pedido.numero])
    client.force_login(con_totp(jefe_comercial))
    assert client.get(configurar).status_code == 403
    assert client.post(configurar, {"accion": "calendario"}).status_code == 403
    client.force_login(con_totp(crear_usuario(rol=Rol.DUENO)))
    assert "Calendario del taller" in client.get(configurar).content.decode()
    client.post(evaluar)
    pedido.refresh_from_db()
    original = pedido.fecha_sugerida

    estacion = Estacion.objects.get(nombre="Corte")
    producto = pedido.lineas.get().variante.producto
    datos = {
        "accion": "tiempo",
        "tiempo-estacion": estacion.pk,
        "tiempo-producto": producto.pk,
        "tiempo-minutos_100u": "3000",
        "tiempo-preparacion_min": "60",
        "tiempo-vigente_desde": timezone.localdate().isoformat(),
        "tiempo-motivo": "Medición en taller",
    }
    assert client.post(configurar, datos).status_code == 302
    assert client.post(configurar, datos).status_code == 302
    assert Bitacora.objects.filter(accion="configurar_tiempo").count() == 1
    assert TiempoEstandar.objects.filter(estacion=estacion, producto=producto).count() == 2
    client.post(evaluar)
    pedido.refresh_from_db()
    fecha_lenta = pedido.fecha_sugerida
    assert fecha_lenta > original

    cierre = {
        "accion": "calendario",
        "calendario-fecha": fecha_lenta.isoformat(),
        "calendario-minutos_disponibles": "0",
        "calendario-motivo": "Mantención eléctrica",
    }
    assert client.post(configurar, cierre).status_code == 302
    client.post(evaluar)
    pedido.refresh_from_db()
    assert pedido.fecha_sugerida > fecha_lenta
    excepcion = Calendario.objects.get(fecha=fecha_lenta, estacion__isnull=True)
    assert (
        client.post(reverse("planificacion:quitar_excepcion", args=[excepcion.pk])).status_code
        == 302
    )
    client.post(evaluar)
    pedido.refresh_from_db()
    assert pedido.fecha_sugerida == fecha_lenta


@pytest.fixture
def pedido(jefe_comercial, monkeypatch):
    monkeypatch.delenv("CLAVE_DEMO", raising=False)
    call_command("cargar_caso", forzar=True, stdout=StringIO())
    cliente = Cliente.objects.get(codigo="CL-04")
    variante = Variante.objects.get(producto__codigo="C4-L", color="negro", largo_cm=100)
    pedido = Pedido.objects.create(
        numero=999,
        cliente=cliente,
        creado_por=jefe_comercial,
        canal=Canal.PRESENCIAL,
        fecha_solicitada=timezone.localdate() + timedelta(days=30),
        clave_operacion=uuid4(),
    )
    LineaPedido.objects.create(pedido=pedido, variante=variante, cantidad=50, precio_neto=10000)
    return pedido


def test_evaluar_y_aprobar_son_acciones_separadas(
    client, jefe_comercial, crear_usuario, con_totp, pedido
):
    client.force_login(con_totp(jefe_comercial))
    url = reverse("ventas:evaluar", args=[pedido.numero])
    assert client.get(url).status_code == 405
    respuesta = client.post(url, follow=True)
    assert "Factor limitante" in respuesta.content.decode()
    pedido.refresh_from_db()
    assert pedido.estado == EstadoPedido.EVALUADO
    assert pedido.fecha_sugerida and pedido.fecha_comprometida is None
    assert not Reserva.objects.filter(pedido=pedido).exists()
    assert Bitacora.objects.filter(accion="evaluar_pedido", entidad_id=pedido.pk).count() == 1

    dueno = con_totp(crear_usuario(rol=Rol.DUENO))
    revisar_materiales(
        usuario=dueno,
        numero=pedido.numero,
        resultado=ResultadoRevision.VISTO_BUENO,
        clave=uuid4(),
    )
    client.force_login(dueno)
    client.post(
        reverse("ventas:decidir_propuesta", args=[pedido.numero]),
        {"accion": "aprobar", "fecha": pedido.fecha_sugerida.isoformat()},
    )
    pedido.refresh_from_db()
    assert pedido.estado == EstadoPedido.APROBADO
    assert Reserva.objects.filter(pedido=pedido).exists()


def test_un_cliente_no_puede_evaluar(client, crear_usuario, pedido):
    cliente = crear_usuario(rol=Rol.CLIENTE_EMPRESA, cliente=pedido.cliente)
    client.force_login(cliente)
    assert client.post(reverse("ventas:evaluar", args=[pedido.numero])).status_code == 403
    pedido.refresh_from_db()
    assert pedido.estado == EstadoPedido.PENDIENTE_REVISION


def test_faltante_usa_recepcion_pendiente_sin_reservarla(client, jefe_comercial, con_totp, pedido):
    material = Material.objects.get(codigo="CUE-NEG")
    material.stock_fisico = 0
    material.save(update_fields=["stock_fisico"])
    oferta = ProveedorMaterial.objects.get(material=material, es_respaldo=True)
    fecha = timezone.localdate() + timedelta(days=20)
    orden = OrdenCompra.objects.create(
        proveedor=oferta.proveedor,
        aprobado_por=jefe_comercial,
        estado=EstadoCompra.EMITIDA,
        fecha_estimada=fecha,
        clave_operacion=uuid4(),
    )
    LineaCompra.objects.create(
        orden=orden,
        material=material,
        cantidad=10,
        precio_neto=oferta.precio_neto,
    )
    client.force_login(con_totp(jefe_comercial))
    client.post(reverse("ventas:evaluar", args=[pedido.numero]))
    pedido.refresh_from_db()
    assert pedido.fecha_sugerida >= fecha
    assert pedido.limitante == "material:CUE-NEG"
    assert not Reserva.objects.exists()


def test_alternativas_calculan_respaldo_parcial_y_margen(client, jefe_comercial, con_totp, pedido):
    Pedido.objects.exclude(pk=pedido.pk).update(estado=EstadoPedido.CANCELADO)
    material = Material.objects.get(codigo="CUE-NEG")
    material.stock_fisico = 1
    material.save(update_fields=["stock_fisico"])
    oferta = ProveedorMaterial.objects.get(material=material, es_respaldo=True)
    hoy = timezone.localdate()
    pedido.fecha_solicitada = hoy + timedelta(days=15)
    pedido.save(update_fields=["fecha_solicitada"])
    orden = OrdenCompra.objects.create(
        proveedor=oferta.proveedor,
        aprobado_por=jefe_comercial,
        estado=EstadoCompra.EMITIDA,
        fecha_estimada=hoy + timedelta(days=25),
        clave_operacion=uuid4(),
    )
    LineaCompra.objects.create(
        orden=orden, material=material, cantidad=10, precio_neto=oferta.precio_neto
    )
    client.force_login(con_totp(jefe_comercial))
    respuesta = client.get(reverse("ventas:alternativas", args=[pedido.numero]))
    comparacion = respuesta.context["comparacion"]
    assert 0 < comparacion.entrega_parcial < 50
    assert comparacion.compras[0].proveedor == oferta.proveedor.nombre
    assert comparacion.compras[0].fecha < comparacion.fecha_base
    assert comparacion.compras[0].cantidad % oferta.lote_minimo == 0
    assert comparacion.margen == comparacion.ingreso_neto - comparacion.costo_material
    pedido.refresh_from_db()
    assert pedido.estado == EstadoPedido.PENDIENTE_REVISION
    assert not Reserva.objects.exists()


@pytest.mark.parametrize("aceptar", [False, True])
@time_machine.travel("2026-11-13 14:00:00+00:00", tick=False)
def test_autorizacion_de_credito_y_vencimiento(client, crear_usuario, con_totp, pedido, aceptar):
    pedido.cliente.cupo_credito = 1
    pedido.cliente.save(update_fields=["cupo_credito"])
    dueno = con_totp(crear_usuario(rol=Rol.DUENO))
    client.force_login(dueno)
    client.post(reverse("ventas:evaluar", args=[pedido.numero]))
    pedido.refresh_from_db()
    revisar_materiales(
        usuario=dueno,
        numero=pedido.numero,
        resultado=ResultadoRevision.VISTO_BUENO,
        clave=uuid4(),
    )
    url = reverse("ventas:decidir_propuesta", args=[pedido.numero])
    aprobacion = {"accion": "aprobar", "fecha": pedido.fecha_sugerida.isoformat()}
    client.post(url, aprobacion)
    pedido.refresh_from_db()
    assert pedido.estado == EstadoPedido.EVALUADO
    assert not Reserva.objects.exists()
    client.post(url, {**aprobacion, "autoriza_credito": "true", "motivo": "Autorización de prueba"})
    pedido.refresh_from_db()
    assert pedido.estado == EstadoPedido.APROBADO
    assert timezone.localtime(pedido.vence_propuesta).date().isoformat() == "2026-11-18"
    assert Bitacora.objects.filter(accion="autorizar_exceso_credito", entidad_id=pedido.pk).exists()
    assert vencer_propuestas() == 0
    if aceptar:
        client.post(url, {"accion": "confirmar"})
    with time_machine.travel(pedido.vence_propuesta + timedelta(minutes=1), tick=False):
        if not aceptar:
            client.post(url, {"accion": "confirmar"})
        assert vencer_propuestas() == (0 if aceptar else 1)
        assert vencer_propuestas() == 0
    pedido.refresh_from_db()
    assert pedido.estado == (EstadoPedido.CONFIRMADO if aceptar else EstadoPedido.RECHAZADO)
    assert Reserva.objects.filter(pedido=pedido, estado="vigente").exists() == aceptar
    cierres = Bitacora.objects.filter(accion="vencer_propuesta", entidad_id=pedido.pk)
    assert cierres.count() == (0 if aceptar else 1)
    # El cierre automático no se atribuye al dueño que aprobó la propuesta.
    assert all(cierre.usuario_id is None for cierre in cierres)


def test_simulacion_muestra_desplazamientos_sin_persistir(client, crear_usuario, con_totp, pedido):
    pedido.lineas.update(cantidad=150)
    variante = pedido.lineas.get().variante
    pendientes = Pedido.objects.filter(estado=EstadoPedido.CONFIRMADO).count()
    adicionales = Pedido.objects.bulk_create(
        Pedido(
            numero=1100 + indice,
            cliente=pedido.cliente,
            creado_por=pedido.creado_por,
            canal=Canal.PRESENCIAL,
            estado=EstadoPedido.CONFIRMADO,
            fecha_comprometida=timezone.localdate() + timedelta(days=7 + indice),
        )
        for indice in range(29 - pendientes)
    )
    LineaPedido.objects.bulk_create(
        LineaPedido(pedido=adicional, variante=variante, cantidad=50, precio_neto=10000)
        for adicional in adicionales
    )
    client.force_login(con_totp(crear_usuario(rol=Rol.DUENO)))
    antes = list(Pedido.objects.order_by("pk").values())
    eventos = Bitacora.objects.count()
    respuesta = client.get(reverse("ventas:simular", args=[pedido.numero]))
    assert respuesta.status_code == 200
    impactos = respuesta.context["impactos"]
    urgente = next(fila for fila in impactos if fila.numero == pedido.numero)
    assert urgente.cambio_dias < 0
    assert any(fila.cambio_dias > 0 for fila in impactos)
    assert list(Pedido.objects.order_by("pk").values()) == antes
    assert Bitacora.objects.count() == eventos
    assert not Reserva.objects.exists()
