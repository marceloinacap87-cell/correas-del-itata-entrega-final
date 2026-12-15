"""Pruebas del tablero del flujo y pedidos detenidos (HU-110, T16.12)."""

from datetime import timedelta
from io import StringIO
from uuid import uuid4

import pytest
import time_machine
from django.core.exceptions import PermissionDenied, ValidationError
from django.core.management import call_command
from django.db import connection
from django.db.migrations.executor import MigrationExecutor
from django.urls import reverse
from django.utils import timezone

from apps.cuentas.models import Bitacora, Rol
from apps.cuentas.paneles import indicadores_del_mes, tarjetas_del_dia
from apps.cuentas.services import registrar
from apps.flujo.etapas import Etapa
from apps.flujo.models import TiempoReferencia
from apps.flujo.tablero import (
    actualizar_tiempo_referencia,
    detenidos,
    pedidos_por_etapa,
)
from apps.produccion.models import EstadoProduccion, OrdenTrabajo
from apps.ventas.models import (
    Canal,
    Despacho,
    EstadoDespacho,
    EstadoPedido,
    MedioDespacho,
    Pedido,
    ValidacionDespacho,
)

pytestmark = pytest.mark.django_db


def test_semilla_tiempos_referencia_coincide_con_datos_semilla(monkeypatch):
    """T16.12: la migración y cargar_caso cargan los 8 tiempos [S] de 05_DATOS_SEMILLA.md."""
    esperados = {
        Etapa.EVALUACION: 8,
        Etapa.MATERIALES: 8,
        Etapa.APROBACION: 24,
        Etapa.ORDEN: 8,
        Etapa.FABRICACION: 72,
        Etapa.RECEPCION: 8,
        Etapa.ENTREGA: 24,
        Etapa.FACTURACION: 24,
    }
    actuales = {Etapa(t.etapa): t.horas for t in TiempoReferencia.objects.all()}
    assert actuales == esperados

    # Si el dueño edita un valor, cargar_caso lo preserva (get_or_create).
    TiempoReferencia.objects.filter(etapa=Etapa.EVALUACION).update(horas=12)
    monkeypatch.delenv("CLAVE_DEMO", raising=False)
    call_command("cargar_caso", forzar=True, stdout=StringIO())
    assert TiempoReferencia.objects.get(etapa=Etapa.EVALUACION).horas == 12


def test_indicador_del_dueno_y_deteccion_de_pedidos_detenidos_configurable(
    client, crear_usuario, con_totp, empresa
):
    """CA-110.1, CA-110.2 y CA-110.3: conteo por etapa, umbral editable y lista de detenidos."""
    dueno = con_totp(crear_usuario(rol=Rol.DUENO, nombre="Daniel Dueño"))
    bodega = crear_usuario(rol=Rol.JEFE_BODEGA)
    ahora = timezone.now()

    # Pedido 1: pendiente de revisión hace 10 h (referencia de evaluacion = 8 h -> detenido).
    p_eval = Pedido.objects.create(
        numero=1101,
        cliente=empresa,
        canal=Canal.PORTAL,
        estado=EstadoPedido.PENDIENTE_REVISION,
    )
    Pedido.objects.filter(pk=p_eval.pk).update(creado_en=ahora - timedelta(hours=10))

    # Pedido 2: evaluado hace 3 h (referencia de materiales = 8 h -> en tiempo).
    p_mat = Pedido.objects.create(
        numero=1102,
        cliente=empresa,
        canal=Canal.PORTAL,
        estado=EstadoPedido.EVALUADO,
    )
    with time_machine.travel(ahora - timedelta(hours=3)):
        registrar(dueno, "evaluar_pedido", p_mat)

    # Pedido 3: en fabricación hace 80 h (referencia de fabricacion = 72 h -> detenido).
    p_fab = Pedido.objects.create(
        numero=1103,
        cliente=empresa,
        canal=Canal.PORTAL,
        estado=EstadoPedido.EN_PRODUCCION,
    )
    orden = OrdenTrabajo.objects.create(
        numero=1103,
        pedido=p_fab,
        creada_por=dueno,
        estado=EstadoProduccion.EN_CURSO,
        clave_operacion=uuid4(),
    )
    OrdenTrabajo.objects.filter(pk=orden.pk).update(creada_en=ahora - timedelta(hours=80))

    resumen = {item.etapa: item for item in pedidos_por_etapa(dueno, ahora=ahora)}
    assert len(resumen) == len(Etapa)
    assert resumen[Etapa.EVALUACION].cantidad == 1
    assert resumen[Etapa.EVALUACION].detenidos == 1
    assert resumen[Etapa.MATERIALES].cantidad == 1
    assert resumen[Etapa.MATERIALES].detenidos == 0
    assert resumen[Etapa.FABRICACION].cantidad == 1
    assert resumen[Etapa.FABRICACION].detenidos == 1

    lista = detenidos(dueno, ahora=ahora)
    assert [d.pedido.numero for d in lista] == [1103, 1101]
    assert lista[0].antiguedad_horas == 80
    assert lista[0].seccion == Rol.OPERARIO.label
    assert lista[1].antiguedad_horas == 10
    assert lista[1].seccion == Rol.JEFE_COMERCIAL.label

    # CA-110.1: el panel del dueño incluye el indicador «flujo» dentro de los 6 a 8 indicadores.
    indicadores = indicadores_del_mes(dueno)
    assert 6 <= len(indicadores) <= 8
    tarjeta_flujo = next(t for t in indicadores if t.clave == "flujo")
    assert tarjeta_flujo.numero == 3
    assert tarjeta_flujo.estado == "peligro"
    assert "2 detenidos" in tarjeta_flujo.texto_estado
    assert tarjeta_flujo.enlace == reverse("flujo:tablero")

    # CA-110.2: al subir la referencia de evaluación a 15 h, p_eval deja de estar detenido.
    with pytest.raises(PermissionDenied):
        actualizar_tiempo_referencia(usuario=bodega, etapa=Etapa.EVALUACION, horas=15)
    with pytest.raises(ValidationError):
        actualizar_tiempo_referencia(usuario=dueno, etapa=Etapa.EVALUACION, horas=0)

    client.force_login(dueno)
    resp = client.post(
        reverse("flujo:tablero"),
        {"etapa": Etapa.EVALUACION, "horas": 15},
        follow=True,
    )
    assert resp.status_code == 200
    assert Bitacora.objects.filter(accion="configurar_tiempo_referencia").exists()

    lista_actualizada = detenidos(dueno, ahora=ahora)
    assert [d.pedido.numero for d in lista_actualizada] == [1103]

    # CA-110.3: la pantalla muestra el pedido detenido con su sección y su antigüedad.
    html = resp.content.decode()
    assert 'data-pedido-detenido="1103"' in html
    assert "80 h" in html
    assert "Operario" in html


