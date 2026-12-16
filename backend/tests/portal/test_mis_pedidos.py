"""HU-04: el cliente ve el estado de sus pedidos; nunca costos ni otros clientes (CU-02, CA-09)."""

import re
import uuid
from datetime import date, timedelta

import pytest
from django.db import connection
from django.test import Client
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from django.utils import timezone

from apps.catalogo.models import Material, TipoMaterial, Unidad
from apps.cuentas.models import Bitacora, Rol
from apps.facturacion.models import EstadoPago, MedioPago, Pago
from apps.inventario.models import EstadoReserva, Reserva
from apps.notificaciones.models import EventoNotificacion
from apps.portal.estados import ESTADOS, fecha_para_cliente
from apps.ventas.models import Canal, Cliente, EstadoPedido, Pedido, TipoCliente
from apps.ventas.services import LineaSolicitada, registrar_pedido

pytestmark = pytest.mark.django_db
COMPROMETIDA = date(2026, 11, 27)


@pytest.fixture
def comprador(crear_usuario, empresa):
    """Usuario cliente empresa de CL-04."""
    return crear_usuario(rol=Rol.CLIENTE_EMPRESA, cliente=empresa, nombre="Pedro Soto")


@pytest.fixture
def otra_empresa():
    """Cliente empresa CL-09, para probar que no se ven pedidos ajenos."""
    return Cliente.objects.create(
        codigo="CL-09", razon_social="Agroservicios", tipo=TipoCliente.EMPRESA
    )


@pytest.fixture
def navegador(client, comprador):
    """Cliente de pruebas con la sesión del comprador."""
    client.force_login(comprador)
    return client


def _pedido(usuario, cliente, variante, cantidad=50, canal=Canal.TELEFONO, **campos):
    """Registra un pedido y luego fija `campos` (estado, fechas) directamente en la base."""
    pedido = registrar_pedido(
        usuario=usuario,
        cliente=cliente,
        canal=canal,
        lineas=[LineaSolicitada(variante, cantidad)],
        clave_operacion=uuid.uuid4(),
    ).pedido
    if campos:
        Pedido.objects.filter(pk=pedido.pk).update(**campos)
        pedido.refresh_from_db()
    return pedido


def _contenido_principal(respuesta):
    """HTML dentro de <main>, sin la cabecera ni la navegación."""
    contenido = respuesta.content.decode()
    return contenido[contenido.index("<main") : contenido.index("</main>")]


# --- Lista


def test_ve_solo_sus_pedidos_de_todos_los_canales(
    navegador, jefe_comercial, empresa, otra_empresa, variante
):
    por_telefono = _pedido(jefe_comercial, empresa, variante, canal=Canal.TELEFONO)
    por_whatsapp = _pedido(jefe_comercial, empresa, variante, canal=Canal.WHATSAPP)
    _pedido(jefe_comercial, otra_empresa, variante)
    respuesta = navegador.get(reverse("portal:mis_pedidos"))
    assert respuesta.status_code == 200
    assert list(respuesta.context["pedidos"]) == [por_whatsapp, por_telefono]
    assert respuesta.context["pedidos"][0].total_correas == 50


def test_la_lista_no_muestra_datos_internos(navegador, jefe_comercial, empresa, variante):
    _pedido(
        jefe_comercial,
        empresa,
        variante,
        canal=Canal.WHATSAPP,
        estado=EstadoPedido.CONFIRMADO,
        fecha_comprometida=COMPROMETIDA,
        limitante="capacidad:luis",
        prioridad=7,
    )
    principal = _contenido_principal(navegador.get(reverse("portal:mis_pedidos")))
    assert not re.search(r"\$\s?\d", principal)
    for interno in ("precio", "capacidad:luis", "WhatsApp", "Prioridad", "Carolina"):
        assert interno.lower() not in principal.lower()


def test_lista_vacia(navegador):
    respuesta = navegador.get(reverse("portal:mis_pedidos"))
    assert not respuesta.context["pedidos"]
    assert "Aún no tienes pedidos" in respuesta.content.decode()


def test_lista_pagina_de_a_20(navegador, jefe_comercial, empresa, variante):
    for _ in range(21):
        _pedido(jefe_comercial, empresa, variante)
    primera = navegador.get(reverse("portal:mis_pedidos"))
    segunda = navegador.get(reverse("portal:mis_pedidos"), {"pagina": 2})
    assert len(primera.context["pedidos"]) == 20
    assert len(segunda.context["pedidos"]) == 1


