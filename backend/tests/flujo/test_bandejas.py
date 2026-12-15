"""Pruebas de la bandeja «Por atender» por sección (HU-108, T16.3)."""

from decimal import Decimal
from uuid import uuid4

import pytest
from django.db import connection
from django.test import Client
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from django.utils import timezone

from apps.catalogo.models import Material, TipoMaterial, Unidad
from apps.cuentas.models import ROLES_CON_SEGUNDO_FACTOR, Rol
from apps.flujo.bandejas import por_atender
from apps.flujo.etapas import Etapa
from apps.inventario.models import EstadoReserva, Reserva
from apps.planificacion.models import Estacion
from apps.produccion.models import EstadoProduccion, Lote, OrdenTrabajo
from apps.ventas.models import (
    Canal,
    Despacho,
    EstadoDespacho,
    EstadoPedido,
    LineaPedido,
    MedioDespacho,
    Pedido,
    ValidacionDespacho,
)

pytestmark = pytest.mark.django_db


def _escenario_completo(crear_usuario, con_totp, empresa, variante):
    dueno = con_totp(crear_usuario(rol=Rol.DUENO))
    operario = crear_usuario(rol=Rol.OPERARIO)
    estacion = Estacion.objects.create(nombre="Corte", orden=1, responsable=operario)
    material = Material.objects.create(
        codigo="CU-FLJ",
        nombre="Cuero flujo",
        tipo=TipoMaterial.CUERO,
        unidad=Unidad.PIEL,
        stock_fisico=Decimal("20"),
    )

    # 1. Pendiente de revisión -> Comercial (EVALUACION)
    p_pendiente = Pedido.objects.create(
        numero=801, cliente=empresa, canal=Canal.PORTAL, estado=EstadoPedido.PENDIENTE_REVISION
    )
    # 2. Evaluado -> Bodega (MATERIALES) y Dueño (APROBACION)
    p_evaluado = Pedido.objects.create(
        numero=802, cliente=empresa, canal=Canal.PORTAL, estado=EstadoPedido.EVALUADO
    )
    # 3. Confirmado con reserva completa sin orden -> Producción (ORDEN)
    p_confirmado = Pedido.objects.create(
        numero=803, cliente=empresa, canal=Canal.PORTAL, estado=EstadoPedido.CONFIRMADO
    )
    Reserva.objects.create(
        pedido=p_confirmado,
        material=material,
        cantidad=Decimal("2"),
        estado=EstadoReserva.VIGENTE,
    )
    # 4. En producción con orden en curso -> Operario (FABRICACION)
    p_fab = Pedido.objects.create(
        numero=804, cliente=empresa, canal=Canal.PORTAL, estado=EstadoPedido.EN_PRODUCCION
    )
    linea_fab = LineaPedido.objects.create(
        pedido=p_fab, variante=variante, cantidad=10, precio_neto=Decimal("10000")
    )
    orden_fab = OrdenTrabajo.objects.create(
        numero=804,
        pedido=p_fab,
        creada_por=dueno,
        estado=EstadoProduccion.EN_CURSO,
        clave_operacion=uuid4(),
    )
    Lote.objects.create(orden=orden_fab, linea_pedido=linea_fab, posicion=1, cantidad=10)
    # 5. En producción con orden terminada sin recepción -> Bodega (RECEPCION)
    p_term = Pedido.objects.create(
        numero=805, cliente=empresa, canal=Canal.PORTAL, estado=EstadoPedido.EN_PRODUCCION
    )
    OrdenTrabajo.objects.create(
        numero=805,
        pedido=p_term,
        creada_por=dueno,
        estado=EstadoProduccion.TERMINADO,
        clave_operacion=uuid4(),
    )
    # 5b. En producción con lote recibido conforme en bodega -> Comercial (ENTREGA)
    from apps.produccion.models import RecepcionLote

    p_recibido = Pedido.objects.create(
        numero=807, cliente=empresa, canal=Canal.PORTAL, estado=EstadoPedido.EN_PRODUCCION
    )
    linea_rec = LineaPedido.objects.create(
        pedido=p_recibido, variante=variante, cantidad=10, precio_neto=Decimal("10000")
    )
    orden_rec = OrdenTrabajo.objects.create(
        numero=807,
        pedido=p_recibido,
        creada_por=dueno,
        estado=EstadoProduccion.TERMINADO,
        clave_operacion=uuid4(),
    )
    lote_rec = Lote.objects.create(
        orden=orden_rec,
        linea_pedido=linea_rec,
        posicion=1,
        cantidad=10,
        estado=EstadoProduccion.TERMINADO,
    )
    RecepcionLote.objects.create(
        lote=lote_rec,
        usuario=dueno,
        rol=Rol.JEFE_BODEGA,
        conformes=10,
        diferencia=0,
        clave=uuid4(),
    )
    # 6. Entregado sin factura -> Finanzas (FACTURACION)
    p_ent = Pedido.objects.create(
        numero=806, cliente=empresa, canal=Canal.PORTAL, estado=EstadoPedido.ENTREGADO
    )
    Despacho.objects.create(
        pedido=p_ent,
        creado_por=dueno,
        fecha=timezone.localdate(),
        medio=MedioDespacho.RETIRO,
        bultos=1,
        estado=EstadoDespacho.ENTREGADO,
        validacion=ValidacionDespacho.RECEPCION,
        resuelto_en=timezone.now(),
        clave_operacion=uuid4(),
    )
    return {
        "dueno": dueno,
        "operario": operario,
        "estacion": estacion,
        "material": material,
        "p_pendiente": p_pendiente,
        "p_evaluado": p_evaluado,
        "p_confirmado": p_confirmado,
    }


