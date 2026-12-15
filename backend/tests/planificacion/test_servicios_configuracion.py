"""Servicios de configuración del taller: tiempos estándar y excepciones de calendario."""

from datetime import time, timedelta
from decimal import Decimal

import pytest
from django.core.exceptions import PermissionDenied, ValidationError
from django.urls import reverse
from django.utils import timezone

from apps.cuentas.models import Bitacora, Rol
from apps.planificacion.models import (
    Calendario,
    Estacion,
    ParametrosPlanificacion,
    TiempoEstandar,
)
from apps.planificacion.services import (
    _recurso,
    guardar_excepcion,
    guardar_tiempo,
    quitar_excepcion,
    recurso_de,
)

pytestmark = pytest.mark.django_db


@pytest.fixture
def jefe(crear_usuario, con_totp):
    return con_totp(crear_usuario(rol=Rol.JEFE_PRODUCCION))


@pytest.fixture
def estacion():
    return Estacion.objects.create(nombre="Corte", orden=1)


def _tiempo(estacion, producto, minutos="120", preparacion="15"):
    return {
        "estacion": estacion,
        "producto": producto,
        "vigente_desde": timezone.localdate(),
        "minutos_100u": Decimal(minutos),
        "preparacion_min": Decimal(preparacion),
        "motivo": "Medición",
    }


def _excepcion(estacion, minutos=0, motivo="Mantención"):
    return {
        "estacion": estacion,
        "fecha": timezone.localdate() + timedelta(days=3),
        "minutos_disponibles": minutos,
        "motivo": motivo,
    }


def test_recurso_de_conserva_el_alias_anterior(estacion):
    assert _recurso is recurso_de
    assert recurso_de(estacion) == f"e{estacion.pk}"


def test_guardar_tiempo_crea_actualiza_y_registra_solo_cambios(jefe, estacion, variante):
    producto = variante.producto
    tiempo = guardar_tiempo(jefe, _tiempo(estacion, producto))
    assert (tiempo.minutos_100u, tiempo.preparacion_min) == (Decimal(120), Decimal(15))
    guardar_tiempo(jefe, _tiempo(estacion, producto))
    assert Bitacora.objects.filter(accion="configurar_tiempo").count() == 1

    guardar_tiempo(jefe, _tiempo(estacion, producto, minutos="90"))
    assert TiempoEstandar.objects.get().minutos_100u == Decimal(90)
    ultima = Bitacora.objects.filter(accion="configurar_tiempo").latest("pk")
    assert "antes 120" in ultima.motivo
    assert Bitacora.objects.filter(accion="configurar_tiempo").count() == 2


def test_guardar_excepcion_y_quitarla(jefe, estacion):
    excepcion = guardar_excepcion(jefe, _excepcion(estacion))
    guardar_excepcion(jefe, _excepcion(estacion))
    assert Bitacora.objects.filter(accion="configurar_calendario").count() == 1
    guardar_excepcion(jefe, _excepcion(estacion, minutos=240, motivo="Media jornada"))
    excepcion.refresh_from_db()
    assert (excepcion.minutos_disponibles, excepcion.motivo) == (240, "Media jornada")

    assert quitar_excepcion(jefe, excepcion.pk) is True
    assert not Calendario.objects.exists()
    assert Bitacora.objects.filter(accion="quitar_excepcion").count() == 1
    assert quitar_excepcion(jefe, excepcion.pk) is False


def test_excepcion_que_pasa_de_medianoche_falla_en_el_campo(jefe, estacion):
    ParametrosPlanificacion.objects.update_or_create(pk=1, defaults={"inicio_jornada": time(20)})
    with pytest.raises(ValidationError) as error:
        guardar_excepcion(jefe, _excepcion(estacion, minutos=241))
    assert error.value.message_dict == {
        "minutos_disponibles": ["La jornada debe terminar ese mismo día."]
    }
    assert not Calendario.objects.exists()
    guardar_excepcion(jefe, _excepcion(estacion, minutos=240))
    assert Calendario.objects.count() == 1


def test_vista_muestra_el_error_de_medianoche_en_el_campo(client, jefe, estacion):
    ParametrosPlanificacion.objects.update_or_create(pk=1, defaults={"inicio_jornada": time(20)})
    client.force_login(jefe)
    respuesta = client.post(
        reverse("planificacion:configurar"),
        {
            "accion": "calendario",
            "calendario-estacion": estacion.pk,
            "calendario-fecha": (timezone.localdate() + timedelta(days=3)).isoformat(),
            "calendario-minutos_disponibles": "300",
            "calendario-motivo": "Turno",
        },
    )
    assert respuesta.status_code == 200
    errores = respuesta.context["calendario_form"].errors
    assert errores == {"minutos_disponibles": ["La jornada debe terminar ese mismo día."]}
    assert not Calendario.objects.exists()


def test_servicios_niegan_a_quien_no_configura_el_taller(crear_usuario, estacion, variante):
    operario = crear_usuario(rol=Rol.OPERARIO)
    excepcion = Calendario.objects.create(
        estacion=estacion,
        fecha=timezone.localdate() + timedelta(days=1),
        minutos_disponibles=0,
        motivo="Cierre",
    )
    with pytest.raises(PermissionDenied):
        guardar_tiempo(operario, _tiempo(estacion, variante.producto))
    with pytest.raises(PermissionDenied):
        guardar_excepcion(operario, _excepcion(estacion))
    with pytest.raises(PermissionDenied):
        quitar_excepcion(operario, excepcion.pk)
    assert not TiempoEstandar.objects.exists()
    assert Calendario.objects.filter(pk=excepcion.pk).exists()
    assert not Bitacora.objects.exists()
