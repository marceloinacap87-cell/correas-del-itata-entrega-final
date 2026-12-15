"""API del Gantt del taller (HU-30): barras por lote, estación actual, permisos y consultas."""

from datetime import date, timedelta
from io import StringIO
from uuid import uuid4

import pytest
from django.core.management import call_command
from django.urls import reverse
from django.utils import timezone

from apps.catalogo.models import Variante
from apps.cuentas.models import Rol
from apps.planificacion.models import Estacion, TiempoEstandar
from apps.produccion.models import RegistroAvance
from apps.produccion.services import generar_orden
from apps.ventas.models import Canal, Cliente, EstadoPedido, LineaPedido, Pedido, TipoCliente

pytestmark = pytest.mark.django_db

URL = "/api/v1/programacion/"


@pytest.fixture
def caso(monkeypatch):
    """Los seis pedidos confirmados del caso, sin órdenes de trabajo."""
    monkeypatch.delenv("CLAVE_DEMO", raising=False)
    call_command("cargar_caso", forzar=True, stdout=StringIO())


@pytest.fixture
def dueno(crear_usuario, con_totp):
    return con_totp(crear_usuario(rol=Rol.DUENO))


def test_la_ruta_es_la_del_diseno():
    assert reverse("api_programacion") == URL


def test_barras_por_lote_iguales_a_la_plantilla(client, dueno, caso):
    client.force_login(dueno)
    respuesta = client.get(URL)
    assert respuesta.status_code == 200
    assert respuesta["Cache-Control"].startswith("max-age=0")
    datos = respuesta.json()
    hoy = timezone.localdate()
    assert datos["hoy"] == hoy.isoformat()
    assert datos["error"] == ""
    assert datos["limitado"] is False
    assert [e["nombre"] for e in datos["estaciones"]][0] == "Corte"
    assert len(datos["estaciones"]) == Estacion.objects.filter(activa=True).count()
    filas = client.get(reverse("planificacion:gantt")).context["filas"]
    assert [(p["numero"], p["entrega"]) for p in datos["pedidos"]] == [
        (pedido.numero, fin.isoformat()) for pedido, fin, _, _ in filas
    ]
    for pedido in datos["pedidos"]:
        barras = [b for b in datos["barras"] if b["pedido"] == pedido["numero"]]
        assert barras, pedido
        assert [b["lote"] for b in barras] == list(range(1, len(barras) + 1))
        assert all(b["lotes"] == len(barras) for b in barras)
        assert sum(b["cantidad"] for b in barras) == pedido["correas"]
        assert max(b["entrega"] for b in barras) == pedido["entrega"]
        assert min(b["inicio"][:10] for b in barras) == pedido["inicio"]
        assert all(b["estado"] == pedido["estado"] for b in barras)
        compromiso = date.fromisoformat(pedido["fecha_comprometida"])
        entrega = date.fromisoformat(pedido["entrega"])
        assert pedido["dias_atraso"] == max((entrega - compromiso).days, 0)
        esperado = (
            "atrasado" if compromiso < hoy else "en_riesgo" if entrega > compromiso else "en_plazo"
        )
        assert pedido["estado"] == esperado
        assert pedido["url"] == reverse("ventas:detalle", args=[pedido["numero"]])
        assert pedido["estacion"] is None  # sin órdenes de trabajo todavía
    resumen = datos["resumen"]
    assert resumen["pedidos"] == len(datos["pedidos"]) == 6
    assert resumen["en_riesgo"] == sum(p["estado"] == "en_riesgo" for p in datos["pedidos"])
    assert resumen["atrasados"] == sum(p["estado"] == "atrasado" for p in datos["pedidos"])
    # La respuesta no lleva precios, costos ni clientes.
    texto = respuesta.content.decode()
    assert "precio" not in texto and "cliente" not in texto


def test_informa_la_estacion_con_trabajo_en_curso(client, dueno, caso, crear_usuario):
    pedido = Pedido.objects.get(numero=4)
    orden = generar_orden(
        usuario=dueno,
        numero_pedido=4,
        maximo=50,
        clave=uuid4(),
        sin_reserva_completa=True,
        motivo="Pedido histórico del caso",
    )
    lote = orden.lotes.first()
    corte, virado = Estacion.objects.order_by("orden")[:2]
    operario = crear_usuario(rol=Rol.OPERARIO)
    ahora = timezone.now()
    for estacion, tipo, cantidad in (
        (corte, "inicio", lote.cantidad),
        (corte, "termino", lote.cantidad),
        (virado, "inicio", 2),
    ):
        RegistroAvance.objects.create(
            lote=lote,
            estacion=estacion,
            usuario=operario,
            tipo=tipo,
            cantidad=cantidad,
            clave_cliente=uuid4(),
            ocurrido_en=ahora,
        )
    client.force_login(dueno)
    datos = client.get(URL).json()
    fila = next(p for p in datos["pedidos"] if p["numero"] == pedido.numero)
    assert fila["estacion"] == {"nombre": virado.nombre, "en_curso": True}
    carga = next(e for e in datos["estaciones"] if e["nombre"] == virado.nombre)
    assert carga["en_curso"] == 2