def test_cada_seccion_ve_solo_lo_suyo_y_ningun_enlace_da_403(
    crear_usuario, con_totp, empresa, variante
):
    """CA-108.1 y CA-108.6: cada sección ve solo sus etapas y todos los enlaces responden 200."""
    datos = _escenario_completo(crear_usuario, con_totp, empresa, variante)
    cuentas = {
        Rol.JEFE_COMERCIAL: crear_usuario(rol=Rol.JEFE_COMERCIAL),
        Rol.JEFE_BODEGA: crear_usuario(rol=Rol.JEFE_BODEGA),
        Rol.JEFE_PRODUCCION: crear_usuario(rol=Rol.JEFE_PRODUCCION),
        Rol.FINANZAS: con_totp(crear_usuario(rol=Rol.FINANZAS)),
        Rol.OPERARIO: datos["operario"],
        Rol.ADMINISTRACION: con_totp(crear_usuario(rol=Rol.ADMINISTRACION)),
        Rol.DUENO: datos["dueno"],
    }
    etapas_esperadas = {
        Rol.JEFE_COMERCIAL: {Etapa.EVALUACION, Etapa.ENTREGA},
        Rol.JEFE_BODEGA: {Etapa.MATERIALES, Etapa.RECEPCION},
        Rol.JEFE_PRODUCCION: {Etapa.ORDEN},
        Rol.FINANZAS: {Etapa.FACTURACION},
        Rol.OPERARIO: {Etapa.FABRICACION},
        Rol.ADMINISTRACION: set(),
        Rol.DUENO: {Etapa.APROBACION},
    }

    for rol, usuario in cuentas.items():
        tareas = por_atender(usuario)
        assert {t.etapa for t in tareas} == etapas_esperadas[rol], rol
        navegador = Client()
        navegador.force_login(usuario)
        respuesta = navegador.get(reverse("flujo:por_atender"))
        assert respuesta.status_code == 200, rol
        for tarea in tareas:
            assert navegador.get(tarea.url).status_code == 200, (rol, tarea.url)

        if rol != Rol.ADMINISTRACION:
            inicio = reverse("inicio")
            panel = navegador.get(inicio, follow=True).content.decode()
            assert "flujo/traspasos.js" in panel
            destino = reverse("produccion:escanear") if rol == Rol.OPERARIO else inicio
            parcial = navegador.get(destino, {"traspasos": "1"})
            assert parcial.status_code == 200
            texto = parcial.content.decode()
            assert f'data-traspasos-rol="{rol}"' in texto
            assert "<!DOCTYPE html>" not in texto
            for tarea in tareas:
                if rol != Rol.OPERARIO:
                    assert f'data-traspaso="{tarea.etapa}"' in texto
                assert tarea.url in texto


def test_sin_persona_en_una_seccion_las_tareas_van_al_dueno(
    client, crear_usuario, con_totp, empresa, variante
):
    """CA-108.5: sin Jefe de bodega ni Finanzas, sus tareas derivan a la bandeja del dueño."""
    datos = _escenario_completo(crear_usuario, con_totp, empresa, variante)
    dueno = datos["dueno"]
    tareas_dueno = por_atender(dueno)
    etapas = {t.etapa for t in tareas_dueno}
    assert {Etapa.APROBACION, Etapa.MATERIALES, Etapa.ORDEN, Etapa.FACTURACION} <= etapas
    assert any(t.delegada_al_dueno and t.rol_seccion == Rol.JEFE_BODEGA for t in tareas_dueno)

    client.force_login(dueno)
    panel = client.get(reverse("inicio")).content.decode()
    assert "Secciones sin persona asignada" in panel
    assert "Jefe de bodega" in panel
    assert reverse("flujo:por_atender") in panel

    bandeja = client.get(reverse("flujo:por_atender")).content.decode()
    assert "Derivada de Jefe de bodega" in bandeja


