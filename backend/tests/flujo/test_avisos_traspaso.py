"""Avisos de traspaso entre secciones y derivación al dueño (HU-108, T16.4)."""

from decimal import Decimal
from uuid import uuid4

import pytest
from django.test import Client
from django.utils import timezone

from apps.cuentas.models import Bitacora, Rol
from apps.cuentas.roles import asignar_rol, cambiar_rol_activo
from apps.cuentas.services import registrar
from apps.notificaciones.models import Aviso, Recepcion
from apps.notificaciones.services import procesar_pendientes
from apps.notificaciones.views import enlace as enlace_aviso
from apps.planificacion.models import Estacion
from apps.produccion.models import (
    EstadoProduccion,
    Lote,
    OrdenTrabajo,
    RegistroAvance,
    TipoAvance,
)
from apps.ventas.models import (
    Canal,
    Despacho,
    EstadoDespacho,
    EstadoPedido,
    LineaPedido,
    MedioDespacho,
    Pedido,
)

pytestmark = pytest.mark.django_db


def test_cada_traspaso_avisa_a_la_seccion_siguiente_con_enlace_valido(
    crear_usuario, con_totp, empresa, variante
):
    """CA-108.2 y CA-108.6: los 6 traspasos llegan a la sección receptora con enlaces 200."""
    dueno = con_totp(crear_usuario(rol=Rol.DUENO))
    comercial = crear_usuario(rol=Rol.JEFE_COMERCIAL)
    bodega = crear_usuario(rol=Rol.JEFE_BODEGA)
    produccion = crear_usuario(rol=Rol.JEFE_PRODUCCION)
    operario = crear_usuario(rol=Rol.OPERARIO)
    finanzas = con_totp(crear_usuario(rol=Rol.FINANZAS))
    estacion = Estacion.objects.create(nombre="Terminación", orden=1, responsable=operario)

    pedido = Pedido.objects.create(
        numero=901, cliente=empresa, canal=Canal.PORTAL, estado=EstadoPedido.EVALUADO
    )
    linea = LineaPedido.objects.create(
        pedido=pedido, variante=variante, cantidad=10, precio_neto=Decimal("10000")
    )
    orden = OrdenTrabajo.objects.create(
        numero=901,
        pedido=pedido,
        creada_por=dueno,
        estado=EstadoProduccion.TERMINADO,
        clave_operacion=uuid4(),
    )
    lote = Lote.objects.create(
        orden=orden,
        linea_pedido=linea,
        posicion=1,
        cantidad=10,
        estado=EstadoProduccion.TERMINADO,
    )
    avance = RegistroAvance.objects.create(
        lote=lote,
        estacion=estacion,
        usuario=operario,
        tipo=TipoAvance.TERMINO,
        cantidad=10,
        clave_cliente=uuid4(),
        ocurrido_en=timezone.now(),
    )
    despacho = Despacho.objects.create(
        pedido=pedido,
        creado_por=comercial,
        fecha=timezone.localdate(),
        medio=MedioDespacho.RETIRO,
        bultos=1,
        estado=EstadoDespacho.ENTREGADO,
        resuelto_en=timezone.now(),
        clave_operacion=uuid4(),
    )

    registrar(comercial, "evaluar_pedido", pedido)
    registrar(bodega, "informar_faltante_materiales", pedido)
    registrar(comercial, "confirmar_propuesta", pedido)
    registrar(operario, "registrar_avance", avance)
    registrar(bodega, "recibir_lote", lote)
    registrar(comercial, "resolver_despacho", despacho)
    procesar_pendientes(limite=100)

    esperados = (
        ("materiales_por_revisar", bodega),
        ("faltante_informado", comercial),
        ("faltante_informado", dueno),
        ("orden_por_generar", produccion),
        ("lote_por_recibir", bodega),
        ("lote_recibido", comercial),
        ("despacho_por_facturar", finanzas),
    )
    for tipo, receptor in esperados:
        aviso = Aviso.objects.get(tipo=tipo)
        assert Recepcion.objects.for_user(receptor).filter(aviso=aviso).exists(), (tipo, receptor)
        navegador = Client()
        navegador.force_login(receptor)
        url = enlace_aviso(aviso, receptor)
        assert url and navegador.get(url).status_code == 200, (tipo, receptor.rol, url)

    # Los encargos de tienda no piden visto bueno de bodega (CA-104.0).
    encargo = Pedido.objects.create(
        numero=902, cliente=empresa, canal=Canal.TIENDA, estado=EstadoPedido.EVALUADO
    )
    registrar(comercial, "evaluar_pedido", encargo)
    procesar_pendientes(limite=100)
    assert not Aviso.objects.filter(tipo="materiales_por_revisar", pedido=encargo).exists()


