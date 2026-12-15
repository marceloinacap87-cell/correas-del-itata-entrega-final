"""Dashboard al inicio de «Gráficos» (D-74): cifras, fuentes por mes, motor y permisos."""

from datetime import date, datetime, time, timedelta
from decimal import Decimal
from uuid import uuid4

import pytest
import time_machine
from django.db import connection
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from django.utils import timezone

from apps.compras.models import DemandaHistorica
from apps.cuentas.models import Rol
from apps.indicadores.dashboard import FUENTE_CASO, FUENTE_REGISTRADA, nombre_mes, resumen
from apps.indicadores.models import EjecucionPredictiva
from apps.produccion.models import EstadoProduccion, Lote, OrdenTrabajo
from apps.ventas.models import (
    Canal,
    Despacho,
    EstadoDespacho,
    EstadoPedido,
    LineaDespacho,
    LineaPedido,
    MedioDespacho,
    Pedido,
)
from motores.proyeccion import desplazar_mes

pytestmark = pytest.mark.django_db

HOY = datetime(2026, 11, 20, 12, 0)


@pytest.fixture(autouse=True)
def _reloj():
    with time_machine.travel(timezone.make_aware(HOY), tick=False):
        yield


@pytest.fixture
def dueno(crear_usuario, con_totp):
    return con_totp(crear_usuario(rol=Rol.DUENO))


def _entrega(dueno, empresa, variante, numero: int, dia: date, cantidad: int) -> None:
    instante = timezone.make_aware(datetime.combine(dia, time(12, 0)))
    pedido = Pedido.objects.create(
        numero=numero,
        cliente=empresa,
        canal=Canal.PORTAL,
        estado=EstadoPedido.ENTREGADO,
        fecha_comprometida=dia + timedelta(days=1),
    )
    linea = LineaPedido.objects.create(
        pedido=pedido,
        variante=variante,
        cantidad=cantidad,
        precio_neto=Decimal("1000"),
        cantidad_entregada=cantidad,
    )
    orden = OrdenTrabajo.objects.create(
        numero=numero,
        pedido=pedido,
        creada_por=dueno,
        estado=EstadoProduccion.TERMINADO,
        clave_operacion=uuid4(),
    )
    lote = Lote.objects.create(
        orden=orden,
        linea_pedido=linea,
        posicion=1,
        cantidad=cantidad,
        estado=EstadoProduccion.TERMINADO,
    )
    despacho = Despacho.objects.create(
        pedido=pedido,
        fecha=dia,
        medio=MedioDespacho.RETIRO,
        bultos=1,
        estado=EstadoDespacho.ENTREGADO,
        resuelto_en=instante,
        clave_operacion=uuid4(),
        creado_por=dueno,
    )
    LineaDespacho.objects.create(despacho=despacho, lote=lote, cantidad=cantidad)


def _caso(dueno, meses: dict[date, int]) -> None:
    for periodo, correas in meses.items():
        DemandaHistorica.objects.create(periodo=periodo, correas=correas, cargado_por=dueno)


def _ejecucion(usuario, pronostico: list[tuple[str, str, str]]) -> EjecucionPredictiva:
    return EjecucionPredictiva.objects.create(
        clave=uuid4(),
        usuario=usuario,
        parametros={},
        entrada={},
        resultado={
            "pronostico": [{"periodo": p, "cantidad": c, "escenario": e} for p, c, e in pronostico]
        },
        huella="x" * 64,
        version="prueba",
    )


def test_nombre_mes():
    assert nombre_mes("2026-12") == "dic 2026"
    assert nombre_mes("2025-01") == "ene 2025"


def test_lo_registrado_reemplaza_al_caso_y_cada_mes_dice_su_fuente(dueno, empresa, variante):
    _caso(dueno, {date(2025, 3, 1): 800, date(2026, 10, 1): 950, date(2026, 11, 1): 999})
    _entrega(dueno, empresa, variante, 501, date(2026, 11, 5), 40)
    _entrega(dueno, empresa, variante, 502, date(2026, 11, 18), 25)
    datos = resumen(dueno)
    assert datos["mes"] == "2026-11"
    assert datos["correas_mes"] == 65
    anterior, actual = datos["anual"]
    assert anterior["ano"] == 2025 and actual["ano"] == 2026
    assert anterior["valores"][2] == 800 and anterior["fuentes"][2] == FUENTE_CASO
    assert actual["valores"][9] == 950 and actual["fuentes"][9] == FUENTE_CASO
    # Noviembre tiene entregas registradas: mandan sobre las 999 del caso.
    assert actual["valores"][10] == 65 and actual["fuentes"][10] == FUENTE_REGISTRADA
    # Diciembre aún no ocurre: sin valor, no se inventa un cero.
    assert actual["valores"][11] is None
    assert actual["valores"][0] is None and actual["fuentes"][0] is None
    assert datos["fuentes"] == sorted([FUENTE_CASO, FUENTE_REGISTRADA])


def test_otif_de_los_ultimos_tres_meses(dueno, empresa, variante):
    _entrega(dueno, empresa, variante, 601, date(2026, 9, 10), 10)
    _entrega(dueno, empresa, variante, 602, date(2026, 11, 2), 10)
    _entrega(dueno, empresa, variante, 603, date(2026, 7, 2), 10)  # fuera de la ventana
    otif = resumen(dueno)["otif"]
    assert otif["entregados"] == 2
    assert otif["a_tiempo"] == 2 and otif["fuera"] == 0
    assert otif["porcentaje"] == 100


