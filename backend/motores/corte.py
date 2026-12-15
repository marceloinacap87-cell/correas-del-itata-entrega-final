"""Combinación de tiras de cuero por ancho y color, sin acceso a Django."""

from collections import Counter, defaultdict
from collections.abc import Iterable
from dataclasses import dataclass
from decimal import Decimal


@dataclass(frozen=True)
class ParametrosCorte:
    largo_piel_cm: int = 250
    ancho_piel_cm: int = 63
    extra_tira_cm: int = 12
    columnas_3: int = 20
    columnas_4: int = 15
    holgura_pct: Decimal = Decimal(5)


@dataclass(frozen=True)
class LineaCorte:
    ancho_cm: int
    color: str
    largo_cm: int
    cantidad: int


@dataclass(frozen=True)
class CombinacionCorte:
    largo_a_cm: int
    largo_b_cm: int | None
    cantidad: int


@dataclass(frozen=True)
class GrupoCorte:
    ancho_cm: int
    color: str
    correas: int
    pieles_base: int
    pieles_estimadas: Decimal
    area_usada: int
    correas_por_piel: Decimal
    retazo_pct: Decimal
    columnas: tuple[CombinacionCorte, ...]


def _combinar(tiras: Counter[int], largo_piel: int) -> tuple[CombinacionCorte, ...]:
    largos = sorted(tiras)
    corto, largo = 0, len(largos) - 1
    combinaciones = []
    while corto < largo:
        menor, mayor = largos[corto], largos[largo]
        if menor + mayor > largo_piel:
            combinaciones.append(CombinacionCorte(mayor, None, tiras[mayor]))
            largo -= 1
            continue
        parejas = min(tiras[menor], tiras[mayor])
        combinaciones.append(CombinacionCorte(mayor, menor, parejas))
        tiras[menor] -= parejas
        tiras[mayor] -= parejas
        if not tiras[menor]:
            corto += 1
        if not tiras[mayor]:
            largo -= 1
    if corto == largo:
        ultimo = largos[corto]
        parejas, solas = (
            divmod(tiras[ultimo], 2) if 2 * ultimo <= largo_piel else (0, tiras[ultimo])
        )
        if parejas:
            combinaciones.append(CombinacionCorte(ultimo, ultimo, parejas))
        if solas:
            combinaciones.append(CombinacionCorte(ultimo, None, solas))
    return tuple(combinaciones)


def sugerir_corte(
    lineas: Iterable[LineaCorte], parametros: ParametrosCorte
) -> tuple[GrupoCorte, ...]:
    capacidades = {3: parametros.columnas_3, 4: parametros.columnas_4}
    if (
        min(parametros.largo_piel_cm, parametros.ancho_piel_cm, *capacidades.values()) <= 0
        or parametros.extra_tira_cm < 0
        or not 0 <= parametros.holgura_pct <= 100
        or any(
            ancho * columnas > parametros.ancho_piel_cm for ancho, columnas in capacidades.items()
        )
    ):
        raise ValueError("Revisa las dimensiones, el número de columnas y la holgura de la piel.")
    tiras: dict[tuple[int, str], Counter[int]] = defaultdict(Counter)
    for linea in lineas:
        if linea.ancho_cm not in capacidades:
            raise ValueError(f"No hay columnas configuradas para correas de {linea.ancho_cm} cm.")
        largo = linea.largo_cm + parametros.extra_tira_cm
        if linea.cantidad <= 0 or linea.largo_cm <= 0 or largo > parametros.largo_piel_cm:
            raise ValueError("Hay una tira que no cabe en la piel o una cantidad inválida.")
        tiras[(linea.ancho_cm, linea.color)][largo] += linea.cantidad
    if not tiras:
        raise ValueError("La orden no contiene correas para cortar.")
    grupos = []
    for (ancho, color), cantidades in sorted(tiras.items()):
        correas = sum(cantidades.values())
        area_usada = ancho * sum(largo * cantidad for largo, cantidad in cantidades.items())
        columnas = _combinar(cantidades, parametros.largo_piel_cm)
        total = sum(columna.cantidad for columna in columnas)
        capacidad = capacidades[ancho]
        pieles = (total + capacidad - 1) // capacidad
        area_total = pieles * parametros.largo_piel_cm * parametros.ancho_piel_cm
        grupos.append(
            GrupoCorte(
                ancho,
                color,
                correas,
                pieles,
                pieles * (1 + parametros.holgura_pct / 100),
                area_usada,
                Decimal(correas * capacidad) / total,
                Decimal(100 * (area_total - area_usada)) / area_total,
                columnas,
            )
        )
    return tuple(grupos)
