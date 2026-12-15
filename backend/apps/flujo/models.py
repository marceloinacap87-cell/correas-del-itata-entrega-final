"""Parámetros configurables del tablero de flujo entre secciones (HU-110)."""

from typing import ClassVar

from django.core.validators import MinValueValidator
from django.db import models

from .etapas import Etapa


class TiempoReferencia(models.Model):
    """Tiempo máximo esperado en horas para cada etapa del flujo antes de marcarse detenido [S]."""

    etapa = models.CharField(max_length=25, choices=Etapa.choices, unique=True)
    horas = models.PositiveIntegerField(validators=[MinValueValidator(1)])

    class Meta:
        ordering: ClassVar = ["pk"]
        constraints: ClassVar = [
            models.CheckConstraint(
                condition=models.Q(horas__gt=0),
                name="tiempo_referencia_horas_positivas",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.get_etapa_display()}: {self.horas} h"
