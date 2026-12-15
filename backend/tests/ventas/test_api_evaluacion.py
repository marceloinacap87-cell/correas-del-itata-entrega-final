"""API del evaluador de pedidos: cálculo sin guardar, permisos, errores y montaje de la isla."""

import json
from datetime import timedelta
from io import StringIO
from uuid import uuid4

import pytest
from django.core.management import call_command
from django.test import Client
from django.urls import reverse
from django.utils import timezone

from apps.catalogo.models import Material, Variante
from apps.compras.models import EstadoCompra, LineaCompra, OrdenCompra, ProveedorMaterial
from apps.cuentas.models import Bitacora, Rol, Usuario
from apps.inventario.models import Reserva
from apps.planificacion.models import TiempoEstandar
from apps.ventas.models import Canal, Cliente, EstadoPedido, LineaPedido, Pedido, TipoCliente

pytestmark = pytest.mark.django_db


@pytest.fixture
def pedido(jefe_comercial, monkeypatch):
    monkeypatch.delenv("CLAVE_DEMO", raising=False)
    call_command("cargar_caso", forzar=True, stdout=StringIO())
    variante = Variante.objects.get(producto__codigo="C4-L", color="negro", largo_cm=100)
    pedido = Pedido.objects.create(
        numero=999,
        cliente=Cliente.objects.get(codigo="CL-04"),
        creado_por=jefe_comercial,
        canal=Canal.PRESENCIAL,
        fecha_solicitada=timezone.localdate() + timedelta(days=30),
        clave_operacion=uuid4(),
    )
    LineaPedido.objects.create(pedido=pedido, variante=variante, cantidad=50, precio_neto=10000)
    return pedido


@pytest.fixture
def dueno(crear_usuario, con_totp):
    return con_totp(crear_usuario(rol=Rol.DUENO))


def _url(numero: int) -> str:
    return reverse("api_evaluacion", args=[numero])


def test_calcula_sin_guardar_y_coincide_con_la_evaluacion_guardada(client, dueno, pedido):
    client.force_login(dueno)
    bitacora_antes = Bitacora.objects.count()
    respuesta = client.post(_url(pedido.numero))
    assert respuesta.status_code == 200
    assert respuesta["Cache-Control"].startswith("max-age=0")
    datos = respuesta.json()
    assert datos["numero"] == 999
    assert datos["fecha_solicitada"] == pedido.fecha_solicitada.isoformat()
    assert datos["limitante"]["explicacion"]
    assert datos["margen"]["ingreso_neto"] == 500_000
    # Nada cambia: ni el pedido, ni la bitácora, ni las reservas.
    pedido.refresh_from_db()
    assert pedido.estado == EstadoPedido.PENDIENTE_REVISION
    assert pedido.fecha_sugerida is None
    assert Bitacora.objects.count() == bitacora_antes
    assert not Reserva.objects.exists()
    # Guardar la evaluación con el formulario da la misma fecha y el mismo limitante.
    client.post(reverse("ventas:evaluar", args=[pedido.numero]))
    pedido.refresh_from_db()
    assert pedido.fecha_sugerida.isoformat() == datos["fecha_entrega"]
    assert pedido.limitante == datos["limitante"]["codigo"]
    holgura = (pedido.fecha_solicitada - pedido.fecha_sugerida).days
    assert datos["holgura_dias"] == holgura


def test_alternativas_faltantes_y_entrega_parcial(client, dueno, pedido):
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
        aprobado_por=dueno,
        estado=EstadoCompra.EMITIDA,
        fecha_estimada=hoy + timedelta(days=25),
        clave_operacion=uuid4(),
    )
    LineaCompra.objects.create(
        orden=orden, material=material, cantidad=10, precio_neto=oferta.precio_neto
    )
    client.force_login(dueno)
    datos = client.post(_url(pedido.numero)).json()
    assert datos["limitante"]["codigo"].startswith("material:")
    assert [f["codigo"] for f in datos["faltantes"]] == ["CUE-NEG"]
    assert datos["faltantes"][0]["a_comprar"] >= 1
    alternativa = datos["alternativas"][0]
    assert alternativa["proveedor"] == oferta.proveedor.nombre
    assert alternativa["fecha"] < datos["fecha_entrega"]
    assert alternativa["dias_antes"] > 0
    assert isinstance(alternativa["costo_neto"], int)
    assert 0 < datos["entrega_parcial"]["correas"] < datos["entrega_parcial"]["total"] == 50
    margen = datos["margen"]
    assert margen["margen"] == margen["ingreso_neto"] - margen["costo_material"]
    assert datos["holgura_dias"] < 0


