"""HU-21: la historia del lote muestra pedido, materiales, estaciones y despacho."""

from decimal import Decimal
from uuid import uuid4

import pytest
import time_machine
from django.db import transaction
from django.urls import reverse
from django.utils import timezone

from apps.catalogo.models import LineaLista, ListaMateriales, Material, TipoMaterial, Unidad
from apps.cuentas.models import Rol
from apps.inventario.reservas import reservar_materiales
from apps.planificacion.models import Estacion
from apps.produccion.avances import registrar_avance
from apps.produccion.defectos import registrar_defecto
from apps.produccion.models import ResolucionDefecto
from apps.produccion.services import generar_orden
from apps.ventas.models import (
    Canal,
    Despacho,
    EstadoPedido,
    LineaDespacho,
    LineaPedido,
    MedioDespacho,
    Pedido,
    ValidacionDespacho,
)

pytestmark = pytest.mark.django_db


@pytest.fixture
def escenario(crear_usuario, con_totp, empresa, variante):
    dueno = con_totp(crear_usuario(rol=Rol.DUENO))
    operario = crear_usuario(rol=Rol.OPERARIO)
    corte = Estacion.objects.create(nombre="Corte", orden=1, responsable=operario)
    costura = Estacion.objects.create(nombre="Costura", orden=2, responsable=operario)
    material = Material.objects.create(
        codigo="HEB-HIS",
        nombre="Hebilla historial",
        tipo=TipoMaterial.HEBILLA,
        unidad=Unidad.UNIDAD,
        stock_fisico=50,
    )
    lista = ListaMateriales.objects.create(
        variante=variante, version=1, vigente_desde=timezone.localdate()
    )
    LineaLista.objects.create(lista=lista, material=material, cantidad=1)
    pedido = Pedido.objects.create(
        numero=777,
        cliente=empresa,
        canal=Canal.PRESENCIAL,
        creado_por=dueno,
        estado=EstadoPedido.CONFIRMADO,
        fecha_comprometida=timezone.localdate(),
    )
    LineaPedido.objects.create(pedido=pedido, variante=variante, cantidad=10, precio_neto=10000)
    with transaction.atomic():
        reservar_materiales(Pedido.objects.select_for_update().get(pk=pedido.pk))
    orden = generar_orden(usuario=dueno, numero_pedido=pedido.numero, maximo=50, clave=uuid4())
    lote = orden.lotes.get()

    def avance(estacion, tipo, cantidad):
        registrar_avance(
            usuario=operario,
            codigo=lote.codigo_qr,
            estacion_id=estacion.pk,
            tipo=tipo,
            cantidad=cantidad,
            clave=uuid4(),
        )

    with time_machine.travel("2026-11-20 12:00:00+00:00", tick=False) as viaje:
        avance(corte, "inicio", 10)
        viaje.move_to("2026-11-20 13:30:00+00:00")
        avance(corte, "termino", 10)
        viaje.move_to("2026-11-20 14:00:00+00:00")
        avance(costura, "inicio", 10)
        registrar_defecto(
            usuario=operario,
            codigo=lote.codigo_qr,
            estacion_id=costura.pk,
            causa="Costura torcida",
            cantidad=1,
            resolucion=ResolucionDefecto.REPARAR,
            clave=uuid4(),
        )
        viaje.move_to("2026-11-20 14:45:00+00:00")
        avance(costura, "termino", 10)
    despacho = Despacho.objects.create(
        pedido=pedido,
        fecha=timezone.localdate(),
        medio=MedioDespacho.COURIER,
        bultos=1,
        creado_por=dueno,
        seguimiento="SEG-777",
        validacion=ValidacionDespacho.RECEPCION,
        clave_operacion=uuid4(),
    )
    LineaDespacho.objects.create(despacho=despacho, lote=lote, cantidad=10)
    return {"dueno": dueno, "orden": orden, "lote": lote, "material": material, "pedido": pedido}


def _url(escenario):
    return reverse(
        "produccion:historial_lote",
        args=[escenario["orden"].numero, escenario["lote"].posicion],
    )


def test_historial_muestra_pedido_materiales_estaciones_y_despacho(client, escenario):
    material = escenario["material"]
    material.refresh_from_db()
    # El término de corte consumió la hebilla de cada correa.
    assert material.stock_fisico == 40
    client.force_login(escenario["dueno"])
    respuesta = client.get(_url(escenario))
    assert respuesta.status_code == 200
    html = respuesta.content.decode()

    assert "Pedido N.º 777" in html
    assert "Agroferretería Chillán" in html
    assert "Hebilla historial" in html
    assert respuesta.context["consumos"] == [(material, Decimal("10.00"))]
    assert "Materiales consumidos en el corte" in html

    filas = {fila["estacion"].nombre: fila for fila in respuesta.context["estaciones"]}
    assert list(filas) == ["Corte", "Costura"]
    assert filas["Corte"]["duracion"] == "1 h 30 min"
    assert filas["Costura"]["duracion"] == "45 min"
    assert filas["Corte"]["terminadas"] == filas["Costura"]["terminadas"] == 10
    # Hora local de Chile (UTC-3 en noviembre).
    for texto in ("20-11-2026 09:00", "20-11-2026 10:30", "20-11-2026 11:00", "20-11-2026 11:45"):
        assert texto in html
    assert "1 h 30 min" in html and "45 min" in html

    assert "Costura torcida" in html
    assert "SEG-777" in html
    assert "10 correas" in html


@pytest.mark.parametrize("rol", [Rol.OPERARIO, Rol.CLIENTE_EMPRESA])
def test_historial_negado_sin_permiso(client, crear_usuario, escenario, rol):
    extra = {"cliente": escenario["pedido"].cliente} if rol == Rol.CLIENTE_EMPRESA else {}
    client.force_login(crear_usuario(rol=rol, **extra))
    respuesta = client.get(_url(escenario))
    assert respuesta.status_code == 403
    assert "SEG-777" not in respuesta.content.decode()
