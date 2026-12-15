"""Crea el contador del número correlativo común de pedidos (RN-01). Reversible."""

from django.db import migrations


def crear(apps, schema_editor):
    """Crea el contador en 0 si no existe."""
    apps.get_model("ventas", "Correlativo").objects.get_or_create(nombre="pedido")


def eliminar(apps, schema_editor):
    """Al revertir, borra el contador solo si nunca se usó (ultimo=0).

    Si ya numeró pedidos se conserva, para no reiniciar la numeración al volver a migrar.
    """
    apps.get_model("ventas", "Correlativo").objects.filter(nombre="pedido", ultimo=0).delete()


class Migration(migrations.Migration):
    dependencies = [("ventas", "0002_correlativo_pedido_lineapedido")]

    operations = [migrations.RunPython(crear, eliminar)]