def test_sin_permiso_de_costos_no_recibe_montos(client, dueno, pedido, monkeypatch):
    original = Usuario.has_perm

    def sin_costos(self, permiso, objeto=None):
        return False if permiso == "cuentas.ver_costos" else original(self, permiso, objeto)

    monkeypatch.setattr(Usuario, "has_perm", sin_costos)
    client.force_login(dueno)
    datos = client.post(_url(pedido.numero)).json()
    assert datos["margen"] is None
    assert datos["credito"] is None
    assert all("costo_neto" not in a for a in datos["alternativas"])


def test_cupo_excedido_se_informa(client, dueno, pedido):
    pedido.cliente.cupo_credito = 1
    pedido.cliente.save(update_fields=["cupo_credito"])
    client.force_login(dueno)
    credito = client.post(_url(pedido.numero)).json()["credito"]
    assert credito["excede"] is True
    assert credito["cupo"] == 1


def test_solo_post(client, dueno, pedido):
    client.force_login(dueno)
    assert client.get(_url(pedido.numero)).status_code == 405


def test_anonimo_recibe_401_en_json(client, pedido):
    respuesta = client.post(_url(pedido.numero))
    assert respuesta.status_code == 401
    assert "detalle" in respuesta.json()


@pytest.mark.parametrize("rol", [Rol.OPERARIO, Rol.CONSUMIDOR, Rol.CLIENTE_EMPRESA])
def test_roles_externos_y_operario_reciben_403(client, crear_usuario, pedido, rol):
    cliente = pedido.cliente if rol == Rol.CLIENTE_EMPRESA else None
    if rol == Rol.CONSUMIDOR:
        cliente = Cliente.objects.filter(tipo=TipoCliente.CONSUMIDOR).first()
    client.force_login(crear_usuario(rol=rol, cliente=cliente))
    respuesta = client.post(_url(pedido.numero))
    assert respuesta.status_code == 403
    assert "fecha_entrega" not in respuesta.json()


def test_pedido_inexistente_responde_404(client, dueno, pedido):
    client.force_login(dueno)
    respuesta = client.post(_url(123456))
    assert respuesta.status_code == 404
    assert respuesta.json() == {"detalle": "No encontramos ese pedido."}


def test_pedido_no_evaluable_responde_409(client, dueno, pedido):
    pedido.estado = EstadoPedido.APROBADO
    pedido.save(update_fields=["estado"])
    client.force_login(dueno)
    assert client.post(_url(pedido.numero)).status_code == 409


def test_sin_tiempos_vigentes_responde_422_con_el_motivo(client, dueno, pedido):
    TiempoEstandar.objects.update(vigente_desde=timezone.localdate() + timedelta(days=365))
    client.force_login(dueno)
    respuesta = client.post(_url(pedido.numero))
    assert respuesta.status_code == 422
    assert "tiempos estándar" in respuesta.json()["detalle"]


def test_exige_token_csrf(dueno, pedido):
    navegador = Client(enforce_csrf_checks=True)
    navegador.force_login(dueno)
    assert navegador.post(_url(pedido.numero)).status_code == 403
    detalle = navegador.get(reverse("ventas:detalle", args=[pedido.numero]))
    nodo = detalle.content.decode().split('id="datos-evaluador" type="application/json">')[1]
    datos = json.loads(nodo.split("</script>")[0])
    assert datos["url"] == _url(pedido.numero)
    respuesta = navegador.post(datos["url"], HTTP_X_CSRFTOKEN=datos["csrf"])
    assert respuesta.status_code == 200


def test_detalle_monta_la_isla_solo_si_se_puede_evaluar(client, dueno, pedido):
    client.force_login(dueno)
    detalle = reverse("ventas:detalle", args=[pedido.numero])
    html = client.get(detalle).content.decode()
    assert 'id="isla-evaluador"' in html
    assert 'id="datos-evaluador"' in html
    pedido.estado = EstadoPedido.APROBADO
    pedido.save(update_fields=["estado"])
    html = client.get(detalle).content.decode()
    assert 'id="isla-evaluador"' not in html
    assert 'id="datos-evaluador"' not in html
    # El inicio ya no muestra el recuadro vacío de la fase 0.
    assert 'id="isla-evaluador"' not in client.get(reverse("inicio")).content.decode()


def test_informa_la_propuesta_guardada(client, dueno, pedido):
    client.force_login(dueno)
    assert client.post(_url(pedido.numero)).json()["fecha_sugerida"] is None
    client.post(reverse("ventas:evaluar", args=[pedido.numero]))
    pedido.refresh_from_db()
    datos = client.post(_url(pedido.numero)).json()
    assert datos["fecha_sugerida"] == pedido.fecha_sugerida.isoformat() == datos["fecha_entrega"]


def test_tope_de_consultas(client, dueno, pedido, django_assert_max_num_queries):
    """RNF-03: los materiales se calculan una vez por evaluación, no una por oferta."""
    client.force_login(dueno)
    with django_assert_max_num_queries(25):
        assert client.post(_url(pedido.numero)).status_code == 200