def test_consultas_de_la_lista_no_crecen_con_los_pedidos(
    navegador, jefe_comercial, empresa, variante
):
    _pedido(jefe_comercial, empresa, variante)
    with CaptureQueriesContext(connection) as uno:
        navegador.get(reverse("portal:mis_pedidos"))
    for _ in range(9):
        _pedido(jefe_comercial, empresa, variante)
    with CaptureQueriesContext(connection) as diez:
        navegador.get(reverse("portal:mis_pedidos"))
    assert len(diez) == len(uno)


# --- Estados y fechas para el cliente


def test_cliente_acepta_solo_una_propuesta_propia_vigente(
    navegador, comprador, jefe_comercial, empresa, otra_empresa, variante, crear_usuario
):
    campos = {
        "canal": Canal.PORTAL,
        "estado": EstadoPedido.APROBADO,
        "fecha_comprometida": COMPROMETIDA,
        "vence_propuesta": timezone.now() + timedelta(days=1),
    }
    propio = _pedido(jefe_comercial, empresa, variante, **campos)
    ajeno = _pedido(jefe_comercial, otra_empresa, variante, **campos)
    vencido = _pedido(
        jefe_comercial,
        empresa,
        variante,
        **(campos | {"vence_propuesta": timezone.now() - timedelta(days=1)}),
    )
    portal = _contenido_principal(navegador.get(reverse("portal:solicitar")))
    assert f"Revisar pedido N° {propio.numero}" in portal
    assert f"Revisar pedido N° {ajeno.numero}" not in portal
    assert f"Revisar pedido N° {vencido.numero}" not in portal
    propuestas = navegador.get(reverse("portal:solicitar"), {"traspasos": "1"})
    assert propuestas.status_code == 200
    assert f"Revisar pedido N° {propio.numero}" in propuestas.content.decode()
    assert f"Revisar pedido N° {ajeno.numero}" not in propuestas.content.decode()
    url = reverse("portal:solicitud", args=[propio.numero])
    assert 'class="boton boton-exito">Aprobar propuesta de entrega' in _contenido_principal(
        navegador.get(url)
    )
    assert navegador.post(reverse("portal:solicitud", args=[ajeno.numero])).status_code == 404
    assert navegador.post(reverse("portal:solicitud", args=[vencido.numero])).status_code == 302
    produccion = Client()
    produccion.force_login(crear_usuario(rol=Rol.JEFE_PRODUCCION))
    panel = reverse("inicio")
    tarjeta = f"Pedido N° {propio.numero}"
    assert tarjeta not in _contenido_principal(produccion.get(panel))
    assert not propio.reservas.exists()

    for _ in range(2):
        assert navegador.post(url).status_code == 302

    respuesta = produccion.get(panel, {"traspasos": "1"})
    assert respuesta.status_code == 200
    assert tarjeta in respuesta.content.decode()
    assert reverse("produccion:preparar", args=[propio.numero]) in respuesta.content.decode()
    assert tarjeta in _contenido_principal(produccion.get(panel))
    propio.refresh_from_db()
    ajeno.refresh_from_db()
    vencido.refresh_from_db()
    assert propio.estado == EstadoPedido.CONFIRMADO
    assert ajeno.estado == vencido.estado == EstadoPedido.APROBADO
    assert Bitacora.objects.filter(usuario=comprador, accion="confirmar_propuesta").count() == 1


