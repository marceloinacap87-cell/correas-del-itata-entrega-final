"""Modelo TiempoReferencia y semilla inicial [S] de 05_DATOS_SEMILLA.md (HU-110)."""

from typing import Any

from django.core.validators import MinValueValidator
from django.db import migrations, models

SEMILLA_TIEMPOS_REFERENCIA: tuple[tuple[str, int], ...] = (
    ("evaluacion", 8),
    ("materiales", 8),
    ("aprobacion", 24),
    ("orden", 8),
    ("fabricacion", 72),
    ("recepcion", 8),
    ("entrega", 24),
    ("facturacion", 24),
)


def cargar_tiempos_referencia(apps: Any, schema_editor: Any) -> None:
    TiempoReferencia = apps.get_model("flujo", "TiempoReferencia")
    for etapa, horas in SEMILLA_TIEMPOS_REFERENCIA:
        TiempoReferencia.objects.get_or_create(etapa=etapa, defaults={"horas": horas})


def revertir_tiempos_referencia(apps: Any, schema_editor: Any) -> None:
    TiempoReferencia = apps.get_model("flujo", "TiempoReferencia")
    TiempoReferencia.objects.filter(
        etapa__in=[etapa for etapa, _ in SEMILLA_TIEMPOS_REFERENCIA]
    ).delete()


class Migration(migrations.Migration):
    initial = True

    dependencies = []

    operations = [
        migrations.CreateModel(
            name="TiempoReferencia",
            fields=[
                (
                    "id",
                    models.BigAutoField(
                        auto_created=True, primary_key=True, serialize=False, verbose_name="ID"
                    ),
                ),
                (
                    "etapa",
                    models.CharField(
                        choices=[
                            ("evaluacion", "Registro y evaluación"),
                            ("materiales", "Visto bueno de materiales"),
                            ("aprobacion", "Aprobación y confirmación"),
                            ("orden", "Órdenes de trabajo"),
                            ("fabricacion", "Fabricación"),
                            ("recepcion", "Recepción de terminados"),
                            ("entrega", "Despacho y entrega"),
                            ("facturacion", "Documento tributario"),
                        ],
                        max_length=25,
                        unique=True,
                    ),
                ),
                (
                    "horas",
                    models.PositiveIntegerField(
                        validators=[MinValueValidator(1)]
                    ),
                ),
            ],
            options={
                "ordering": ["pk"],
                "constraints": [
                    models.CheckConstraint(
                        condition=models.Q(("horas__gt", 0)),
                        name="tiempo_referencia_horas_positivas",
                    )
                ],
            },
        ),
        migrations.RunPython(
            cargar_tiempos_referencia,
            revertir_tiempos_referencia,
        ),
    ]
