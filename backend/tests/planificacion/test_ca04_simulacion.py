"""CA-04 con los datos del caso: una urgencia de CL-02 desplaza a CL-04 sin persistir (HU-26).

Se parte del estado inicial de `05_DATOS_SEMILLA.md` (2 de noviembre de 2026, 08:00 en
Santiago) cargado con `cargar_caso`: los seis pedidos en curso de la Tabla B.11, confirmados.
"""

import uuid
from datetime import date
from io import StringIO

import pytest
import time_machine
from django.core.exceptions import ValidationError
from django.core.management import call_command

from apps.catalogo.models import Variante
from apps.cuentas.management.commands.cargar_caso import LARGOS, repartir_por_largo
from apps.cuentas.models import Bitacora, Rol, Usuario
from apps.inventario.models import MovimientoInventario, Reserva
from apps.planificacion.evaluacion import evaluar_pedido, simular_urgencia
from apps.ventas.models import Canal, Cliente, LineaPedido, Pedido
from apps.ventas.services import LineaSolicitada, registrar_pedido

pytestmark = pytest.mark.django_db

INICIO_DEL_CASO = "2026-11-02 11:00:00+00:00"  # 08:00 en America/Santiago (UTC−3)


def _fotografia():
    """Todo lo que una simulación no debe tocar."""
    return (
        list(Pedido.objects.order_by("pk").values()),
        list(LineaPedido.objects.order_by("pk").values()),
        Bitacora.objects.count(),
        Reserva.objects.count(),
        MovimientoInventario.objects.count(),
    )


def _cargar():
    call_command("cargar_caso", forzar=True, stdout=StringIO())
    return Usuario.objects.get(rol=Rol.DUENO)


def _numero(codigo_cliente):
    return Pedido.objects.get(cliente__codigo=codigo_cliente).numero


@time_machine.travel(INICIO_DEL_CASO, tick=False)
def test_ca04_adelantar_el_pedido_en_curso_de_cl02_desplaza_a_cl04():
    dueno = _cargar()
    antes = _fotografia()
    impactos = {
        fila.numero: fila for fila in simular_urgencia(usuario=dueno, numero=_numero("CL-02"))
    }
    assert impactos[_numero("CL-02")].cambio_dias < 0
    assert impactos[_numero("CL-04")].cambio_dias > 0
    assert _fotografia() == antes
    # Valores del motor con el caso (los documentos solo piden que CL-04 aparezca desplazado).
    # CL-02, ya programado, entra con su fecha comprometida del 17-nov y sin espera de material.
    resumen = {
        Pedido.objects.get(numero=numero).cliente.codigo: (
            fila.fecha_base,
            fila.fecha_urgente,
            fila.cambio_dias,
            fila.fuera_de_fecha,
        )
        for numero, fila in impactos.items()
    }
    assert resumen == {
        "CL-01": (date(2026, 11, 9), date(2026, 11, 11), 2, False),
        "CL-02": (date(2026, 11, 13), date(2026, 11, 5), -8, False),
        "CL-04": (date(2026, 11, 4), date(2026, 11, 6), 2, False),
        "CL-09": (date(2026, 11, 11), date(2026, 11, 13), 2, False),
    }


@time_machine.travel(INICIO_DEL_CASO, tick=False)
def test_evaluar_sigue_limitado_a_pedidos_por_evaluar():
    """Aceptar pedidos programados en la simulación no abre la evaluación guardada."""
    dueno = _cargar()
    antes = _fotografia()
    with pytest.raises(ValidationError, match="pendientes o ya evaluados"):
        evaluar_pedido(usuario=dueno, numero=_numero("CL-02"))
    assert _fotografia() == antes


@time_machine.travel(INICIO_DEL_CASO, tick=False)
def test_ca04_pedido_urgente_nuevo_de_cl02_desplaza_a_cl04_sin_guardar():
    """CL-02 pide otras 110 C4-D café (como su pedido de la Tabla B.11) para el 24-nov."""
    dueno = _cargar()
    lineas = [
        LineaSolicitada(
            Variante.objects.get(producto__codigo="C4-D", color="cafe", largo_cm=largo), parte
        )
        for largo, parte in zip(LARGOS, repartir_por_largo(110), strict=True)
        if parte
    ]
    urgente = registrar_pedido(
        usuario=dueno,
        cliente=Cliente.objects.get(codigo="CL-02"),
        canal=Canal.TELEFONO,
        lineas=lineas,
        clave_operacion=uuid.uuid4(),
        fecha_solicitada=date(2026, 11, 24),
    ).pedido
    antes = _fotografia()

    impactos = {f.numero: f for f in simular_urgencia(usuario=dueno, numero=urgente.numero)}

    assert _fotografia() == antes
    nuevo = impactos[urgente.numero]
    assert (nuevo.fecha_base, nuevo.fecha_urgente, nuevo.cambio_dias) == (
        date(2026, 11, 19),
        date(2026, 11, 5),
        -14,
    )
    cl04 = impactos[_numero("CL-04")]
    assert (cl04.fecha_base, cl04.fecha_urgente, cl04.cambio_dias) == (
        date(2026, 11, 4),
        date(2026, 11, 6),
        2,
    )
    # CL-04 se atrasa, pero sigue dentro de su fecha comprometida del 10-nov.
    assert not cl04.fuera_de_fecha
    desplazados = {
        Pedido.objects.get(numero=numero).cliente.codigo: fila.cambio_dias
        for numero, fila in impactos.items()
        if numero != urgente.numero
    }
    assert desplazados == {"CL-01": 2, "CL-02": 4, "CL-04": 2, "CL-07": 2, "CL-09": 2, "CL-10": 2}
    # Solo CL-10 (comprometido al 17-nov, nueva fecha 18-nov) queda fuera de su compromiso.
    fuera = {
        Pedido.objects.get(numero=numero).cliente.codigo
        for numero, fila in impactos.items()
        if fila.fuera_de_fecha
    }
    assert fuera == {"CL-10"}
