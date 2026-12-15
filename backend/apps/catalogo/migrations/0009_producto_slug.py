import re

from django.db import migrations, models
from django.utils.text import slugify


def completar_slugs(apps, schema_editor):
    producto = apps.get_model("catalogo", "Producto")
    productos = producto.objects.using(schema_editor.connection.alias)
    for ficha in productos.only("codigo", "nombre").iterator():
        codigo_url = ficha.codigo.lower()
        if not re.fullmatch(r"[A-Z0-9]+(?:-[A-Z0-9]+)*", ficha.codigo):
            codigo_url = f"x_{ficha.codigo.encode().hex()}"
        ficha.slug = f"{codigo_url}--{slugify(ficha.nombre) or 'producto'}"
        ficha.save(update_fields=["slug"], using=schema_editor.connection.alias)


class Migration(migrations.Migration):
    dependencies = [("catalogo", "0008_catalogo_web")]

    operations = [
        migrations.AddField(
            model_name="producto",
            name="slug",
            field=models.SlugField(max_length=200, editable=False, null=True, db_index=False),
        ),
        migrations.RunPython(completar_slugs, migrations.RunPython.noop),
        migrations.AlterField(
            model_name="producto",
            name="slug",
            field=models.SlugField(max_length=200, editable=False, blank=True, unique=True),
        ),
    ]

