"""Evaluación de admisión comercial con antecedentes tributarios ya consultados."""

from collections.abc import Collection
from dataclasses import dataclass

from .rut import rut_es_valido


@dataclass(frozen=True)
class SituacionTributaria:
    inicio_actividades: bool
    vigente: bool
    actividades: tuple[tuple[str, str], ...] = ()


@dataclass(frozen=True)
class Regla:
    clave: str
    cumple: bool
    motivo: str


@dataclass(frozen=True)
class Resultado:
    reglas: tuple[Regla, ...]

    @property
    def admitida(self) -> bool:
        return all(regla.cumple for regla in self.reglas)

    @property
    def motivos(self) -> tuple[str, ...]:
        return tuple(regla.motivo for regla in self.reglas if not regla.cumple)


def evaluar(
    rut: str, situacion: SituacionTributaria, actividades_permitidas: Collection[str]
) -> Resultado:
    return Resultado(
        (
            Regla(
                "rut", rut_es_valido(rut), "El RUT no tiene formato o dígito verificador válido."
            ),
            Regla("inicio_actividades", situacion.inicio_actividades, "Sin inicio de actividades."),
            Regla("vigencia", situacion.vigente, "La situación tributaria no está vigente."),
            Regla(
                "actividad",
                any(codigo in actividades_permitidas for codigo, _ in situacion.actividades),
                "Las actividades registradas no coinciden con las habilitadas para esta cuenta.",
            ),
        )
    )
