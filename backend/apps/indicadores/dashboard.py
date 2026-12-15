"""Resumen tipo dashboard al inicio de «Gráficos» (D-74).

Junta en una sola vista lo que el dueño mira primero: ventas netas y correas del mes, OTIF
reciente, la estimación vigente del motor, la comparación entre años y la tendencia de ventas
reales frente a las estimadas. No calcula reglas nuevas: usa las consultas del panel
(`ventas_netas`, `otif_del_mes`), las entregas registradas por despacho, la demanda histórica
del caso y la última ejecución guardada del motor predictivo. Cada mes indica su fuente.

Hace un número fijo de consultas, sin depender de cuántos meses o pedidos haya.
"""

from datetime import date
from decimal import Decimal
from typing import Any

from django.db.models import Sum
from django.db.models.functions import TruncMonth
from django.utils import timezone

from apps.compras.models import DemandaHistorica
from apps.cuentas.models import Rol, Usuario
from apps.cuentas.paneles.indicadores import otif_del_mes, ventas_netas
from apps.ventas.models import EstadoDespacho, LineaDespacho
from motores.proyeccion import desplazar_mes

from .historicos import exigir_dueno, instante, mes
from .models import EjecucionPredictiva

MESES_TENDENCIA = 12
MESES_OTIF = 3
FUENTE_REGISTRADA = "Entregas registradas"
FUENTE_CASO = "Demanda histórica del caso"
NOMBRES_MES = ("ene", "feb", "mar", "abr", "may", "jun", "jul", "ago", "sep", "oct", "nov", "dic")


def nombre_mes(periodo: str) -> str:
    """«2026-12» → «dic 2026»."""
    ano, numero = periodo.split("-")
    return f"{NOMBRES_MES[int(numero) - 1]} {ano}"


def _entregas_registradas(desde: date, hasta: date) -> dict[str, int]:
    """Correas de despachos entregados por mes local de resolución, en [desde, hasta)."""
    filas = (
        LineaDespacho.objects.filter(
            despacho__estado=EstadoDespacho.ENTREGADO,
            despacho__resuelto_en__gte=instante(desde),
            despacho__resuelto_en__lt=instante(hasta),
        )
        .annotate(periodo=TruncMonth("despacho__resuelto_en"))
        .values("periodo")
        .annotate(unidades=Sum("cantidad"))
        .order_by("periodo")
    )
    return {mes(f["periodo"]): int(f["unidades"] or 0) for f in filas}


def _demanda_caso(desde: date, hasta: date) -> dict[str, int]:
    filas = DemandaHistorica.objects.filter(periodo__gte=desde, periodo__lt=hasta).values_list(
        "periodo", "correas"
    )
    return {mes(periodo): int(correas) for periodo, correas in filas}


def _meses(desde: date, hasta: date) -> list[date]:
    """Primeros días de mes en [desde, hasta)."""
    lista, actual = [], desde
    while actual < hasta:
        lista.append(actual)
        actual = desplazar_mes(actual, 1)
    return lista


def _ultima_ejecucion(usuario: Usuario) -> EjecucionPredictiva | None:
    """La misma que abre por defecto «Pronóstico y planificación» para este dueño."""
    return (
        EjecucionPredictiva.objects.filter(usuario__rol=Rol.DUENO, usuario=usuario)
        .only("pk", "creada_en", "resultado")
        .first()
    )


def resumen(usuario: Usuario) -> dict[str, Any]:
    exigir_dueno(usuario)
    hoy = timezone.localdate()
    inicio_mes = hoy.replace(day=1)
    fin_mes = desplazar_mes(inicio_mes, 1)
    desde = date(hoy.year - 1, 1, 1)

    registradas = _entregas_registradas(desde, fin_mes)
    caso = _demanda_caso(desde, fin_mes)

    def valor(periodo: str) -> tuple[int | None, str | None]:
        # Lo registrado manda; sin registros del mes se usa la demanda del caso, si existe.
        if periodo in registradas:
            return registradas[periodo], FUENTE_REGISTRADA
        if periodo in caso:
            return caso[periodo], FUENTE_CASO
        return None, None

    anual: list[dict[str, Any]] = []
    for ano in (hoy.year - 1, hoy.year):
        valores: list[int | None] = []
        fuentes: list[str | None] = []
        for numero in range(1, 13):
            periodo = f"{ano}-{numero:02d}"
            cantidad, fuente = valor(periodo) if periodo <= mes(hoy) else (None, None)
            valores.append(cantidad)
            fuentes.append(fuente)
        anual.append({"ano": ano, "valores": valores, "fuentes": fuentes})

    ejecucion = _ultima_ejecucion(usuario)
    pronostico: list[dict[str, Any]] = [
        {
            "periodo": str(f["periodo"])[:7],
            "nombre": nombre_mes(str(f["periodo"])[:7]),
            "correas": int(Decimal(str(f.get("escenario", f["cantidad"])))),
        }
        for f in (ejecucion.resultado.get("pronostico", []) if ejecucion else [])
        if str(f["periodo"])[:7] >= mes(inicio_mes)
    ]
    estimado_mes = next((p for p in pronostico if p["periodo"] == mes(inicio_mes)), None)
    if estimado_mes is None and pronostico:
        estimado_mes = pronostico[0]

    cerrados = _meses(desplazar_mes(inicio_mes, -MESES_TENDENCIA), inicio_mes)
    tendencia: list[dict[str, Any]] = []
    for dia in cerrados:
        cantidad, fuente = valor(mes(dia))
        tendencia.append(
            {
                "periodo": mes(dia),
                "nombre": nombre_mes(mes(dia)),
                "real": cantidad,
                "estimado": None,
                "fuente": fuente,
            }
        )
    if tendencia and pronostico:
        # Une la línea estimada con el último mes real para que se lea como continuación.
        tendencia[-1]["estimado"] = tendencia[-1]["real"]
    tendencia += [
        {
            "periodo": p["periodo"],
            "nombre": p["nombre"],
            "real": None,
            "estimado": p["correas"],
            "fuente": "Motor predictivo",
        }
        for p in pronostico
    ]

    a_tiempo, entregados = otif_del_mes(desplazar_mes(inicio_mes, -(MESES_OTIF - 1)), fin_mes)
    return {
        "mes": mes(inicio_mes),
        "nombre_mes": nombre_mes(mes(inicio_mes)),
        "ventas_netas": ventas_netas(inicio_mes, fin_mes),
        "correas_mes": registradas.get(mes(inicio_mes), 0),
        "otif": {
            "a_tiempo": a_tiempo,
            "fuera": entregados - a_tiempo,
            "entregados": entregados,
            "porcentaje": round(a_tiempo * 100 / entregados) if entregados else None,
            "meses": MESES_OTIF,
        },
        "estimado_mes": estimado_mes,
        "ejecucion": {"numero": ejecucion.pk, "fecha": timezone.localdate(ejecucion.creada_en)}
        if ejecucion
        else None,
        "proximos": pronostico[:6],
        "anual": anual,
        "tendencia": tendencia,
        "fuentes": sorted({f for a in anual for f in a["fuentes"] if f}),
    }
