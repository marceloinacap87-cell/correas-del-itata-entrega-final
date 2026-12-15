# HU-64: los colores de cuero pasan de una lista fija (TextChoices) a un modelo editable.
#
# Variante.color y Material.color siguen guardando el mismo código ("negro", "cafe", "miel"),
# así que las referencias existentes no cambian: la migración crea un ColorCuero por cada color
# con ese mismo código. Los campos dejan sus opciones fijas y se validan contra la tabla en
# clean(). Es reversible: al revertir se elimina la tabla y los campos recuperan las opciones.

import django.core.validators
from django.db import migrations, models

COLORES_BASE = [("negro", "Negro", 1), ("cafe", "Café", 2), ("miel", "Miel", 3)]


def crear_colores(apps, schema_editor):
    ColorCuero = apps.get_model("catalogo", "ColorCuero")
    Variante = apps.get_model("catalogo", "Variante")
    Material = apps.get_model("catalogo", "Material")
    for codigo, nombre, orden in COLORES_BASE:
        ColorCuero.objects.get_or_create(codigo=codigo, defaults={"nombre": nombre, "orden": orden})
    # Cualquier código que ya esté en uso y no sea uno de los base queda como color propio.
    en_uso = set(Variante.objects.values_list("color", flat=True)) | set(
        Material.objects.exclude(color="").values_list("color", flat=True)
    )
    for indice, codigo in enumerate(sorted(en_uso - {c for c, _, _ in COLORES_BASE}), start=10):
        ColorCuero.objects.get_or_create(
            codigo=codigo, defaults={"nombre": codigo.capitalize(), "orden": indice}
        )


class Migration(migrations.Migration):
    dependencies = [
        ("catalogo", "0006_cantidad_seis_decimales_y_reservado"),
    ]

    operations = [
        migrations.CreateModel(
            name="ColorCuero",
            fields=[
                (
                    "id",
                    models.BigAutoField(
                        auto_created=True, primary_key=True, serialize=False, verbose_name="ID"
                    ),
                ),
                (
                    "codigo",
                    models.CharField(
                        max_length=20,
                        unique=True,
                        validators=[
                            django.core.validators.RegexValidator(
                                "^[a-z][a-z0-9_]*$",
                                "Usa minúsculas sin tildes, números o guion bajo (por ejemplo, "
                                "rojo_oscuro).",
                            )
                        ],
                        verbose_name="código",
                    ),
                ),
                ("nombre", models.CharField(max_length=50, unique=True, verbose_name="nombre")),
                ("orden", models.PositiveSmallIntegerField(default=0, verbose_name="orden")),
                (
                    "activo",
                    models.BooleanField(
                        default=True,
                        help_text="Un color inactivo sigue en las variantes y materiales que ya "
                        "lo usan.",
                        verbose_name="disponible para variantes nuevas",
                    ),
                ),
            ],
            options={
                "verbose_name": "color de cuero",
                "verbose_name_plural": "colores de cuero",
                "ordering": ["orden", "nombre"],
            },
        ),
        migrations.RunPython(crear_colores, migrations.RunPython.noop),
        migrations.AlterField(
            model_name="material",
            name="color",
            field=models.CharField(
                blank=True,
                default="",
                max_length=20,
                verbose_name="color",
            ),
        ),
        migrations.AlterField(
            model_name="variante",
            name="color",
            field=models.CharField(max_length=20, verbose_name="color"),
        ),
    ]