@pytest.mark.parametrize("con_abono", [False, True])
def test_rechazar_fecha_cierra_pedido_y_conserva_abono(
    navegador, comprador, jefe_comercial, empresa, otra_empresa, variante, con_abono
):
    campos = {
        "canal": Canal.PORTAL,
        "estado": EstadoPedido.APROBADO,
        "fecha_comprometida": COMPROMETIDA,
        "vence_propuesta": timezone.now() + timedelta(days=1),
    }
    pedido = _pedido(jefe_comercial, empresa, variante, **campos)
    ajeno = _pedido(jefe_comercial, otra_empresa, variante, **campos)
    vencido = _pedido(
        jefe_comercial,
        empresa,
        variante,
        **(campos | {"vence_propuesta": timezone.now() - timedelta(days=1)}),
    )
    material = Material.objects.create(
        codigo="CU-R",
        nombre="Cuero",
        tipo=TipoMaterial.CUERO,
        unidad=Unidad.PIEL,
        stock_fisico=7,
        stock_reservado=2,
    )
    reserva = Reserva.objects.create(pedido=pedido, material=material, cantidad=2)
    if con_abono:
        Pago.objects.create(
            pedido=pedido,
            monto=5000,
            medio=MedioPago.TRANSFERENCIA,
            estado=EstadoPago.AUTORIZADO,
        )

    url = reverse("portal:solicitud", args=[pedido.numero])
    principal = _contenido_principal(navegador.get(url))
    assert 'value="rechazar" class="boton boton-peligro"' in principal
    assert "Rechazar propuesta de entrega" in principal
    rechazo = {"accion": "rechazar"}
    url_ajeno = reverse("portal:solicitud", args=[ajeno.numero])
    assert navegador.post(url_ajeno, rechazo).status_code == 404
    navegador.post(reverse("portal:solicitud", args=[vencido.numero]), rechazo)
    navegador.post(url, rechazo)
    navegador.post(url, rechazo)
    navegador.post(url, {"accion": "aceptar"})

    for objeto in (pedido, ajeno, vencido, reserva, material):
        objeto.refresh_from_db()
    assert pedido.estado == EstadoPedido.RECHAZADO
    assert ajeno.estado == vencido.estado == EstadoPedido.APROBADO
    assert reserva.estado == EstadoReserva.LIBERADA and reserva.liberada == 2
    assert material.stock_fisico == 7 and material.stock_reservado == 0
    assert list(pedido.pagos.values_list("monto", "estado")) == (
        [(5000, EstadoPago.AUTORIZADO)] if con_abono else []
    )
    assert Bitacora.objects.filter(usuario=comprador, accion="rechazar_propuesta").count() == 1
    assert EventoNotificacion.objects.filter(
        datos__pedido_id=pedido.pk, datos__tipo="abono_propuesta_rechazada"
    ).count() == int(con_abono)
    principal = _contenido_principal(navegador.get(url))
    assert "Rechazar propuesta de entrega" not in principal
    assert ("Abono registrado" in principal) == con_abono


def test_todo_estado_interno_tiene_un_texto_para_el_cliente():
    assert set(ESTADOS) == set(EstadoPedido.values)


def test_evaluado_se_ve_como_en_revision(navegador, jefe_comercial, empresa, variante):
    fecha_sugerida = timezone.localdate() + timedelta(days=30)
    pedido = _pedido(
        jefe_comercial,
        empresa,
        variante,
        estado=EstadoPedido.EVALUADO,
        fecha_sugerida=fecha_sugerida,
    )
    respuesta = navegador.get(reverse("portal:solicitud", args=[pedido.numero]))
    assert respuesta.context["pedido"].estado_cliente.texto == "En revisión"
    assert fecha_sugerida.strftime("%d-%m-%Y") not in _contenido_principal(
        respuesta
    )  # la fecha sugerida interna no se muestra


@pytest.mark.parametrize(
    ("estado", "rotulo", "con_fecha"),
    [
        (EstadoPedido.PENDIENTE_REVISION, "Fecha de entrega por confirmar", False),
        (EstadoPedido.EVALUADO, "Fecha de entrega por confirmar", False),
        (EstadoPedido.APROBADO, "Fecha propuesta", True),
        (EstadoPedido.CONFIRMADO, "Fecha comprometida", True),
        (EstadoPedido.EN_PRODUCCION, "Fecha comprometida", True),
        (EstadoPedido.PARCIALMENTE_DESPACHADO, "Fecha comprometida", True),
        (EstadoPedido.DESPACHADO, "Fecha comprometida", True),
        (EstadoPedido.ENTREGADO, "Fecha comprometida", True),
        (EstadoPedido.CANCELADO, None, False),
        (EstadoPedido.RECHAZADO, None, False),
    ],
)
def test_fecha_y_rotulo_segun_el_estado(estado, rotulo, con_fecha):
    fecha, texto = fecha_para_cliente(estado, COMPROMETIDA)
    assert texto == rotulo
    assert fecha == (COMPROMETIDA if con_fecha else None)