def test_cada_jefe_de_seccion_ve_solo_las_etapas_de_su_area(
    client, crear_usuario, con_totp, empresa
):
    """CA-110.4: cada jefe de sección ve únicamente las etapas de su área en su panel y tablero."""
    dueno = con_totp(crear_usuario(rol=Rol.DUENO))
    comercial = crear_usuario(rol=Rol.JEFE_COMERCIAL)
    bodega = crear_usuario(rol=Rol.JEFE_BODEGA)
    produccion = crear_usuario(rol=Rol.JEFE_PRODUCCION)
    finanzas = con_totp(crear_usuario(rol=Rol.FINANZAS))
    admin = con_totp(crear_usuario(rol=Rol.ADMINISTRACION))
    ahora = timezone.now() - timedelta(hours=30)

    # Creamos un pedido detenido en cada sección.
    p_com = Pedido.objects.create(
        numero=1111, cliente=empresa, canal=Canal.PORTAL, estado=EstadoPedido.PENDIENTE_REVISION
    )
    Pedido.objects.filter(pk=p_com.pk).update(creado_en=ahora)

    p_bod = Pedido.objects.create(
        numero=1112, cliente=empresa, canal=Canal.PORTAL, estado=EstadoPedido.EVALUADO
    )
    with time_machine.travel(ahora):
        registrar(comercial, "evaluar_pedido", p_bod)

    p_prod = Pedido.objects.create(
        numero=1113, cliente=empresa, canal=Canal.PORTAL, estado=EstadoPedido.CONFIRMADO
    )
    with time_machine.travel(ahora):
        registrar(comercial, "confirmar_propuesta", p_prod)

    p_fin = Pedido.objects.create(
        numero=1114, cliente=empresa, canal=Canal.PORTAL, estado=EstadoPedido.ENTREGADO
    )
    Despacho.objects.create(
        pedido=p_fin,
        creado_por=dueno,
        fecha=timezone.localdate(),
        medio=MedioDespacho.RETIRO,
        bultos=1,
        estado=EstadoDespacho.ENTREGADO,
        validacion=ValidacionDespacho.RECEPCION,
        resuelto_en=ahora,
        clave_operacion=uuid4(),
    )

    esperados = (
        (comercial, {Etapa.EVALUACION, Etapa.ENTREGA}, [1111]),
        (bodega, {Etapa.MATERIALES, Etapa.PREPARACION, Etapa.RECEPCION}, [1112]),
        (produccion, {Etapa.ORDEN, Etapa.FABRICACION}, [1113]),
        (finanzas, {Etapa.FACTURACION}, [1114]),
    )
    for usuario, etapas_area, pedidos_detenidos in esperados:
        resumen = pedidos_por_etapa(usuario)
        assert {e.etapa for e in resumen} == etapas_area
        assert [d.pedido.numero for d in detenidos(usuario)] == pedidos_detenidos

        tarjetas = {t.clave: t for t in tarjetas_del_dia(usuario)}
        assert "flujo" in tarjetas
        assert tarjetas["flujo"].numero == 1

        client.force_login(usuario)
        resp = client.get(reverse("flujo:tablero"))
        assert resp.status_code == 200
        html = resp.content.decode()
        assert f'data-pedido-detenido="{pedidos_detenidos[0]}"' in html
        # Los jefes de sección no ven el formulario de edición de tiempos ni pueden hacer POST.
        assert (
            client.post(
                reverse("flujo:tablero"), {"etapa": Etapa.EVALUACION, "horas": 10}
            ).status_code
            == 403
        )

    # Administración no tiene acceso al tablero del flujo.
    client.force_login(admin)
    assert client.get(reverse("flujo:tablero")).status_code == 403


@pytest.mark.django_db(transaction=True)
@pytest.mark.usefixtures("restaurar_migraciones")
def test_migracion_flujo_0001_initial_es_reversible():
    """Verifica que la migración flujo.0001_initial sea reversible."""
    executor = MigrationExecutor(connection)
    app = "flujo"

    executor.migrate([(app, None)])
    assert "flujo_tiemporeferencia" not in set(connection.introspection.table_names())

    executor = MigrationExecutor(connection)
    executor.migrate([(app, "0001_initial")])
    assert "flujo_tiemporeferencia" in set(connection.introspection.table_names())
    assert TiempoReferencia.objects.count() == 8
