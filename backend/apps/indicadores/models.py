from typing import ClassVar
from uuid import uuid4

from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models


class ComparacionAnual(models.Model):
    clave = models.UUIDField(default=uuid4, unique=True, editable=False)
    ano = models.PositiveSmallIntegerField()
    parametros = models.JSONField()
    resultados = models.JSONField()
    creada_en = models.DateTimeField(auto_now_add=True)
    creada_por = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)

    def __str__(self) -> str:
        return f"Comparación {self.ano} · {self.pk}"


class TarifaLaboral(models.Model):
    vigente_desde = models.DateField(unique=True)
    monto_hora = models.DecimalField(max_digits=10, decimal_places=2)
    usuario = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)

    class Meta:
        ordering: ClassVar = ["-vigente_desde"]
        constraints: ClassVar = [
            models.CheckConstraint(
                condition=models.Q(monto_hora__gt=0), name="tarifa_laboral_positiva"
            ),
        ]

    def __str__(self) -> str:
        return f"Tarifa desde {self.vigente_desde}"


class RevisionHistorico(models.Model):
    class Area(models.TextChoices):
        VENTAS = "ventas", "Ventas"
        PRODUCCION = "produccion", "Producción"
        MATERIALES = "materiales", "Materiales"
        COMPRAS = "compras", "Compras"

    class Estado(models.TextChoices):
        COMPLETO = "completo", "Completo declarado"
        PARCIAL = "parcial", "Parcial"

    periodo = models.DateField()
    area = models.CharField(max_length=15, choices=Area.choices)
    estado = models.CharField(max_length=10, choices=Estado.choices)
    fuente = models.CharField(max_length=200)
    motivo = models.CharField(max_length=200)
    disponibilidad_revisada = models.BooleanField(default=False)
    huella = models.CharField(max_length=64)
    clave = models.UUIDField(unique=True, editable=False)
    usuario = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    creada_en = models.DateTimeField(auto_now_add=True)

    class Meta:
        indexes: ClassVar = [models.Index(fields=["periodo", "area", "-id"])]
        constraints: ClassVar = [
            models.CheckConstraint(
                condition=models.Q(periodo__day=1), name="revision_mes_primer_dia"
            )
        ]

    def __str__(self) -> str:
        return f"{self.periodo:%Y-%m} · {self.area} · revisión {self.pk}"


class VentanaSinStock(models.Model):
    material = models.ForeignKey("catalogo.Material", on_delete=models.PROTECT)
    inicio = models.DateField()
    fin = models.DateField()
    fuente = models.CharField(max_length=200)
    motivo = models.CharField(max_length=200)
    clave = models.UUIDField(unique=True, editable=False)
    usuario = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    creada_en = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints: ClassVar = [
            models.CheckConstraint(
                condition=models.Q(fin__gte=models.F("inicio")), name="ventana_stock_fechas_validas"
            )
        ]

    def __str__(self) -> str:
        return f"{self.material_id} · sin stock {self.inicio} a {self.fin}"


class EjecucionPredictiva(models.Model):
    """Una recomendación fechada; recalcular crea otra versión, no reescribe la anterior."""

    clave = models.UUIDField(unique=True, editable=False)
    usuario = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    creada_en = models.DateTimeField(auto_now_add=True)
    parametros = models.JSONField()
    entrada = models.JSONField()
    resultado = models.JSONField()
    huella = models.CharField(max_length=64)
    version = models.CharField(max_length=30)

    class Meta:
        ordering: ClassVar = ["-pk"]

    def __str__(self) -> str:
        return f"Ejecución predictiva {self.pk} · {self.version}"

    def save(self, *args, **kwargs):
        if self.pk and type(self).objects.filter(pk=self.pk).exists():
            raise ValidationError("Las ejecuciones son inmutables; crea una nueva versión.")
        return super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise ValidationError("Las ejecuciones conservan su historial; no se eliminan.")
