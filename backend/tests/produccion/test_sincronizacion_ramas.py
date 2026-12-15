"""Ramas de validación de la API de Taller sin conexión (HU-41, HU-42, CA-06 y CA-07).

Completan las pruebas de `test_ordenes.py`: solicitudes mal formadas, eventos que el
servidor rechaza como conflicto, claves repetidas entre avances y defectos, el resumen
de saldos que se descarga a la tablet y la bandeja de conflictos del dueño.
"""

import json
from decimal import Decimal
from uuid import uuid4

import pytest
from django.db import transaction
from django.test import Client
from django.urls import reverse
from django.utils import timezone

from apps.catalogo.models import LineaLista, ListaMateriales, Material, TipoMaterial, Unidad
from apps.cuentas.models import Rol
from apps.inventario.reservas import reservar_materiales
from apps.planificacion.models import Estacion
from apps.produccion.avances import registrar_avance
from apps.produccion.defectos import registrar_defecto
from apps.produccion.models import Conflicto, EventoTaller, RegistroAvance, ResolucionDefecto
from apps.produccion.services import generar_orden
from apps.ventas.models import Canal, EstadoPedido, LineaPedido, Pedido

pytestmark = pytest.mark.django_db

API_LOTES = "taller_lotes_api"
API_SYNC = "taller_sincronizar_api"
HORA = "2026-11-10T13:00:00Z"


@pytest.fixture
def escenario(crear_usuario, con_totp, empresa, variante):
    """Pedido confirmado con reserva, una orden de un lote y un operario en Corte."""
    dueno = con_totp(crear_usuario(rol=Rol.DUENO))
    operario = crear_usuario(rol=Rol.OPERARIO)
    estacion = Estacion.objects.create(nombre="Corte", orden=1, responsable=operario)
    pedido = Pedido.objects.create(
        numero=321,
        cliente=empresa,
        canal=Canal.PRESENCIAL,
        creado_por=dueno,
        estado=EstadoPedido.CONFIRMADO,
    )
    LineaPedido.objects.create(pedido=pedido, variante=variante, cantidad=20, precio_neto=10000)
    material = Material.objects.create(
        codigo="CU-RAMAS",
        nombre="Cuero",
        tipo=TipoMaterial.CUERO,
        unidad=Unidad.PIEL,
        stock_fisico=10,
    )
    lista = ListaMateriales.objects.create(
        variante=variante, version=1, vigente_desde=timezone.localdate()
    )
    LineaLista.objects.create(lista=lista, material=material, cantidad=Decimal("0.03"))
    with transaction.atomic():
        reservar_materiales(Pedido.objects.select_for_update().get(pk=pedido.pk))
    orden = generar_orden(usuario=dueno, numero_pedido=pedido.numero, maximo=50, clave=uuid4())
    navegador = Client()
    navegador.force_login(operario)
    return {
        "dueno": dueno,
        "operario": operario,
        "estacion": estacion,
        "lote": orden.lotes.get(),
        "material": material,
        "navegador": navegador,
    }


def _evento(escenario, **campos):
    return {
        "codigo": str(escenario["lote"].codigo_qr),
        "estacion": escenario["estacion"].pk,
        "cantidad": 5,
        "tipo": "inicio",
        "clave": str(uuid4()),
        "ts_dispositivo": HORA,
        **campos,
    }


def _enviar(escenario, eventos, usuario=None):
    datos = {"usuario": usuario or escenario["operario"].pk, "eventos": eventos}
    return escenario["navegador"].post(
        reverse(API_SYNC), json.dumps(datos), content_type="application/json"
    )


