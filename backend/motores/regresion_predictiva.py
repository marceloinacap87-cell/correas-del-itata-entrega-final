"""Corrección Ridge de la primera mensualidad del pronóstico, en evaluación."""

from collections.abc import Mapping
from datetime import date
from decimal import Decimal
from math import cos, sin, tau
from typing import Any

from .predictivo import evaluar
from .proyeccion import desplazar_mes

VERSION_RIDGE = "ridge-residual-1"
MIN_EJEMPLOS = 8
PENALIZACION = Decimal(1)
CERO = Decimal(0)


def entradas(pasado: list[Decimal], base: Decimal, periodo: date) -> tuple[Decimal, ...]:
    angulo = tau * (periodo.month - 1) / 12
    return (
        base,
        pasado[-1],
        pasado[-2],
        pasado[-12],
        Decimal(str(sin(angulo))),
        Decimal(str(cos(angulo))),
    )


def corregir(
    muestras: list[tuple[tuple[Decimal, ...], Decimal]],
    base: Decimal,
    variables: tuple[Decimal, ...],
) -> Decimal:
    """Ajusta Ridge con intercepto libre y predictores estandarizados."""
    n = len(muestras)
    columnas = list(zip(*(x for x, _ in muestras), strict=True))
    medias = [sum(col) / n for col in columnas]
    escalas = [
        (sum((x - media) ** 2 for x in col) / n).sqrt() or Decimal(1)
        for col, media in zip(columnas, medias, strict=True)
    ]
    z = [
        [(x - media) / escala for x in col]
        for col, media, escala in zip(columnas, medias, escalas, strict=True)
    ]
    media_y = sum((y for _, y in muestras), CERO) / n
    errores = [y - media_y for _, y in muestras]
    pesos = [CERO] * len(z)
    # Descenso por coordenadas con actualizaciones exactas para la pérdida cuadrática.
    for _ in range(100):
        cambio = CERO
        for i, col in enumerate(z):
            delta = (
                sum(x * error for x, error in zip(col, errores, strict=True))
                - PENALIZACION * pesos[i]
            ) / (sum(x**2 for x in col) + PENALIZACION)
            pesos[i] += delta
            errores = [error - delta * x for error, x in zip(errores, col, strict=True)]
            cambio = max(cambio, abs(delta))
        if cambio < Decimal("0.000001"):
            break
    ajuste = media_y + sum(
        peso * (x - media) / escala
        for peso, x, media, escala in zip(pesos, variables, medias, escalas, strict=True)
    )
    return max(CERO, base + ajuste).quantize(Decimal("0.01"))


def evaluar_correccion(
    historial: Mapping[date, Decimal], horizonte: int, alfa: Decimal, base: Decimal
) -> dict[str, Any]:
    periodos = sorted(historial)
    valores = [historial[mes] for mes in periodos]
    muestras: list[tuple[tuple[Decimal, ...], Decimal]] = []
    directas: list[tuple[tuple[Decimal, ...], Decimal]] = []
    pruebas = []
    for corte in range(24, len(periodos)):
        pasado = dict(zip(periodos[:corte], valores[:corte], strict=True))
        estimado = evaluar(pasado, horizonte=horizonte, alfa=alfa)["pronostico"][0]["cantidad"]
        variables = entradas(valores[:corte], estimado, periodos[corte])
        observado = valores[corte]
        if len(muestras) >= MIN_EJEMPLOS:
            pruebas.append(
                {
                    "periodo": periodos[corte],
                    "observado": observado,
                    "base": estimado,
                    "ridge": corregir(muestras, estimado, variables),
                    "directa": corregir(directas, CERO, variables[1:]),
                }
            )
        muestras.append((variables, observado - estimado))
        directas.append((variables[1:], observado))
    periodo = desplazar_mes(periodos[-1], 1)
    cantidad = None
    if len(muestras) >= MIN_EJEMPLOS:
        cantidad = corregir(muestras, base, entradas(valores, base, periodo))
    return {
        "version": VERSION_RIDGE,
        "periodo": periodo,
        "cantidad": cantidad,
        "muestras": len(muestras),
        "minimo": MIN_EJEMPLOS,
        "pruebas": pruebas,
        "mae_base": sum(abs(f["observado"] - f["base"]) for f in pruebas) / len(pruebas)
        if pruebas
        else None,
        "mae_directa": sum(abs(f["observado"] - f["directa"]) for f in pruebas) / len(pruebas)
        if pruebas
        else None,
        "mae_ridge": sum(abs(f["observado"] - f["ridge"]) for f in pruebas) / len(pruebas)
        if pruebas
        else None,
    }
