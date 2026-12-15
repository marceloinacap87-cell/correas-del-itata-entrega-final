"""Planificación: estaciones, tiempos estándar, calendario y parámetros de capacidad.

Todos los valores son parámetros editables (05_DATOS_SEMILLA.md): los [S] se confirman con la
empresa y se recalibran con la medición en el taller (HU-29).
"""

from datetime import time
from decimal import Decimal
from typing import Any, ClassVar

from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models


class Estacion(models.Model):
    """Paso del proceso productivo, con su orden y la persona responsable."""

    nombre = models.CharField("nombre", max_length=50, unique=True)
    orden = models.PositiveSmallIntegerField("orden", unique=True)
    responsable = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        verbose_name="responsable",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="+",
    )
    activa = models.BooleanField("activa", default=True)

    class Meta:
        verbose_name = "estación"
        verbose_name_plural = "estaciones"
        ordering: ClassVar = ["orden"]

    def __str__(self) -> str:
        return f"{self.orden}. {self.nombre}"


class TiempoEstandar(models.Model):
    """Minutos por 100 correas y preparación de una estación para un producto, por vigencia."""

    estacion = models.ForeignKey(
        Estacion, verbose_name="estación", on_delete=models.PROTECT, related_name="tiempos"
    )
    producto = models.ForeignKey(
        "catalogo.Producto", verbose_name="producto", on_delete=models.PROTECT, related_name="+"
    )
    minutos_100u = models.DecimalField(
        "minutos por 100 correas",
        max_digits=8,
        decimal_places=2,
        validators=[MinValueValidator(Decimal("0"))],
    )
    preparacion_min = models.DecimalField(
        "preparación por pedido (min)",
        max_digits=8,
        decimal_places=2,
        default=Decimal("0"),
        validators=[MinValueValidator(Decimal("0"))],
    )
    vigente_desde = models.DateField("vigente desde")

    class Meta:
        verbose_name = "tiempo estándar"
        verbose_name_plural = "tiempos estándar"
        ordering: ClassVar = ["estacion__orden", "producto__codigo", "-vigente_desde"]
        constraints: ClassVar = [
            models.UniqueConstraint(
                fields=["estacion", "producto", "vigente_desde"], name="tiempo_unico_por_vigencia"
            ),
        ]

    def __str__(self) -> str:
        return f"{self.estacion.nombre} {self.producto_id}: {self.minutos_100u} min/100"


class Calendario(models.Model):
    """Excepción de disponibilidad: sin estación afecta a todo el taller (0 = cerrado)."""

    estacion = models.ForeignKey(
        Estacion,
        verbose_name="estación afectada",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="excepciones",
    )
    fecha = models.DateField("día", db_index=True)
    minutos_disponibles = models.PositiveIntegerField("minutos de jornada ese día")
    motivo = models.CharField("motivo", max_length=100, blank=True, default="")

    class Meta:
        verbose_name = "excepción de calendario"
        verbose_name_plural = "calendario"
        ordering: ClassVar = ["fecha"]
        constraints: ClassVar = [
            models.UniqueConstraint(
                fields=["fecha"],
                condition=models.Q(estacion__isnull=True),
                name="calendario_taller_unico_por_dia",
            ),
            models.UniqueConstraint(
                fields=["fecha", "estacion"],
                condition=models.Q(estacion__isnull=False),
                name="calendario_estacion_unico_por_dia",
            ),
        ]

    def __str__(self) -> str:
        donde = self.estacion.nombre if self.estacion else "Taller"
        return f"{self.fecha:%d-%m-%Y} {donde}: {self.minutos_disponibles} min"


class ParametrosPlanificacion(models.Model):
    """Fila única con los parámetros de capacidad (D-18). Valores iniciales del caso."""

    jornada_minutos = models.PositiveIntegerField("jornada (min)", default=480)  # [S]
    eficiencia = models.DecimalField(
        "eficiencia",
        max_digits=4,
        decimal_places=2,
        default=Decimal("0.70"),  # [C]
        validators=[MinValueValidator(Decimal("0.01")), MaxValueValidator(Decimal("1"))],
    )
    dias_despacho = models.PositiveSmallIntegerField("días de despacho", default=1)  # [S]
    inicio_jornada = models.TimeField(default=time(8))  # [S]
    lote_max = models.PositiveSmallIntegerField(default=50, validators=[MinValueValidator(1)])
    secado_horas = models.PositiveSmallIntegerField(default=4)
    corte_secado = models.TimeField(default=time(14))
    cupo_consumidores_semana = models.PositiveIntegerField(
        "cupo semanal de consumidores", default=46
    )  # [C] RN-09
    cupo_consumidores_peak = models.PositiveIntegerField(
        "cupo semanal de consumidores en peak", default=70
    )  # [C] RN-09
    meses_peak = models.CharField(
        "meses de peak", max_length=40, default="9,12", help_text="Números separados por coma."
    )  # [C]

    class Meta:
        verbose_name = "parámetros de planificación"
        verbose_name_plural = "parámetros de planificación"
        constraints: ClassVar = [
            models.CheckConstraint(condition=models.Q(id=1), name="parametros_fila_unica"),
        ]

    def __str__(self) -> str:
        return "Parámetros de planificación"

    def save(self, *args: Any, **kwargs: Any) -> None:
        """Siempre guarda la fila 1: los parámetros son una fila única (D-18)."""
        self.pk = 1
        super().save(*args, **kwargs)

    def clean(self) -> None:
        """Valida que `meses_peak` sea una lista de meses válidos."""
        try:
            self.lista_meses_peak()
        except ValueError as error:
            raise ValidationError({"meses_peak": str(error)}) from error

    def lista_meses_peak(self) -> frozenset[int]:
        """Meses de `meses_peak` como números; ignora los espacios y las comas sobrantes."""
        meses = set()
        for parte in filter(None, (trozo.strip() for trozo in self.meses_peak.split(","))):
            mes = int(parte)
            if not 1 <= mes <= 12:
                raise ValueError(f"{mes} no es un mes válido.")
            meses.add(mes)
        return frozenset(meses)

    @classmethod
    def vigentes(cls) -> "ParametrosPlanificacion":
        """La fila única de parámetros. La crea si falta, como respaldo de la migración 0002."""
        parametros, _ = cls.objects.get_or_create(pk=1)
        return parametros
