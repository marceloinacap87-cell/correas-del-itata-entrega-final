"""Campo Despacho.validacion y migración de datos reversible para despachos históricos (HU-107)."""

from typing import Any

from django.db import migrations, models


def marcar_despachos_historicos(apps: Any, schema_editor: Any) -> None:
    Despacho = apps.get_model("ventas", "Despacho")
    Despacho.objects.filter(validacion__isnull=True).update(validacion="migracion")


def revertir_despachos_historicos(apps: Any, schema_editor: Any) -> None:
    Despacho = apps.get_model("ventas", "Despacho")
    Despacho.objects.filter(validacion="migracion").update(validacion=None)


class Migration(migrations.Migration):
    dependencies = [
        ("ventas", "0010_cliente_telefono"),
    ]

    operations = [
        migrations.AddField(
            model_name="despacho",
            name="validacion",
            field=models.CharField(
                blank=True,
                choices=[
                    ("recepcion", "Recepción de bodega"),
                    ("migracion", "Migración histórica"),
                ],
                max_length=20,
                null=True,
            ),
        ),
        migrations.RunPython(
            marcar_despachos_historicos,
            revertir_despachos_historicos,
        ),
    ]