def test_informa_el_error_de_programacion(client, dueno, caso):
    TiempoEstandar.objects.update(vigente_desde=timezone.localdate() + timedelta(days=365))
    client.force_login(dueno)
    datos = client.get(URL).json()
    assert "tiempos estándar" in datos["error"]
    assert datos["barras"] == [] and datos["pedidos"] == []


def test_lista_atrasados_y_limita_a_30_pedidos(client, dueno, caso, administracion):
    variante = Variante.objects.get(producto__codigo="C4-L", color="negro", largo_cm=100)
    cliente = Cliente.objects.get(codigo="CL-04")
    hoy = timezone.localdate()
    nuevos = Pedido.objects.bulk_create(
        Pedido(
            numero=2000 + indice,
            cliente=cliente,
            creado_por=administracion,
            canal=Canal.PRESENCIAL,
            estado=EstadoPedido.CONFIRMADO,
            fecha_comprometida=hoy - timedelta(days=3) if indice == 0 else hoy + timedelta(days=40),
        )
        for indice in range(30)
    )
    LineaPedido.objects.bulk_create(
        LineaPedido(pedido=nuevo, variante=variante, cantidad=5, precio_neto=10000)
        for nuevo in nuevos
    )
    client.force_login(dueno)
    datos = client.get(URL).json()
    assert datos["limitado"] is True
    assert len(datos["pedidos"]) <= 30
    atrasado = next(a for a in datos["atrasados"] if a["numero"] == 2000)
    assert atrasado["fecha_comprometida"] == (hoy - timedelta(days=3)).isoformat()
    fila = next(p for p in datos["pedidos"] if p["numero"] == 2000)
    assert fila["estado"] == "atrasado"
    assert datos["resumen"]["atrasados"] >= 1


def test_solo_get(client, dueno, caso):
    client.force_login(dueno)
    assert client.post(URL).status_code == 405


def test_anonimo_recibe_401_en_json(client, caso):
    respuesta = client.get(URL)
    assert respuesta.status_code == 401
    assert "detalle" in respuesta.json()


@pytest.mark.parametrize(
    "rol", [Rol.ADMINISTRACION, Rol.OPERARIO, Rol.CONSUMIDOR, Rol.CLIENTE_EMPRESA]
)
def test_solo_el_dueno_ve_la_programacion(client, crear_usuario, con_totp, caso, rol):
    cliente = None
    if rol == Rol.CONSUMIDOR:
        cliente = Cliente.objects.filter(tipo=TipoCliente.CONSUMIDOR).first()
    usuario = crear_usuario(rol=rol, **({"cliente": cliente} if cliente else {}))
    if rol == Rol.ADMINISTRACION:
        con_totp(usuario)
    client.force_login(usuario)
    respuesta = client.get(URL)
    assert respuesta.status_code == 403
    assert "barras" not in respuesta.json()


def test_la_plantilla_monta_la_isla_con_respaldo(client, dueno, caso):
    client.force_login(dueno)
    html = client.get(reverse("planificacion:gantt")).content.decode()
    contenedor = html.split('id="isla-gantt"')[1]
    assert f'data-url="{URL}"' in contenedor.split(">")[0]
    # Sin JavaScript, las tablas del servidor quedan dentro del contenedor.
    assert "Carga por estación" in contenedor and "Próximos 14 días" in contenedor


def test_tope_de_consultas_no_crece_con_la_cola(
    client, dueno, caso, administracion, django_assert_max_num_queries
):
    """RNF-02: las barras de 30 pedidos con órdenes y avances salen en un número fijo."""
    for numero in (1, 2, 3):
        generar_orden(
            usuario=dueno,
            numero_pedido=numero,
            maximo=10,
            clave=uuid4(),
            sin_reserva_completa=True,
            motivo="Pedido histórico del caso",
        )
    client.force_login(dueno)
    with django_assert_max_num_queries(20):
        assert client.get(URL).status_code == 200
