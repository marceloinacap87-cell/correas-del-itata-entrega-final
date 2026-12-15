"""API del simulador de urgencias (CU-08, HU-26): cálculo sin persistir, permisos y errores."""

from datetime import date, timedelta
from io import StringIO
from uuid import uuid4

import pytest
from django.core.management import call_command
from django.test import Client
from django.urls import reverse
from django.utils import timezone

from apps.catalogo.models import Variante
from apps.cuentas.models import Bitacora, Rol
from apps.inventario.models import Reserva
from apps.planificacion.models import TiempoEstandar
from apps.ventas.models import Canal, Cliente, EstadoPedido, LineaPedido, Pedido, TipoCliente

pytestmark = pytest.mark.django_db

URL = "/api/v1/simulaciones/"


@pytest.fixture
def pedido(administracion, monkeypatch):
    """Pedido 999 por evaluar, grande, con una cola de 30 pedidos confirmados (RNF-03)."""
    monkeypatch.delenv("CLAVE_DEMO", raising=False)
    call_command("cargar_caso", forzar=True, stdout=StringIO())
    variante = Variante.objects.get(producto__codigo="C4-L", color="negro", largo_cm=100)
    cliente = Cliente.objects.get(codigo="CL-04")
    pedido = Pedido.objects.create(
        numero=999,
        cliente=cliente,
        creado_por=administracion,
        canal=Canal.PRESENCIAL,
        fecha_solicitada=timezone.localdate() + timedelta(days=30),
        clave_operacion=uuid4(),
    )
    LineaPedido.objects.create(pedido=pedido, variante=variante, cantidad=150, precio_neto=10000)
    confirmados = Pedido.objects.filter(estado=EstadoPedido.CONFIRMADO).count()
    adicionales = Pedido.objects.bulk_create(
        Pedido(
            numero=1100 + indice,
            cliente=cliente,
            creado_por=administracion,
            canal=Canal.PRESENCIAL,
            estado=EstadoPedido.CONFIRMADO,
            fecha_comprometida=timezone.localdate() + timedelta(days=7 + indice),
        )
        for indice in range(30 - confirmados)
    )
    LineaPedido.objects.bulk_create(
        LineaPedido(pedido=adicional, variante=variante, cantidad=50, precio_neto=10000)
        for adicional in adicionales
    )
    return pedido


@pytest.fixture
def dueno(crear_usuario, con_totp):
    return con_totp(crear_usuario(rol=Rol.DUENO))


def _simular(cliente: Client, cuerpo: object, **extra: str):
    return cliente.post(URL, cuerpo, content_type="application/json", **extra)


def test_la_ruta_es_la_del_diseno():
    assert reverse("api_simulacion") == URL


def test_simula_sin_persistir_ni_escribir_bitacora(client, dueno, pedido):
    client.force_login(dueno)
    antes = list(Pedido.objects.order_by("pk").values())
    lineas = list(LineaPedido.objects.order_by("pk").values())
    eventos = Bitacora.objects.count()
    respuesta = _simular(client, {"numero": pedido.numero})
    assert respuesta.status_code == 200
    assert respuesta["Cache-Control"].startswith("max-age=0")
    datos = respuesta.json()
    assert datos["numero"] == 999
    propio = next(fila for fila in datos["afectados"] if fila["simulado"])
    assert propio["numero"] == 999
    assert propio["cambio_dias"] < 0
    assert datos["resumen"]["adelanto_dias"] == -propio["cambio_dias"]
    otros = [fila for fila in datos["afectados"] if not fila["simulado"]]
    assert any(fila["cambio_dias"] > 0 for fila in otros)
    assert datos["resumen"]["atrasados"] == sum(fila["cambio_dias"] > 0 for fila in otros)
    assert datos["resumen"]["fuera_de_fecha"] == sum(fila["fuera_de_fecha"] for fila in otros)
    for fila in datos["afectados"]:
        assert fila["url"] == reverse("ventas:detalle", args=[fila["numero"]])
        cambio = (
            date.fromisoformat(fila["fecha_urgente"]) - date.fromisoformat(fila["fecha_base"])
        ).days
        assert cambio == fila["cambio_dias"]
    # Nada cambia: pedidos, líneas, bitácora ni reservas.
    assert list(Pedido.objects.order_by("pk").values()) == antes
    assert list(LineaPedido.objects.order_by("pk").values()) == lineas
    assert Bitacora.objects.count() == eventos
    assert not Reserva.objects.exists()


def test_coincide_con_la_pagina_de_simulacion(client, dueno, pedido):
    client.force_login(dueno)
    datos = _simular(client, {"numero": pedido.numero}).json()
    impactos = client.get(reverse("ventas:simular", args=[pedido.numero])).context["impactos"]
    assert [(f["numero"], f["cambio_dias"], f["fuera_de_fecha"]) for f in datos["afectados"]] == [
        (f.numero, f.cambio_dias, f.fuera_de_fecha) for f in impactos
    ]


def test_solo_post(client, dueno, pedido):
    client.force_login(dueno)
    assert client.get(URL).status_code == 405


def test_anonimo_recibe_401_en_json(client, pedido):
    respuesta = _simular(client, {"numero": pedido.numero})
    assert respuesta.status_code == 401
    assert "detalle" in respuesta.json()