def test_pedido_confirmado_muestra_la_fecha_comprometida(
    navegador, jefe_comercial, empresa, variante
):
    pedido = _pedido(
        jefe_comercial,
        empresa,
        variante,
        estado=EstadoPedido.CONFIRMADO,
        fecha_comprometida=COMPROMETIDA,
    )
    principal = _contenido_principal(
        navegador.get(reverse("portal:solicitud", args=[pedido.numero]))
    )
    assert "Confirmado" in principal
    assert "Fecha comprometida" in principal
    assert "27-11-2026" in principal


def test_detalle_muestra_lo_entregado_y_lo_pendiente(navegador, jefe_comercial, empresa, variante):
    pedido = _pedido(
        jefe_comercial,
        empresa,
        variante,
        cantidad=120,
        estado=EstadoPedido.PARCIALMENTE_DESPACHADO,
        fecha_comprometida=COMPROMETIDA,
    )
    pedido.lineas.update(cantidad_entregada=50)
    respuesta = navegador.get(reverse("portal:solicitud", args=[pedido.numero]))
    assert respuesta.context["total_entregado"] == 50
    assert respuesta.context["total_pendiente"] == 70
    assert respuesta.context["lineas"][0].pendiente == 70
    assert "Entregado en parte" in _contenido_principal(respuesta)


def test_detalle_no_muestra_datos_internos(navegador, jefe_comercial, empresa, variante):
    pedido = _pedido(
        jefe_comercial, empresa, variante, limitante="material:cuero-cafe", prioridad=3
    )
    principal = _contenido_principal(
        navegador.get(reverse("portal:solicitud", args=[pedido.numero]))
    )
    assert not re.search(r"\$\s?\d", principal)
    for interno in ("precio", "material:cuero-cafe", "Prioridad", "Teléfono", "Carolina"):
        assert interno.lower() not in principal.lower()


# --- CA-09 y acceso


def test_ca09_pedido_de_otro_cliente_se_rechaza_y_queda_registrado(
    navegador, comprador, jefe_comercial, otra_empresa, variante
):
    ajeno = _pedido(jefe_comercial, otra_empresa, variante)
    respuesta = navegador.get(reverse("portal:solicitud", args=[ajeno.numero]))
    assert respuesta.status_code == 404
    assert "Agroservicios" not in respuesta.content.decode()
    entrada = Bitacora.objects.get(accion="acceso_denegado")
    assert (entrada.usuario, entrada.entidad, entrada.entidad_id) == (
        comprador,
        "ventas.pedido",
        ajeno.pk,
    )


def test_numero_inexistente_responde_igual_sin_registrar(navegador):
    assert navegador.get(reverse("portal:solicitud", args=[999])).status_code == 404
    assert not Bitacora.objects.filter(accion="acceso_denegado").exists()


def test_anonimo_va_al_ingreso(client):
    for url in (reverse("portal:mis_pedidos"), reverse("portal:solicitud", args=[1])):
        respuesta = client.get(url)
        assert respuesta.status_code == 302
        assert reverse("account_login") in respuesta["Location"]


@pytest.mark.parametrize("rol", [Rol.DUENO, Rol.ADMINISTRACION, Rol.OPERARIO, Rol.CONSUMIDOR])
def test_otros_roles_no_entran_a_mis_pedidos(client, crear_usuario, con_totp, rol):
    usuario = crear_usuario(rol=rol)
    if usuario.exige_segundo_factor:
        con_totp(usuario)
    client.force_login(usuario)
    assert client.get(reverse("portal:mis_pedidos")).status_code == 403
    assert client.get(reverse("portal:solicitud", args=[1])).status_code == 403


def test_cliente_empresa_vinculado_a_consumidor_no_entra(client, crear_usuario):
    persona = Cliente.objects.create(razon_social="Ana", tipo=TipoCliente.CONSUMIDOR)
    client.force_login(crear_usuario(rol=Rol.CLIENTE_EMPRESA, cliente=persona))
    assert client.get(reverse("portal:mis_pedidos")).status_code == 403


def test_usuario_desactivado_pierde_el_acceso(navegador, comprador):
    comprador.is_active = False
    comprador.save()
    respuesta = navegador.get(reverse("portal:mis_pedidos"))
    assert respuesta.status_code == 302