def test_descarga_resume_avances_y_descartes_sin_datos_del_cliente(escenario):
    lote, estacion, operario = escenario["lote"], escenario["estacion"], escenario["operario"]
    registrar_avance(
        usuario=operario,
        codigo=lote.codigo_qr,
        estacion_id=estacion.pk,
        tipo="inicio",
        cantidad=8,
        clave=uuid4(),
    )
    registrar_defecto(
        usuario=operario,
        codigo=lote.codigo_qr,
        estacion_id=estacion.pk,
        causa="Corte desviado",
        cantidad=2,
        resolucion=ResolucionDefecto.DESCARTAR,
        clave=uuid4(),
        material_id=escenario["material"].pk,
        merma=Decimal("0.10"),
    )
    respuesta = escenario["navegador"].get(reverse(API_LOTES))
    assert respuesta.status_code == 200
    (fila,) = respuesta.json()["lotes"]
    (saldo,) = fila["estaciones"]
    # Las 2 descartadas se reponen: 20 + 2 por cortar, 8 ya iniciadas.
    assert saldo["en_curso"] == 6 and saldo["por_iniciar"] == 14 and saldo["terminadas"] == 0
    assert fila["materiales"][0]["nombre"] == str(escenario["material"])
    contenido = respuesta.content.decode()
    # La tablet no recibe precios, costos ni datos del cliente.
    assert "Agroferretería" not in contenido and "CL-04" not in contenido
    assert "precio" not in contenido and "costo" not in contenido


def test_operario_sin_estacion_asignada_descarga_lotes_del_taller(escenario, crear_usuario):
    otro = crear_usuario(rol=Rol.OPERARIO)
    navegador = Client()
    navegador.force_login(otro)
    respuesta = navegador.get(reverse(API_LOTES))
    assert respuesta.status_code == 200
    assert respuesta.json()["lotes"][0]["codigo"] == str(escenario["lote"].codigo_qr)


@pytest.mark.parametrize(
    "rol", [Rol.CLIENTE_EMPRESA, Rol.CONSUMIDOR], ids=["cliente_empresa", "consumidor"]
)
def test_roles_externos_no_usan_la_api_de_taller(escenario, crear_usuario, rol):
    navegador = Client()
    navegador.force_login(crear_usuario(rol=rol))
    assert navegador.get(reverse(API_LOTES)).status_code == 401
    datos = {"usuario": 1, "eventos": [_evento(escenario)]}
    respuesta = navegador.post(reverse(API_SYNC), datos, content_type="application/json")
    assert respuesta.status_code == 401
    assert not EventoTaller.objects.exists()


@pytest.mark.parametrize(
    "cuerpo",
    [
        "no es json",
        json.dumps([1, 2]),
        json.dumps({"usuario": "1", "eventos": []}),
    ],
    ids=["texto", "lista", "usuario_texto"],
)
def test_cuerpo_sin_usuario_valido_se_rechaza(escenario, cuerpo):
    respuesta = escenario["navegador"].post(
        reverse(API_SYNC), cuerpo, content_type="application/json"
    )
    assert respuesta.status_code in (400, 403)
    assert not EventoTaller.objects.exists()


@pytest.mark.parametrize(
    "eventos",
    [
        [],
        "inicio",
        [None],
        [{"clave": "no-es-uuid"}],
        [{"sin_clave": True}],
    ],
    ids=["vacia", "texto", "nulo", "clave_invalida", "sin_clave"],
)
def test_cola_mal_formada_responde_400(escenario, eventos):
    assert _enviar(escenario, eventos).status_code == 400
    assert not EventoTaller.objects.exists()


def test_cola_de_mas_de_50_eventos_o_muy_pesada_se_rechaza(escenario):
    eventos = [_evento(escenario, cantidad=1) for _ in range(51)]
    assert _enviar(escenario, eventos).status_code == 400
    pesado = [_evento(escenario, causa="x" * 130_000)]
    assert _enviar(escenario, pesado).status_code == 400
    assert not EventoTaller.objects.exists() and not RegistroAvance.objects.exists()


@pytest.mark.parametrize(
    ("campos", "detalle"),
    [
        ({"ts_dispositivo": "ayer"}, "hora del dispositivo"),
        ({"codigo": 123}, "no son válidos"),
        ({"cantidad": {"valor": 5}}, "no son válidos"),
        ({"codigo": str(uuid4())}, "ya no está disponible"),
        ({"cantidad": 0}, "no son válidos"),
        ({"estacion": 999_999}, "La estación no está activa"),
        ({"cantidad": 999}, "correas"),
    ],
    ids=[
        "hora",
        "codigo_numero",
        "valor_anidado",
        "lote_inexistente",
        "cantidad_cero",
        "estacion_ajena",
        "cantidad_excesiva",
    ],
)
def test_evento_invalido_queda_como_conflicto(escenario, campos, detalle):
    respuesta = _enviar(escenario, [_evento(escenario, **campos)])
    assert respuesta.status_code == 200
    (resultado,) = respuesta.json()["resultados"]
    assert resultado["estado"] == "conflicto" and detalle in resultado["detalle"]
    conflicto = Conflicto.objects.get()
    assert conflicto.detalle == resultado["detalle"]
    assert not RegistroAvance.objects.exists()
    # El reenvío del mismo evento devuelve el mismo conflicto sin registrar otro.
    segunda = _enviar(escenario, [_evento(escenario, **campos, clave=resultado["clave"])])
    assert segunda.json()["resultados"][0]["estado"] == "conflicto"
    assert Conflicto.objects.count() == 1