@pytest.mark.parametrize(
    "rol", [Rol.ADMINISTRACION, Rol.OPERARIO, Rol.CONSUMIDOR, Rol.CLIENTE_EMPRESA]
)
def test_solo_el_dueno_simula(client, crear_usuario, con_totp, pedido, rol):
    cliente = pedido.cliente if rol == Rol.CLIENTE_EMPRESA else None
    if rol == Rol.CONSUMIDOR:
        cliente = Cliente.objects.filter(tipo=TipoCliente.CONSUMIDOR).first()
    usuario = crear_usuario(rol=rol, cliente=cliente)
    if rol == Rol.ADMINISTRACION:
        con_totp(usuario)
    client.force_login(usuario)
    respuesta = _simular(client, {"numero": pedido.numero})
    assert respuesta.status_code == 403
    assert "afectados" not in respuesta.json()


@pytest.mark.parametrize(
    "cuerpo", [None, "no es json", [], {}, {"numero": "999"}, {"numero": True}, {"numero": 0}]
)
def test_cuerpo_invalido_responde_400(client, dueno, pedido, cuerpo):
    client.force_login(dueno)
    if cuerpo is None:
        respuesta = client.post(URL)
    elif isinstance(cuerpo, str):
        respuesta = client.post(URL, cuerpo, content_type="application/json")
    else:
        respuesta = _simular(client, cuerpo)
    assert respuesta.status_code == 400
    assert respuesta.json()["detalle"]


def test_pedido_inexistente_responde_404(client, dueno, pedido):
    client.force_login(dueno)
    respuesta = _simular(client, {"numero": 123456})
    assert respuesta.status_code == 404
    assert respuesta.json() == {"detalle": "No encontramos ese pedido."}


def test_simula_un_pedido_ya_programado_con_su_fecha_comprometida(client, dueno, pedido):
    """CA-04: se puede adelantar un pedido confirmado; no aparece dos veces en la cola."""
    confirmado = Pedido.objects.filter(estado=EstadoPedido.CONFIRMADO).order_by("numero").first()
    client.force_login(dueno)
    datos = _simular(client, {"numero": confirmado.numero}).json()
    numeros = [fila["numero"] for fila in datos["afectados"]]
    assert len(numeros) == len(set(numeros))
    assert [f["numero"] for f in datos["afectados"] if f["simulado"]] == [confirmado.numero]


@pytest.mark.parametrize(
    "estado", [EstadoPedido.ENTREGADO, EstadoPedido.CANCELADO, EstadoPedido.RECHAZADO]
)
def test_pedido_cerrado_responde_409(client, dueno, pedido, estado):
    pedido.estado = estado
    pedido.save(update_fields=["estado"])
    client.force_login(dueno)
    respuesta = _simular(client, {"numero": pedido.numero})
    assert respuesta.status_code == 409
    assert "ya programados" in respuesta.json()["detalle"]


def test_sin_tiempos_vigentes_responde_422_con_el_motivo(client, dueno, pedido):
    TiempoEstandar.objects.update(vigente_desde=timezone.localdate() + timedelta(days=365))
    client.force_login(dueno)
    respuesta = _simular(client, {"numero": pedido.numero})
    assert respuesta.status_code == 422
    assert "tiempos estándar" in respuesta.json()["detalle"]


def test_exige_token_csrf_y_el_detalle_lo_entrega(dueno, pedido):
    navegador = Client(enforce_csrf_checks=True)
    navegador.force_login(dueno)
    assert _simular(navegador, {"numero": pedido.numero}).status_code == 403
    html = navegador.get(reverse("ventas:detalle", args=[pedido.numero])).content.decode()
    nodo = html.split('id="isla-simulador"')[1].split(">")[0]
    csrf = nodo.split('data-csrf="')[1].split('"')[0]
    assert f'data-url="{URL}"' in nodo
    assert 'data-numero="999"' in nodo
    assert _simular(navegador, {"numero": 999}, HTTP_X_CSRFTOKEN=csrf).status_code == 200


def test_detalle_monta_la_isla_solo_para_el_dueno(client, dueno, administracion, con_totp, pedido):
    detalle = reverse("ventas:detalle", args=[pedido.numero])
    client.force_login(dueno)
    html = client.get(detalle).content.decode()
    assert 'id="isla-simulador"' in html
    # Sin JavaScript queda el enlace a la página de simulación, dentro del contenedor.
    assert reverse("ventas:simular", args=[pedido.numero]) in html
    client.force_login(con_totp(administracion))
    assert 'id="isla-simulador"' not in client.get(detalle).content.decode()
    client.force_login(dueno)
    pedido.estado = EstadoPedido.CONFIRMADO
    pedido.save(update_fields=["estado"])
    assert 'id="isla-simulador"' in client.get(detalle).content.decode()
    pedido.estado = EstadoPedido.CANCELADO
    pedido.save(update_fields=["estado"])
    assert 'id="isla-simulador"' not in client.get(detalle).content.decode()


def test_tope_de_consultas_con_30_pedidos(client, dueno, pedido, django_assert_max_num_queries):
    """RNF-03: simular con 30 órdenes activas no crece con el tamaño de la cola."""
    client.force_login(dueno)
    with django_assert_max_num_queries(30):
        assert _simular(client, {"numero": pedido.numero}).status_code == 200
