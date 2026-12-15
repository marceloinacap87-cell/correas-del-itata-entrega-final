"""HU87: comparación temporal reproducible y consumo del pronóstico. Sin Django."""

from collections.abc import Mapping
from datetime import date
from decimal import Decimal
from typing import Any

from .proyeccion import desplazar_mes, proyectar_demanda

VERSION = "hu87-1"
METODOS = ("estacional", "vigente", "suavizado")
NOMBRES = {
    "estacional": "Mismo mes del año anterior",
    "vigente": "Promedio ponderado vigente",
    "suavizado": "Nivel suavizado con ajuste estacional aditivo",
}
CERO = Decimal(0)


def validar(historial: Mapping[date, Decimal], horizonte: int, alfa: Decimal) -> list[date]:
    periodos = sorted(historial)
    if not 24 <= len(periodos) <= 120:
        raise ValueError("Se necesitan entre 24 y 120 meses de partida.")
    if not 1 <= horizonte <= 6 or not alfa.is_finite() or not 0 < alfa <= 1:
        raise ValueError("Horizonte de 1 a 6 y alfa mayor que cero y hasta uno.")
    if any(p.day != 1 for p in periodos) or any(
        desplazar_mes(a, 1) != b for a, b in zip(periodos, periodos[1:], strict=False)
    ):
        raise ValueError("Los períodos deben ser meses consecutivos, sin ausencias.")
    if any(not v.is_finite() or v < 0 for v in historial.values()):
        raise ValueError("Las cantidades deben ser finitas y no negativas.")
    return periodos


def pronosticar(
    historial: Mapping[date, Decimal], metodo: str, horizonte: int, alfa: Decimal
) -> list[Decimal]:
    periodos = validar(historial, horizonte, alfa)
    ultimo = periodos[-1]
    futuros = [desplazar_mes(ultimo, h) for h in range(1, horizonte + 1)]
    if metodo == "estacional":
        return [historial[desplazar_mes(p, -12)] for p in futuros]
    if metodo == "vigente":
        datos = {p: int(v) for p, v in historial.items()}
        return list(proyectar_demanda(datos, meses=horizonte).mensual.values())
    if metodo != "suavizado":
        raise ValueError("Método desconocido.")
    # Dos ciclos completos finales: igual número de observaciones por mes.
    ciclo = periodos[-24:]
    media = sum((historial[p] for p in ciclo), CERO) / 24
    estacional = {
        m: sum((historial[p] for p in ciclo if p.month == m), CERO) / 2 - media
        for m in range(1, 13)
    }
    nivel = historial[periodos[0]] - estacional[periodos[0].month]
    for p in periodos[1:]:
        nivel = alfa * (historial[p] - estacional[p.month]) + (1 - alfa) * nivel
    return [max(CERO, nivel + estacional[p.month]) for p in futuros]


def evaluar(
    historial: Mapping[date, Decimal], *, horizonte: int = 6, alfa: Decimal = Decimal("0.3")
) -> dict[str, Any]:
    periodos = validar(historial, horizonte, alfa)
    # Todos los candidatos comparten cortes completos para el horizonte solicitado.
    cortes = list(range(max(24, len(periodos) - horizonte - 11), len(periodos) - horizonte + 1))
    metricas: list[dict[str, Any]] = []
    pruebas: list[dict[str, Any]] = []
    predicciones: dict[str, list[Decimal]] = {}
    for metodo in METODOS:
        filas: list[dict[str, Any]] = []
        motivo = ""
        try:
            predicciones[metodo] = pronosticar(historial, metodo, horizonte, alfa)
            for corte in cortes:
                pasado = {p: historial[p] for p in periodos[:corte]}
                pred = pronosticar(pasado, metodo, horizonte, alfa)
                for h, estimado in enumerate(pred, 1):
                    p = periodos[corte + h - 1]
                    filas.append(
                        {
                            "metodo": metodo,
                            "origen": periodos[corte - 1],
                            "periodo": p,
                            "horizonte": h,
                            "real": historial[p],
                            "estimado": estimado,
                            "error": estimado - historial[p],
                        }
                    )
        except ValueError as error:
            motivo = str(error)
            filas = []  # Nunca competir usando solamente sus cortes favorables.
        n = len(filas)
        absoluto = sum((abs(f["error"]) for f in filas), CERO)
        total = sum((f["real"] for f in filas), CERO)
        metricas.append(
            {
                "metodo": metodo,
                "nombre": NOMBRES[metodo],
                "casos": n,
                "motivo": motivo,
                "mae": absoluto / n if n else None,
                "sesgo": sum((f["error"] for f in filas), CERO) / n if n else None,
                "rmse": (sum((f["error"] ** 2 for f in filas), CERO) / n).sqrt() if n else None,
                "wape": absoluto * 100 / total if total else None,
            }
        )
        pruebas.extend(filas)
    elegibles = [f for f in metricas if f["mae"] is not None and not f["motivo"]]
    elegido = (
        min(elegibles, key=lambda f: (f["mae"], METODOS.index(f["metodo"]))) if elegibles else None
    )
    metodo = elegido["metodo"] if elegido else "estacional"
    avisos = (
        [] if elegido else ["Sin cortes completos evaluables: se usa la referencia estacional."]
    )
    futuros = []
    for h, cantidad in enumerate(predicciones[metodo], 1):
        errores = [
            abs(f["error"]) for f in pruebas if f["metodo"] == metodo and f["horizonte"] == h
        ]
        amplitud = max(errores) if len(errores) >= 3 else None
        futuros.append(
            {
                "periodo": desplazar_mes(periodos[-1], h),
                "cantidad": cantidad,
                "inferior": max(CERO, cantidad - amplitud) if amplitud is not None else None,
                "superior": cantidad + amplitud if amplitud is not None else None,
                "ejemplos_rango": len(errores),
            }
        )
    return {
        "version": VERSION,
        "metodo": metodo,
        "nombre": NOMBRES[metodo],
        "criterio": "Menor MAE en los mismos cortes; empate por referencia más simple."
        if elegido
        else "Respaldo estacional sin comparación suficiente.",
        "cortes": [periodos[c - 1] for c in cortes],
        "metricas": metricas,
        "pruebas": pruebas,
        "pronostico": futuros,
        "advertencias": avisos,
    }


def conciliar(prevision: Decimal, entregado: int, firme: int) -> tuple[Decimal, Decimal]:
    if not prevision.is_finite() or prevision < 0 or entregado < 0 or firme < 0:
        raise ValueError("Cantidades inválidas para conciliar demanda.")
    adicional = max(CERO, prevision - entregado - firme)
    return adicional, Decimal(firme) + adicional
