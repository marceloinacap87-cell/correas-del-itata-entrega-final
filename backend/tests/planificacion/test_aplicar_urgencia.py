"""Aplicar una urgencia simulada (CU-08, HU-26; pendiente de D-36) con los datos del caso.

Mismo punto de partida que `test_ca04_simulacion.py`: estado inicial de `05_DATOS_SEMILLA.md`
(2 de noviembre de 2026, 08:00 en Santiago) cargado con `cargar_caso`.
"""

import uuid
from datetime import date
from io import StringIO

import pytest
import time_machine
from django.core.exceptions import PermissionDenied, ValidationError
from django.core.management import call_command
from django.test import Client
from django.urls import reverse

from apps.catalogo.models import Variante
from apps.cuentas.management.commands.cargar_caso import LARGOS, repartir_por_largo
from apps.cuentas.models import Bitacora, Rol, Usuario
from apps.planificacion.evaluacion import simular_urgencia
from apps.planificacion.urgencias import aplicar_urgencia, huella
from apps.ventas.models import AvisoPedido, Canal, Cliente, Pedido
from apps.ventas.services import LineaSolicitada, registrar_pedido

pytestmark = pytest.mark.django_db

INICIO_DEL_CASO = "2026-11-02 11:00:00+00:00"  # 08:00 en America/Santiago (UTC−3)


def _cargar(monkeypatch):
    monkeypatch.delenv("CLAVE_DEMO", raising=False)
    call_command("cargar_caso", forzar=True, stdout=StringIO())
    return Usuario.objects.get(rol=Rol.DUENO)


def _de(codigo):
    return Pedido.objects.get(cliente__codigo=codigo, estado="confirmado")


def _urgente_nuevo(dueno):
    """CL-02 pide otras 110 C4-D café para el 24-nov (igual que en test_ca04_simulacion)."""
    lineas = [
        LineaSolicitada(
            Variante.objects.get(producto__codigo="C4-D", color="cafe", largo_cm=largo), parte
        )
        for largo, parte in zip(LARGOS, repartir_por_largo(110), strict=True)
        if parte
    ]
    return registrar_pedido(
        usuario=dueno,
        cliente=Cliente.objects.get(codigo="CL-02"),
        canal=Canal.TELEFONO,
        lineas=lineas,
        clave_operacion=uuid.uuid4(),
        fecha_solicitada=date(2026, 11, 24),
    ).pedido


def _aplicar(dueno, numero, **cambios):
    datos = {
        "usuario": dueno,
        "numero": numero,
        "huella_vista": huella(simular_urgencia(usuario=dueno, numero=numero)),
        "motivo": "Cliente estratégico pide adelantar",
        "clave": uuid.uuid4(),
    }
    datos.update(cambios)
    return aplicar_urgencia(**datos)


@time_machine.travel(INICIO_DEL_CASO, tick=False)
def test_aplicar_urgencia_nueva_reprograma_solo_los_fuera_de_fecha(monkeypatch):
    dueno = _cargar(monkeypatch)
    urgente = _urgente_nuevo(dueno)
    cl10, cl04 = _de("CL-10"), _de("CL-04")
    compromiso_cl04 = cl04.fecha_comprometida
    avisos = AvisoPedido.objects.count()

    resultado = _aplicar(dueno, urgente.numero)

    urgente.refresh_from_db()
    cl10.refresh_from_db()
    cl04.refresh_from_db()
    otros = Pedido.objects.exclude(pk=urgente.pk).values_list("prioridad", flat=True)
    assert urgente.prioridad == max(otros) + 1
    # Por evaluar: la fecha simulada queda como sugerida, sin comprometer nada con el cliente.
    assert (urgente.fecha_sugerida, urgente.fecha_comprometida) == (date(2026, 11, 5), None)
    # CL-10 quedaba fuera de su compromiso del 17-nov: pasa al 18-nov, la fecha simulada.
    assert cl10.fecha_comprometida == date(2026, 11, 18)
    # CL-04 se atrasa 2 días pero sigue dentro de su compromiso: lo conserva.
    assert cl04.fecha_comprometida == compromiso_cl04
    reprogramados = {c.numero for c in resultado.cambios if c.campo and c.numero != urgente.numero}
    assert reprogramados == {cl10.numero}
    acciones = set(Bitacora.objects.values_list("accion", flat=True))
    assert {"aplicar_urgencia", "fecha_por_urgencia", "reprogramar_por_urgencia"} <= acciones
    registro = Bitacora.objects.get(accion="reprogramar_por_urgencia")
    assert registro.entidad_id == cl10.pk and "Cliente estratégico" in registro.motivo
    # Solo se avisa a quien cambia su fecha comprometida (si tiene un correo de contacto).
    assert AvisoPedido.objects.count() - avisos <= 1
    assert not AvisoPedido.objects.filter(pedido=cl04).exists()