def test_traspaso_sin_responsable_en_seccion_avisa_al_dueno(crear_usuario, con_totp, empresa):
    """CA-108.5: sin Jefe de bodega ni Finanzas activos, los avisos de traspaso van al dueño."""
    dueno = con_totp(crear_usuario(rol=Rol.DUENO))
    comercial = crear_usuario(rol=Rol.JEFE_COMERCIAL)
    pedido = Pedido.objects.create(
        numero=903, cliente=empresa, canal=Canal.PORTAL, estado=EstadoPedido.EVALUADO
    )
    despacho = Despacho.objects.create(
        pedido=pedido,
        creado_por=comercial,
        fecha=timezone.localdate(),
        medio=MedioDespacho.RETIRO,
        bultos=1,
        estado=EstadoDespacho.ENTREGADO,
        resuelto_en=timezone.now(),
        clave_operacion=uuid4(),
    )

    registrar(comercial, "evaluar_pedido", pedido)
    registrar(comercial, "confirmar_propuesta", pedido)
    registrar(comercial, "resolver_despacho", despacho)
    procesar_pendientes(limite=100)

    recibidos = set(Recepcion.objects.for_user(dueno).values_list("aviso__tipo", flat=True))
    assert {"materiales_por_revisar", "orden_por_generar", "despacho_por_facturar"} <= recibidos


def test_cuenta_con_dos_roles_del_traspaso_recibe_aviso_y_registra_cada_rol(crear_usuario, empresa):
    """CA-108.4: una persona con ambos roles recibe el aviso al cambiar y audita cada rol."""
    dueno = crear_usuario(rol=Rol.DUENO)
    persona = crear_usuario(rol=Rol.JEFE_COMERCIAL)
    asignar_rol(dueno, persona, Rol.JEFE_BODEGA, "Cubre bodega")
    persona.refresh_from_db()

    pedido = Pedido.objects.create(
        numero=904, cliente=empresa, canal=Canal.PORTAL, estado=EstadoPedido.EVALUADO
    )
    # Paso 1 con rol activo Jefe comercial.
    registrar(persona, "evaluar_pedido", pedido)
    procesar_pendientes(limite=100)
    # Mientras sigue en Comercial no aparece el aviso de Bodega.
    assert (
        not Recepcion.objects.for_user(persona)
        .filter(aviso__tipo="materiales_por_revisar")
        .exists()
    )

    # Cambia su rol activo a Jefe de bodega: el aviso aparece de inmediato.
    persona = cambiar_rol_activo(persona, Rol.JEFE_BODEGA)
    assert (
        Recepcion.objects.for_user(persona)
        .filter(aviso__tipo="materiales_por_revisar", aviso__pedido=pedido)
        .exists()
    )

    # Paso 2 con rol activo Jefe de bodega.
    registrar(persona, "dar_visto_bueno_materiales", pedido)
    roles_registrados = list(
        Bitacora.objects.filter(
            entidad="ventas.pedido",
            entidad_id=pedido.pk,
            accion__in=("evaluar_pedido", "dar_visto_bueno_materiales"),
        )
        .order_by("pk")
        .values_list("accion", "rol")
    )
    assert roles_registrados == [
        ("evaluar_pedido", Rol.JEFE_COMERCIAL),
        ("dar_visto_bueno_materiales", Rol.JEFE_BODEGA),
    ]