def test_detalle_de_pedido_muestra_etapa_seccion_y_desde(client, crear_usuario, con_totp, empresa):
    """CA-108.3: el detalle muestra etapa actual, sección responsable y fecha desde cuándo."""
    dueno = con_totp(crear_usuario(rol=Rol.DUENO))
    pedido = Pedido.objects.create(
        numero=850, cliente=empresa, canal=Canal.PRESENCIAL, estado=EstadoPedido.EVALUADO
    )
    client.force_login(dueno)
    html = client.get(reverse("ventas:detalle", args=[pedido.numero])).content.decode()
    assert 'data-etapa-actual="materiales"' in html
    assert "Visto bueno de materiales" in html
    assert "Jefe de bodega" in html
    assert "Atiende Dueño" in html

    crear_usuario(rol=Rol.JEFE_BODEGA)
    html_con_jefe = client.get(reverse("ventas:detalle", args=[pedido.numero])).content.decode()
    assert "Atiende Dueño" not in html_con_jefe


@pytest.mark.parametrize("rol", [Rol.CONSUMIDOR, Rol.CLIENTE_EMPRESA])
def test_clientes_reciben_403_en_bandeja_por_atender(client, crear_usuario, empresa, rol):
    usuario = crear_usuario(rol=rol, cliente=empresa if rol == Rol.CLIENTE_EMPRESA else None)
    client.force_login(usuario)
    assert client.get(reverse("flujo:por_atender")).status_code == 403


@pytest.mark.parametrize(
    "rol",
    [Rol.JEFE_COMERCIAL, Rol.JEFE_BODEGA, Rol.JEFE_PRODUCCION, Rol.FINANZAS, Rol.DUENO],
)
def test_bandeja_por_atender_sin_n_mas_uno(crear_usuario, con_totp, empresa, rol):
    """El número de consultas no crece cuando aumenta la cantidad de pedidos y despachos."""
    usuario = crear_usuario(rol=rol)
    if rol in ROLES_CON_SEGUNDO_FACTOR:
        con_totp(usuario)
    dueno = con_totp(crear_usuario(rol=Rol.DUENO))
    material = Material.objects.create(
        codigo="CU-N1",
        nombre="Cuero N+1",
        tipo=TipoMaterial.CUERO,
        unidad=Unidad.PIEL,
        stock_fisico=Decimal("100"),
    )

    def _sembrar_lote(base: int) -> None:
        Pedido.objects.create(
            numero=base, cliente=empresa, canal=Canal.PORTAL, estado=EstadoPedido.PENDIENTE_REVISION
        )
        Pedido.objects.create(
            numero=base + 1, cliente=empresa, canal=Canal.PORTAL, estado=EstadoPedido.EVALUADO
        )
        confirmado = Pedido.objects.create(
            numero=base + 2, cliente=empresa, canal=Canal.PORTAL, estado=EstadoPedido.CONFIRMADO
        )
        Reserva.objects.create(
            pedido=confirmado,
            material=material,
            cantidad=Decimal("1"),
            estado=EstadoReserva.VIGENTE,
        )
        terminado = Pedido.objects.create(
            numero=base + 3,
            cliente=empresa,
            canal=Canal.PORTAL,
            estado=EstadoPedido.EN_PRODUCCION,
        )
        OrdenTrabajo.objects.create(
            numero=base + 3,
            pedido=terminado,
            creada_por=dueno,
            estado=EstadoProduccion.TERMINADO,
            clave_operacion=uuid4(),
        )
        entregado = Pedido.objects.create(
            numero=base + 4, cliente=empresa, canal=Canal.PORTAL, estado=EstadoPedido.ENTREGADO
        )
        Despacho.objects.create(
            pedido=entregado,
            creado_por=dueno,
            fecha=timezone.localdate(),
            medio=MedioDespacho.RETIRO,
            bultos=1,
            estado=EstadoDespacho.ENTREGADO,
            validacion=ValidacionDespacho.RECEPCION,
            resuelto_en=timezone.now(),
            clave_operacion=uuid4(),
        )

    _sembrar_lote(900)
    # Calienta la caché de permisos del usuario antes de comparar 1 frente a 5 pedidos.
    por_atender(usuario)
    with CaptureQueriesContext(connection) as con_uno:
        por_atender(usuario)
    for idx in range(1, 5):
        _sembrar_lote(900 + idx * 10)
    with CaptureQueriesContext(connection) as con_cinco:
        por_atender(usuario)
    assert len(con_cinco) == len(con_uno), (rol, len(con_uno), len(con_cinco))
