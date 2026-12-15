"""Chequeo de salud y comando cargar_caso (idempotente, solo con DEBUG o --forzar)."""

from datetime import timedelta
from io import StringIO
from unittest import mock

import pytest
import time_machine
from celery.schedules import crontab
from django.core.cache import cache
from django.core.management import CommandError, call_command
from django.urls import reverse

from apps.cuentas.models import Rol, Usuario
from apps.cuentas.tasks import CLAVE_LATIDO, LATIDO_MAXIMO_SEGUNDOS, latido, limpiar_sesiones
from apps.ventas.models import Cliente
from apps.ventas.rut import rut_es_valido
from config.celery import app as celery_app

pytestmark = pytest.mark.django_db


def test_salud_ok_sin_redis_configurado(client, settings):
    settings.REDIS_URL = ""
    respuesta = client.get(reverse("salud"))
    assert respuesta.status_code == 200
    assert respuesta.json() == {
        "estado": "ok",
        "base_datos": True,
        "redis": None,
        "celery": None,
    }


@pytest.fixture
def con_redis(settings):
    """Redis configurado y con ping correcto (mock); el caché de pruebas es memoria local."""
    settings.REDIS_URL = "redis://redis:6379/0"
    cache.delete(CLAVE_LATIDO)
    with mock.patch("redis.Redis.from_url") as desde_url:
        desde_url.return_value.ping.return_value = True
        yield
    cache.delete(CLAVE_LATIDO)


def test_salud_ok_con_latido_reciente_de_celery(client, con_redis):
    with time_machine.travel(1_800_000_000, tick=False):
        latido()
    with time_machine.travel(1_800_000_000 + LATIDO_MAXIMO_SEGUNDOS, tick=False):
        respuesta = client.get(reverse("salud"))
    assert respuesta.status_code == 200
    assert respuesta.json() == {"estado": "ok", "base_datos": True, "redis": True, "celery": True}


def test_salud_falla_si_celery_no_tiene_latido(client, con_redis):
    respuesta = client.get(reverse("salud"))
    assert respuesta.status_code == 503
    assert respuesta.json()["celery"] is False
    assert respuesta.json()["redis"] is True


def test_salud_falla_si_el_latido_de_celery_esta_atrasado(client, con_redis):
    with time_machine.travel(1_800_000_000, tick=False):
        latido()
    with time_machine.travel(1_800_000_000 + LATIDO_MAXIMO_SEGUNDOS + 1, tick=False):
        respuesta = client.get(reverse("salud"))
    assert respuesta.status_code == 503
    assert respuesta.json()["celery"] is False


def test_salud_falla_si_no_se_puede_leer_el_latido(client, con_redis):
    with mock.patch("apps.cuentas.views.cache.get", side_effect=ConnectionError):
        respuesta = client.get(reverse("salud"))
    assert respuesta.status_code == 503
    assert respuesta.json()["celery"] is False


def test_salud_alcance_proceso_solo_revisa_la_base(client, settings):
    """Chequeo del contenedor web: no depende de Redis ni del worker."""
    settings.REDIS_URL = "redis://127.0.0.1:1/0"
    respuesta = client.get(reverse("salud"), {"alcance": "proceso"})
    assert respuesta.status_code == 200
    assert respuesta.json() == {"estado": "ok", "base_datos": True}


def test_beat_programa_latido_y_limpieza_diaria_de_sesiones():
    programa = celery_app.conf.beat_schedule
    assert programa["latido-celery"]["task"] == "apps.cuentas.tasks.latido"
    assert programa["latido-celery"]["schedule"] == 60.0
    limpieza = programa["limpiar-sesiones-diaria"]
    assert limpieza["task"] == "apps.cuentas.tasks.limpiar_sesiones"
    assert limpieza["schedule"] == crontab(hour=3, minute=30)


def test_limpiar_sesiones_llama_a_clearsessions():
    with mock.patch("apps.cuentas.tasks.call_command") as llamar:
        limpiar_sesiones.delay()
    llamar.assert_called_once_with("clearsessions")