def test_sin_entregas_ni_motor(dueno):
    datos = resumen(dueno)
    assert datos["otif"]["porcentaje"] is None
    assert datos["estimado_mes"] is None and datos["proximos"] == []
    assert datos["ventas_netas"] == 0
    assert all(p["estimado"] is None for p in datos["tendencia"])


def test_tendencia_une_real_y_estimado_del_motor(dueno):
    _caso(dueno, {desplazar_mes(date(2025, 11, 1), i): 900 + i for i in range(12)})
    ajena = _ejecucion(dueno, [("2026-11-01", "1", "1")])
    propia = _ejecucion(
        dueno,
        [
            ("2026-10-01", "5", "5"),
            ("2026-11-01", "1240", "1240"),
            ("2026-12-01", "1610", "1932.0"),
        ],
    )
    assert propia.pk > ajena.pk
    datos = resumen(dueno)
    tendencia = datos["tendencia"]
    reales = [p for p in tendencia if p["real"] is not None]
    assert len(tendencia) == 12 + 2  # 12 cerrados + nov y dic estimados (octubre ya pasó)
    assert tendencia[11]["periodo"] == "2026-10"
    assert tendencia[11]["estimado"] == tendencia[11]["real"]  # une las dos áreas
    assert [p["estimado"] for p in tendencia[12:]] == [1240, 1932]
    assert all(p["fuente"] == "Motor predictivo" for p in tendencia[12:])
    assert reales and all(p["fuente"] == FUENTE_CASO for p in reales)
    assert datos["estimado_mes"] == {"periodo": "2026-11", "nombre": "nov 2026", "correas": 1240}
    assert datos["ejecucion"]["numero"] == propia.pk
    assert [p["nombre"] for p in datos["proximos"]] == ["nov 2026", "dic 2026"]


def test_solo_usa_ejecuciones_del_propio_dueno(dueno, crear_usuario, con_totp):
    otro = con_totp(crear_usuario(rol=Rol.DUENO))
    _ejecucion(otro, [("2026-11-01", "7", "7")])
    assert resumen(dueno)["estimado_mes"] is None


def test_vista_muestra_el_dashboard_antes_de_los_filtros(client, dueno, empresa, variante):
    _entrega(dueno, empresa, variante, 701, date(2026, 11, 5), 40)
    _ejecucion(dueno, [("2026-11-01", "1240", "1240")])
    client.force_login(dueno)
    respuesta = client.get(reverse("analisis"))
    assert respuesta.status_code == 200
    html = respuesta.content.decode()
    assert html.index('aria-labelledby="tablero-titulo"') < html.index("Aplicar filtros")
    for texto in (
        "Ventas netas del mes",
        "Correas entregadas",
        "OTIF",
        "Estimado del mes",
        "Ventas reales y estimadas",
        "Próximos meses",
        'data-tablero="anual"',
        'data-tablero="otif"',
        'data-tablero="tendencia"',
        'id="datos-tablero"',
    ):
        assert texto in html, texto
    assert "1.240" in html
    assert respuesta.context["graficos_dashboard"]["otif"]["entregados"] == 1


@pytest.mark.parametrize("rol", [Rol.ADMINISTRACION, Rol.JEFE_COMERCIAL, Rol.FINANZAS])
def test_dashboard_solo_para_quien_ve_el_analisis(client, crear_usuario, con_totp, rol):
    client.force_login(con_totp(crear_usuario(rol=rol)))
    assert client.get(reverse("analisis")).status_code == 403


def test_consultas_fijas(dueno, empresa, variante):
    _entrega(dueno, empresa, variante, 801, date(2026, 11, 5), 10)
    with CaptureQueriesContext(connection) as una:
        resumen(dueno)
    for n in range(802, 808):
        _entrega(dueno, empresa, variante, n, date(2026, 10, 5), 10)
    _caso(dueno, {date(2025, m, 1): 100 for m in range(1, 13)})
    _ejecucion(dueno, [("2026-11-01", "1", "1")])
    with CaptureQueriesContext(connection) as varias:
        resumen(dueno)
    assert len(varias) == len(una)


def test_analisis_detallado_es_un_indice_desplegable(client, dueno):
    """D-75: cada sección parte cerrada; los filtros se abren solo si se aplicaron."""
    import re

    client.force_login(dueno)
    html = client.get(reverse("analisis")).content.decode()
    secciones = re.findall(r'<details class="analisis-seccion" id="seccion-([a-z]+)"[^>]*>', html)
    assert secciones == [
        "filtros",
        "resumen",
        "ventas",
        "anual",
        "materiales",
        "produccion",
        "consumos",
        "proveedores",
        "motor",
    ]
    assert not re.search(r'<details class="analisis-seccion"[^>]*\bopen\b', html)
    assert html.index('aria-labelledby="tablero-titulo"') < html.index('id="detalle"')
    for boton in ('data-secciones="abrir"', 'data-secciones="cerrar"'):
        assert boton in html
    filtrado = client.get(reverse("analisis"), {"desde": "2026-08", "hasta": "2026-10"})
    abiertas = re.findall(
        r'<details class="analisis-seccion" id="seccion-([a-z]+)"[^>]*\bopen\b',
        filtrado.content.decode(),
    )
    assert abiertas == ["filtros"]
