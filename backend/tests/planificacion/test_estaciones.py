"""M4: una estación no se desactiva mientras tenga órdenes o lotes pendientes en ella."""

from uuid import uuid4

import pytest
from django.core.exceptions import PermissionDenied, ValidationError
from django.urls import reverse

from apps.cuentas.models import Bitacora, Rol
from apps.planificacion.estaciones import guardar_estacion, ordenes_que_bloquean
from apps.planificacion.models import Estacion
from apps.produccion.avances import registrar_avance
from apps.produccion.models import EstadoProduccion
from apps.produccion.services import generar_orden
from apps.ventas.models import Canal, EstadoPedido, LineaPedido, Pedido

pytestmark = pytest.mark.django_db


@pytest.fixture
def escenario(crear_usuario, con_totp, empresa, variante):
    dueno = con_totp(crear_usuario(rol=Rol.DUENO))
    operario = crear_usuario(rol=Rol.OPERARIO)
    corte = Estacion.objects.create(nombre="Corte", orden=1, responsable=operario)
    control = Estacion.objects.create(nombre="Control", orden=2, responsable=operario)
    embalaje = Estacion.objects.create(nombre="Embalaje", orden=3, responsable=operario)
    pedido = Pedido.objects.create(
        numero=700,
        cliente=empresa,
        canal=Canal.PRESENCIAL,
        creado_por=dueno,
        estado=EstadoPedido.CONFIRMADO,
    )
    LineaPedido.objects.create(pedido=pedido, variante=variante, cantidad=20, precio_neto=10000)
    orden = generar_orden(usuario=dueno, numero_pedido=pedido.numero, maximo=50, clave=uuid4())
    return {
        "dueno": dueno,
        "operario": operario,
        "corte": corte,
        "control": control,
        "embalaje": embalaje,
        "pedido": pedido,
        "orden": orden,
    }


def _datos(estacion, activa):
    datos = {
        "accion": "estacion",
        "estacion-nombre": estacion.nombre,
        "estacion-orden": estacion.orden,
        "estacion-responsable": estacion.responsable_id,
    }
    if activa:
        datos["estacion-activa"] = "on"
    return datos


def _avance(escenario, estacion, tipo, cantidad):
    registrar_avance(
        usuario=escenario["operario"],
        codigo=escenario["orden"].lotes.get().codigo_qr,
        estacion_id=estacion.pk,
        tipo=tipo,
        cantidad=cantidad,
        clave=uuid4(),
    )


def test_no_desactiva_la_estacion_de_corte_de_una_orden_planificada(client, escenario):
    corte, orden = escenario["corte"], escenario["orden"]
    assert orden.estacion_corte_id == corte.pk
    client.force_login(escenario["dueno"])
    url = reverse("planificacion:estacion", args=[corte.pk])
    respuesta = client.post(url, _datos(corte, activa=False))
    assert respuesta.status_code == 200
    html = respuesta.content.decode()
    assert "No puedes desactivar Corte" in html
    assert f"estación de corte de las órdenes de trabajo N° {orden.numero}" in html
    corte.refresh_from_db()
    assert corte.activa
    assert not Bitacora.objects.filter(accion="configurar_estacion").exists()
    # Otros cambios de la misma estación siguen permitidos.
    assert client.post(url, {**_datos(corte, activa=True), "estacion-orden": 5}).status_code == 302
    corte.refresh_from_db()
    assert corte.orden == 5 and corte.activa


def test_no_desactiva_una_estacion_con_correas_por_iniciar_o_en_curso(client, escenario):
    corte, control, embalaje = escenario["corte"], escenario["control"], escenario["embalaje"]
    numero = escenario["orden"].numero
    assert ordenes_que_bloquean(control) == ([], [])
    _avance(escenario, corte, "inicio", 20)
    _avance(escenario, corte, "termino", 10)
    assert ordenes_que_bloquean(control) == ([], [numero])
    assert ordenes_que_bloquean(corte) == ([numero], [numero])
    with pytest.raises(ValidationError, match=f"en curso de las órdenes de trabajo N° {numero}"):
        guardar_estacion(
            usuario=escenario["dueno"], estacion=Estacion(**_campos(control, activa=False))
        )
    control.refresh_from_db()
    assert control.activa
    # Embalaje aún no recibe correas: se puede desactivar y el lote la omitirá.
    client.force_login(escenario["dueno"])
    url = reverse("planificacion:estacion", args=[embalaje.pk])
    assert client.post(url, _datos(embalaje, activa=False)).status_code == 302
    embalaje.refresh_from_db()
    assert not embalaje.activa
    assert Bitacora.objects.filter(accion="configurar_estacion", entidad_id=embalaje.pk).exists()


def test_se_puede_desactivar_cuando_la_orden_termina(escenario):
    corte, orden = escenario["corte"], escenario["orden"]
    orden.lotes.update(estado=EstadoProduccion.TERMINADO)
    orden.estado = EstadoProduccion.TERMINADO
    orden.save(update_fields=["estado"])
    corte.activa = False
    guardar_estacion(usuario=escenario["dueno"], estacion=corte)
    corte.refresh_from_db()
    assert not corte.activa


def test_mensaje_resume_muchas_ordenes(escenario, empresa, variante):
    for numero in range(701, 712):
        pedido = Pedido.objects.create(
            numero=numero,
            cliente=empresa,
            canal=Canal.PRESENCIAL,
            creado_por=escenario["dueno"],
            estado=EstadoPedido.CONFIRMADO,
        )
        LineaPedido.objects.create(pedido=pedido, variante=variante, cantidad=5, precio_neto=1)
        generar_orden(usuario=escenario["dueno"], numero_pedido=numero, maximo=50, clave=uuid4())
    corte = escenario["corte"]
    corte.activa = False
    with pytest.raises(ValidationError, match=r"y 2 más"):
        guardar_estacion(usuario=escenario["dueno"], estacion=corte)


def test_permisos_negativos_al_desactivar(client, escenario, administracion, con_totp):
    corte = escenario["corte"]
    url = reverse("planificacion:estacion", args=[corte.pk])
    client.force_login(con_totp(administracion))
    assert client.post(url, _datos(corte, activa=False)).status_code == 403
    client.force_login(escenario["operario"])
    assert client.post(url, _datos(corte, activa=False)).status_code == 403
    corte.activa = False
    with pytest.raises(PermissionDenied):
        guardar_estacion(usuario=administracion, estacion=corte)
    corte.refresh_from_db()
    assert corte.activa


def _campos(estacion, *, activa):
    return {
        "pk": estacion.pk,
        "nombre": estacion.nombre,
        "orden": estacion.orden,
        "responsable_id": estacion.responsable_id,
        "activa": activa,
    }