def test_clave_reutilizada_con_otros_datos_no_aplica_nada(escenario):
    evento = _evento(escenario)
    assert _enviar(escenario, [evento]).json()["resultados"][0]["estado"] == "aplicado"
    alterado = {**evento, "cantidad": 7}
    (resultado,) = _enviar(escenario, [alterado]).json()["resultados"]
    assert resultado["estado"] == "conflicto" and "otra operación" in resultado["detalle"]
    assert RegistroAvance.objects.get().cantidad == 5


def test_clave_de_avance_no_sirve_para_un_defecto_ni_al_reves(escenario):
    lote, estacion, operario = escenario["lote"], escenario["estacion"], escenario["operario"]
    clave_avance = uuid4()
    registrar_avance(
        usuario=operario,
        codigo=lote.codigo_qr,
        estacion_id=estacion.pk,
        tipo="inicio",
        cantidad=10,
        clave=clave_avance,
    )
    clave_defecto = uuid4()
    registrar_defecto(
        usuario=operario,
        codigo=lote.codigo_qr,
        estacion_id=estacion.pk,
        causa="Rayado",
        cantidad=1,
        resolucion=ResolucionDefecto.REPARAR,
        clave=clave_defecto,
    )
    defecto = _evento(
        escenario,
        tipo="defecto",
        causa="Rayado",
        cantidad=1,
        resolucion=ResolucionDefecto.REPARAR,
        clave=str(clave_avance),
    )
    avance = _evento(escenario, clave=str(clave_defecto))
    resultados = _enviar(escenario, [defecto, avance]).json()["resultados"]
    assert [r["estado"] for r in resultados] == ["conflicto", "conflicto"]
    assert "a un avance" in resultados[0]["detalle"]
    assert "a un defecto" in resultados[1]["detalle"]
    assert RegistroAvance.objects.count() == 1


def test_bandeja_de_conflictos_solo_para_el_dueno(escenario, administracion, con_totp):
    _enviar(escenario, [_evento(escenario, codigo=str(uuid4()))])
    url = reverse("produccion:conflictos")
    dueno = Client()
    dueno.force_login(escenario["dueno"])
    respuesta = dueno.get(url)
    assert respuesta.status_code == 200
    assert "ya no está disponible" in respuesta.content.decode()
    assert escenario["navegador"].get(url).status_code == 403
    interna = Client()
    interna.force_login(con_totp(administracion))
    assert interna.get(url).status_code == 403
    assert Client().get(url).status_code in (302, 403)


def test_descarte_sincronizado_descuenta_merma_una_sola_vez(escenario):
    material = escenario["material"]
    inicio = _evento(escenario, cantidad=10)
    descarte = _evento(
        escenario,
        tipo="defecto",
        causa="Corte desviado",
        cantidad=2,
        resolucion=ResolucionDefecto.DESCARTAR,
        material=material.pk,
        merma="0.20",
    )
    primera = _enviar(escenario, [inicio, descarte]).json()["resultados"]
    assert [r["estado"] for r in primera] == ["aplicado", "aplicado"]
    material.refresh_from_db()
    stock = material.stock_fisico
    segunda = _enviar(escenario, [inicio, descarte]).json()["resultados"]
    assert [r["estado"] for r in segunda] == ["duplicado", "duplicado"]
    alterado = {**descarte, "merma": "0.30"}
    assert _enviar(escenario, [alterado]).json()["resultados"][0]["estado"] == "conflicto"
    material.refresh_from_db()
    assert material.stock_fisico == stock
    saldo = escenario["navegador"].get(reverse(API_LOTES)).json()["lotes"][0]["estaciones"][0]
    assert saldo["en_curso"] == 8
