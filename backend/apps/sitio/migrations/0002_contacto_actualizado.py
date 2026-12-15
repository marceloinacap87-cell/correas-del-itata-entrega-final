"""Contacto entregado por el cliente el 20-nov-2026: WhatsApp y teléfono +56 9 8957 4974 e
Instagram @talabarteria_chillan.

Solo reemplaza los valores anteriores (+56 9 6402 0658 y talabarteriachillan) donde sigan
guardados: si el dueño ya escribió otro dato en la configuración, se respeta.
"""

import django.core.validators
from django.db import migrations, models

ANTERIOR_NUMERO = "+56964020658"
NUEVO_NUMERO = "+56989574974"
ANTERIOR_INSTAGRAM = "talabarteriachillan"
NUEVO_INSTAGRAM = "talabarteria_chillan"
MENSAJE = "Escribe el número con código de país, por ejemplo +56 9 8957 4974."


def _reemplazar(apps, desde: dict[str, str], hacia: dict[str, str]) -> None:
    configuracion = apps.get_model("sitio", "ConfiguracionSitio")
    for campo, valor in desde.items():
        configuracion.objects.filter(**{campo: valor}).update(**{campo: hacia[campo]})


def actualizar(apps, schema_editor):
    _reemplazar(
        apps,
        {"whatsapp": ANTERIOR_NUMERO, "telefono": ANTERIOR_NUMERO, "instagram": ANTERIOR_INSTAGRAM},
        {"whatsapp": NUEVO_NUMERO, "telefono": NUEVO_NUMERO, "instagram": NUEVO_INSTAGRAM},
    )


def revertir(apps, schema_editor):
    _reemplazar(
        apps,
        {"whatsapp": NUEVO_NUMERO, "telefono": NUEVO_NUMERO, "instagram": NUEVO_INSTAGRAM},
        {"whatsapp": ANTERIOR_NUMERO, "telefono": ANTERIOR_NUMERO, "instagram": ANTERIOR_INSTAGRAM},
    )


class Migration(migrations.Migration):
    dependencies = [
        ("sitio", "0001_configuracion_sitio"),
    ]

    operations = [
        migrations.AlterField(
            model_name="configuracionsitio",
            name="whatsapp",
            field=models.CharField(
                blank=True,
                max_length=16,
                validators=[django.core.validators.RegexValidator("^\\+[1-9]\\d{7,14}$", MENSAJE)],
                verbose_name="WhatsApp",
            ),
        ),
        migrations.AlterField(
            model_name="configuracionsitio",
            name="telefono",
            field=models.CharField(
                blank=True,
                max_length=16,
                validators=[django.core.validators.RegexValidator("^\\+[1-9]\\d{7,14}$", MENSAJE)],
                verbose_name="teléfono",
            ),
        ),
        migrations.RunPython(actualizar, revertir),
    ]