def test_limpiar_sesiones_borra_las_expiradas():
    from django.contrib.sessions.backends.db import SessionStore
    from django.contrib.sessions.models import Session

    vigente = SessionStore()
    vigente["x"] = 1
    vigente.create()
    vencida = SessionStore()
    vencida["x"] = 1
    vencida.set_expiry(-10)
    vencida.create()
    limpiar_sesiones()
    assert list(Session.objects.values_list("session_key", flat=True)) == [vigente.session_key]


def test_salud_beat_exige_un_envio_reciente_del_latido():
    from django.utils import timezone
    from django_celery_beat.models import IntervalSchedule, PeriodicTask

    with pytest.raises(CommandError):
        call_command("salud_beat", stdout=StringIO())
    intervalo = IntervalSchedule.objects.create(every=60, period=IntervalSchedule.SECONDS)
    tarea = PeriodicTask.objects.create(
        name="latido-celery",
        task="apps.cuentas.tasks.latido",
        interval=intervalo,
        last_run_at=timezone.now() - timedelta(minutes=11),
    )
    with pytest.raises(CommandError):
        call_command("salud_beat", stdout=StringIO())
    tarea.last_run_at = timezone.now() - timedelta(minutes=2)
    tarea.save()
    salida = StringIO()
    call_command("salud_beat", stdout=salida)
    assert "beat ok" in salida.getvalue()


def test_salud_falla_si_redis_no_responde(client, settings):
    settings.REDIS_URL = "redis://127.0.0.1:1/0"
    respuesta = client.get(reverse("salud"))
    assert respuesta.status_code == 503
    assert respuesta.json()["redis"] is False


def test_salud_falla_si_la_base_de_datos_no_responde(client, settings):
    settings.REDIS_URL = ""
    with mock.patch("apps.cuentas.views.connection.cursor", side_effect=RuntimeError):
        respuesta = client.get(reverse("salud"))
    assert respuesta.status_code == 503
    assert respuesta.json()["base_datos"] is False


def test_salud_solo_acepta_get(client):
    assert client.post(reverse("salud")).status_code == 405


def test_cargar_caso_es_idempotente_y_respeta_el_caso(monkeypatch):
    monkeypatch.delenv("CLAVE_DEMO", raising=False)
    salida = StringIO()
    call_command("cargar_caso", forzar=True, stdout=salida)
    call_command("cargar_caso", forzar=True, stdout=salida)
    assert Cliente.objects.count() == 10
    assert Usuario.objects.count() == 4
    assert set(Usuario.objects.values_list("rol", flat=True)) == {
        Rol.DUENO,
        Rol.ADMINISTRACION,
        Rol.OPERARIO,
    }
    assert all(rut_es_valido(rut) for rut in Cliente.objects.values_list("rut", flat=True))
    cl05 = Cliente.objects.get(codigo="CL-05")
    assert cl05.cupo_credito == 700_000
    assert cl05.ciudad == "Linares"
    assert not Usuario.objects.get(rol=Rol.DUENO).has_usable_password()
    assert "sin clave" in salida.getvalue() or "no tienen clave" in salida.getvalue()


def test_cargar_caso_con_clave_de_prueba(monkeypatch):
    monkeypatch.setenv("CLAVE_DEMO", "clave-demo-larga-1")
    call_command("cargar_caso", forzar=True, stdout=StringIO())
    monkeypatch.setenv("CLAVE_DEMO", "clave-demo-larga-2")
    call_command("cargar_caso", forzar=True, stdout=StringIO())
    dueno = Usuario.objects.get(rol=Rol.DUENO)
    assert dueno.check_password("clave-demo-larga-2")
    assert dueno.is_staff and dueno.is_superuser


def test_cargar_caso_no_corre_sin_debug_ni_forzar(settings):
    settings.DEBUG = False
    with pytest.raises(CommandError, match="--forzar"):
        call_command("cargar_caso", stdout=StringIO())
    assert Usuario.objects.count() == 0
