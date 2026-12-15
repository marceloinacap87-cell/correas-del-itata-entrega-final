"""Crea la fila única de parámetros con los valores del caso (evita crearla en un GET)."""

from django.db import migrations


def crear(apps, schema_editor):
    """Crea la fila 1 con los valores por omisión del modelo; si ya existe, no la toca."""
    apps.get_model("planificacion", "ParametrosPlanificacion").objects.get_or_create(pk=1)


def no_hacer_nada(apps, schema_editor):
    """Al revertir se conserva la fila: puede tener valores ya editados."""


class Migration(migrations.Migration):
    dependencies = [("planificacion", "0001_initial")]

    operations = [migrations.RunPython(crear, no_hacer_nada)]
