"""HU-02, casos de la revisión: concurrencia, consultas, selector, mensajes y enlaces."""

import threading
import uuid
from datetime import timedelta

import pytest
from django.core.exceptions import ValidationError
from django.db import connection, connections
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from django.utils import timezone

from apps.catalogo.models import Producto, Variante
from apps.cuentas.models import Bitacora, Rol
from apps.ventas.models import Cliente, Pedido, TipoCliente
from apps.ventas.services import LineaSolicitada, solicitar_pedido_portal

pytestmark = pytest.mark.django_db


@pytest.fixture
def comprador(crear_usuario, empresa):
    """Usuario cliente empresa de CL-04."""
    return crear_usuario(rol=Rol.CLIENTE_EMPRESA, cliente=empresa, nombre="Pedro Soto")


@pytest.fixture
def navegador(client, comprador):
    """Cliente de pruebas con la sesión del comprador."""
    client.force_login(comprador)
    return client


def _solicitar(usuario, variante, cantidad=60, **extra):
    """Solicita una línea por el servicio del portal; sin clave, usa una nueva."""
    return solicitar_pedido_portal(
        usuario=usuario,
        lineas=[LineaSolicitada(variante, cantidad)],
        clave_operacion=extra.pop("clave", uuid.uuid4()),
        **extra,
    )


# --- Precios y selector


def test_selector_solo_ofrece_productos_con_precio_vigente(navegador, catalogo):
    sin_precio = Producto.objects.create(codigo="C5-X", nombre="Prototipo", ancho_cm=5)
    oculta = Variante.objects.create(producto=sin_precio, color="negro", largo_cm=100)
    inactiva = catalogo["C4-L"].variantes.first()
    inactiva.activa = False
    inactiva.save()
    contenido = navegador.get(reverse("portal:solicitar")).content.decode()
    assert "C4-L 4 cm lisa" in contenido
    assert "C5-X" not in contenido
    assert f'value="{oculta.pk}"' not in contenido
    assert f'value="{inactiva.pk}"' not in contenido


def test_producto_sin_precio_da_un_mensaje_para_el_cliente(comprador):
    sin_precio = Producto.objects.create(codigo="C5-X", nombre="Prototipo", ancho_cm=5)
    variante = Variante.objects.create(producto=sin_precio, color="negro", largo_cm=100)
    with pytest.raises(ValidationError) as error:
        _solicitar(comprador, variante)
    mensaje = " ".join(error.value.messages)
    assert "no está disponible en el portal" in mensaje
    assert "CL-04" not in mensaje and "C5-X" not in mensaje
    assert not Pedido.objects.exists()


# --- Fecha preferida


def test_fecha_preferida_tiene_tope_de_un_ano(comprador, variante):
    lejos = timezone.localdate() + timedelta(days=366)
    with pytest.raises(ValidationError, match="como máximo dentro de un año"):
        _solicitar(comprador, variante, fecha_solicitada=lejos)
    justo = timezone.localdate() + timedelta(days=365)
    assert _solicitar(comprador, variante, fecha_solicitada=justo).creado


def test_campo_fecha_lleva_minimo_y_maximo(navegador):
    contenido = navegador.get(reverse("portal:solicitar")).content.decode()
    hoy = timezone.localdate()
    assert f'min="{hoy.isoformat()}"' in contenido
    assert f'max="{(hoy + timedelta(days=365)).isoformat()}"' in contenido


# --- Enlaces según el permiso


def test_cliente_empresa_vinculado_a_consumidor_no_ve_el_portal(client, crear_usuario):
    persona = Cliente.objects.create(razon_social="Ana", tipo=TipoCliente.CONSUMIDOR)
    client.force_login(crear_usuario(rol=Rol.CLIENTE_EMPRESA, cliente=persona))
    contenido = client.get(reverse("inicio")).content.decode()
    assert reverse("portal:solicitar") not in contenido


def test_comprador_ve_el_enlace_al_portal(navegador):
    contenido = navegador.get(reverse("inicio"), follow=True).content.decode()
    assert f'href="{reverse("portal:solicitar")}"' in contenido
    assert f'href="{reverse("ventas:bandeja")}"' not in contenido  # la bandeja interna


# --- Rendimiento


def test_confirmacion_con_consultas_fijas(navegador, comprador, catalogo):
    variantes = list(Variante.objects.filter(producto=catalogo["C4-L"]))
    pedido = solicitar_pedido_portal(
        usuario=comprador,
        lineas=[LineaSolicitada(variante, 5) for variante in variantes[:12]],
        clave_operacion=uuid.uuid4(),
    ).pedido
    with CaptureQueriesContext(connection) as consultas:
        respuesta = navegador.get(reverse("portal:solicitud", args=[pedido.numero]))
    assert respuesta.status_code == 200
    # El panel público consulta una vez las preguntas frecuentes editables.
    assert len(consultas) <= 9


# --- Concurrencia


@pytest.mark.django_db(transaction=True)
@pytest.mark.skipif(connection.vendor != "postgresql", reason="Requiere bloqueo de filas real")
def test_envios_simultaneos_del_portal_crean_una_sola_solicitud(comprador, variante):
    """CA-07 y RN-06 en el portal: 6 envíos a la vez del mismo formulario."""
    clave = uuid.uuid4()
    resultados: list = []
    errores: list[BaseException] = []
    barrera = threading.Barrier(6)

    def enviar() -> None:
        try:
            barrera.wait()
            resultados.append(_solicitar(comprador, variante, clave=clave))
        except BaseException as error:  # noqa: BLE001
            errores.append(error)
        finally:
            connections.close_all()

    hilos = [threading.Thread(target=enviar) for _ in range(6)]
    for hilo in hilos:
        hilo.start()
    for hilo in hilos:
        hilo.join()
    assert errores == []
    assert Pedido.objects.count() == 1
    assert sum(resultado.creado for resultado in resultados) == 1
    assert Bitacora.objects.filter(accion="solicitar_pedido").count() == 1