def test_navegacion_del_cliente_enlaza_a_mis_pedidos(navegador):
    contenido = navegador.get(reverse("inicio"), follow=True).content.decode()
    assert f'href="{reverse("portal:mis_pedidos")}"' in contenido


def test_pagina_404_en_espanol_igual_para_ajeno_e_inexistente(
    navegador, jefe_comercial, otra_empresa, variante
):
    ajeno = _pedido(jefe_comercial, otra_empresa, variante)
    a = navegador.get(reverse("portal:solicitud", args=[ajeno.numero]))
    b = navegador.get(reverse("portal:solicitud", args=[999]))
    assert a.status_code == b.status_code == 404
    assert "No encontramos esta página" in a.content.decode()
    # Solo cambian el nonce de CSP y el token CSRF del botón Salir, distintos en cada respuesta.
    variables = r'(nonce|name="csrfmiddlewaretoken" value)="[^"]+"'
    sin_nonce = [re.sub(variables, "", respuesta.content.decode()) for respuesta in (a, b)]
    assert sin_nonce[0] == sin_nonce[1]


def test_pagina_403_en_espanol(client, crear_usuario):
    client.force_login(crear_usuario(rol=Rol.OPERARIO))
    respuesta = client.get(reverse("portal:mis_pedidos"))
    assert respuesta.status_code == 403
    assert "no tiene acceso" in respuesta.content.decode()


# --- Revisión: bitácora acotada y textos de la propuesta


def test_intentos_repetidos_al_mismo_pedido_se_registran_una_vez(
    navegador, jefe_comercial, otra_empresa, variante
):
    ajeno = _pedido(jefe_comercial, otra_empresa, variante)
    for _ in range(5):
        assert navegador.get(reverse("portal:solicitud", args=[ajeno.numero])).status_code == 404
    assert Bitacora.objects.filter(accion="acceso_denegado").count() == 1


def test_intentos_por_hora_tienen_tope(navegador, jefe_comercial, otra_empresa, variante):
    ajenos = [_pedido(jefe_comercial, otra_empresa, variante) for _ in range(25)]
    for ajeno in ajenos:
        assert navegador.get(reverse("portal:solicitud", args=[ajeno.numero])).status_code == 404
    assert Bitacora.objects.filter(accion="acceso_denegado").count() == 20


def test_propuesta_vigente_muestra_hasta_cuando_vale(navegador, jefe_comercial, empresa, variante):
    from datetime import timedelta

    from django.utils import timezone

    pedido = _pedido(
        jefe_comercial,
        empresa,
        variante,
        estado=EstadoPedido.APROBADO,
        fecha_comprometida=COMPROMETIDA,
        vence_propuesta=timezone.now() + timedelta(days=2),
    )
    principal = _contenido_principal(
        navegador.get(reverse("portal:solicitud", args=[pedido.numero]))
    )
    assert "Fecha propuesta" in principal
    assert "La propuesta vale hasta el" in principal
    assert "te contactará para confirmarla" in principal
    # Hoy el cliente no responde la propuesta desde el portal: la empresa lo contacta. Si una
    # historia posterior agrega esa respuesta (tras HU-25, aprobar la fecha, en I3), esta
    # aserción debe cambiar.
    assert "Responde" not in principal


def test_propuesta_vencida_no_muestra_un_plazo_pasado(navegador, jefe_comercial, empresa, variante):
    from datetime import timedelta

    from django.utils import timezone

    pedido = _pedido(
        jefe_comercial,
        empresa,
        variante,
        estado=EstadoPedido.APROBADO,
        fecha_comprometida=COMPROMETIDA,
        vence_propuesta=timezone.now() - timedelta(hours=1),
    )
    principal = _contenido_principal(
        navegador.get(reverse("portal:solicitud", args=[pedido.numero]))
    )
    assert "El plazo de esta propuesta venció" in principal
    assert "vale hasta" not in principal


def test_lista_usa_la_razon_social_y_la_fecha_del_pedido(
    navegador, jefe_comercial, empresa, variante
):
    _pedido(jefe_comercial, empresa, variante)
    principal = _contenido_principal(navegador.get(reverse("portal:mis_pedidos")))
    assert "Agroferretería Chillán" in principal
    assert "CL-04" not in principal
    assert "Fecha del pedido" in principal
    assert "Enviado" not in principal