@time_machine.travel(INICIO_DEL_CASO, tick=False)
def test_aplicar_urgencia_de_un_pedido_programado_compromete_la_fecha_simulada(monkeypatch):
    dueno = _cargar(monkeypatch)
    cl02 = _de("CL-02")
    _aplicar(dueno, cl02.numero)
    cl02.refresh_from_db()
    assert cl02.fecha_comprometida == date(2026, 11, 5)
    # Nadie quedaba fuera de fecha en esta simulación (CA-04): nadie más cambia su compromiso.
    assert not Bitacora.objects.filter(accion="reprogramar_por_urgencia").exists()


@time_machine.travel(INICIO_DEL_CASO, tick=False)
def test_si_la_cola_cambio_no_aplica_nada(monkeypatch):
    dueno = _cargar(monkeypatch)
    urgente = _urgente_nuevo(dueno)
    antes = list(Pedido.objects.order_by("pk").values())
    with pytest.raises(ValidationError, match="Vuelve a simular"):
        _aplicar(dueno, urgente.numero, huella_vista="otra")
    assert list(Pedido.objects.order_by("pk").values()) == antes
    assert not Bitacora.objects.filter(accion="aplicar_urgencia").exists()


@time_machine.travel(INICIO_DEL_CASO, tick=False)
def test_la_misma_clave_no_aplica_dos_veces(monkeypatch):
    dueno = _cargar(monkeypatch)
    urgente = _urgente_nuevo(dueno)
    clave = uuid.uuid4()
    _aplicar(dueno, urgente.numero, clave=clave)
    registros = Bitacora.objects.count()
    repetida = _aplicar(dueno, urgente.numero, clave=clave, huella_vista="ya no importa")
    assert repetida.repetida
    assert Bitacora.objects.count() == registros


@time_machine.travel(INICIO_DEL_CASO, tick=False)
def test_motivo_obligatorio(monkeypatch):
    dueno = _cargar(monkeypatch)
    with pytest.raises(ValidationError, match="motivo"):
        _aplicar(dueno, _de("CL-02").numero, motivo="   ")


@time_machine.travel(INICIO_DEL_CASO, tick=False)
def test_jefe_de_produccion_simula_pero_no_aplica(monkeypatch, crear_usuario):
    dueno = _cargar(monkeypatch)
    jefe = crear_usuario(rol=Rol.JEFE_PRODUCCION)
    numero = _de("CL-02").numero
    vista = huella(simular_urgencia(usuario=jefe, numero=numero))
    with pytest.raises(PermissionDenied):
        aplicar_urgencia(
            usuario=jefe, numero=numero, huella_vista=vista, motivo="x", clave=uuid.uuid4()
        )
    cliente = Client()
    cliente.force_login(jefe)
    pagina = cliente.get(reverse("ventas:simular", args=[numero]))
    assert pagina.status_code == 200
    assert "Aplicar urgencia" not in pagina.content.decode()
    respuesta = cliente.post(
        reverse("ventas:aplicar_urgencia", args=[numero]),
        {"huella": vista, "clave": uuid.uuid4(), "motivo": "x"},
    )
    assert respuesta.status_code == 403
    assert dueno.has_perm("planificacion.aplicar_urgencias")


@time_machine.travel(INICIO_DEL_CASO, tick=False)
def test_el_dueno_aplica_desde_la_pagina_de_simulacion(monkeypatch, con_totp):
    dueno = con_totp(_cargar(monkeypatch))
    numero = _de("CL-02").numero
    cliente = Client()
    cliente.force_login(dueno)
    pagina = cliente.get(reverse("ventas:simular", args=[numero]))
    assert "Aplicar urgencia" in pagina.content.decode()
    contexto = pagina.context
    respuesta = cliente.post(
        reverse("ventas:aplicar_urgencia", args=[numero]),
        {"huella": contexto["huella"], "clave": contexto["clave"], "motivo": "Feria regional"},
    )
    assert respuesta.status_code == 302
    assert respuesta["Location"] == reverse("ventas:detalle", args=[numero])
    assert Pedido.objects.get(numero=numero).fecha_comprometida == date(2026, 11, 5)
    # Sin motivo vuelve a la simulación sin cambiar nada.
    otra = cliente.post(
        reverse("ventas:aplicar_urgencia", args=[numero]),
        {"huella": contexto["huella"], "clave": uuid.uuid4(), "motivo": ""},
    )
    assert otra["Location"] == reverse("ventas:simular", args=[numero])
