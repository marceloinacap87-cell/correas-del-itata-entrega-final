"""Mismo control PostgreSQL que Bitacora; reversible y sin reescribir evidencia."""
from django.db import migrations

TABLAS = ("politica", "aceptacion", "evento", "cierre")


def crear(apps, schema_editor):
    if schema_editor.connection.vendor != "postgresql":
        return
    schema_editor.execute("""CREATE OR REPLACE FUNCTION privacidad_evidencia_inmutable()
        RETURNS trigger LANGUAGE plpgsql AS $$ BEGIN
        RAISE EXCEPTION USING MESSAGE = 'La evidencia de privacidad es inmutable',
        ERRCODE = 'insufficient_privilege'; END; $$""")
    for tabla in TABLAS:
        schema_editor.execute(f"""CREATE TRIGGER privacidad_{tabla}_inmutable
            BEFORE UPDATE OR DELETE ON privacidad_{tabla}
            FOR EACH ROW EXECUTE FUNCTION privacidad_evidencia_inmutable()""")


def quitar(apps, schema_editor):
    if schema_editor.connection.vendor != "postgresql":
        return
    for tabla in TABLAS:
        schema_editor.execute(f"DROP TRIGGER IF EXISTS privacidad_{tabla}_inmutable ON privacidad_{tabla}")
    schema_editor.execute("DROP FUNCTION IF EXISTS privacidad_evidencia_inmutable()")


class Migration(migrations.Migration):
    dependencies = [("privacidad", "0002_incidente_proveedor_tratamiento")]
    operations = [migrations.RunPython(crear, quitar)]
