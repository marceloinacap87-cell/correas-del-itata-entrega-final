"""Bitácora inmutable también en la base de datos (PostgreSQL).

El ORM ya bloquea save() sobre filas existentes, update() y delete(); este trigger cubre el
SQL directo (consola, scripts, otra aplicación con las mismas credenciales). Es BEFORE UPDATE
OR DELETE FOR EACH ROW: TRUNCATE no dispara triggers de fila, así que el vaciado de tablas de
pytest-django (flush con TRUNCATE en las pruebas transaccionales) sigue funcionando. Bloquear
TRUNCATE corresponde a los privilegios del rol de la aplicación, no a este trigger.

En SQLite (D-09, respaldo local) la migración no hace nada.
"""

from django.db import migrations

# Una sentencia por elemento, sin "%": schema_editor.execute pasa parámetros al driver.
CREAR = [
    """
    CREATE OR REPLACE FUNCTION cuentas_bitacora_inmutable() RETURNS trigger
    LANGUAGE plpgsql AS $$
    BEGIN
        RAISE EXCEPTION USING
            MESSAGE = 'La bitácora solo admite inserciones: ' || TG_OP || ' bloqueado.',
            ERRCODE = 'insufficient_privilege';
    END;
    $$
    """,
    "DROP TRIGGER IF EXISTS cuentas_bitacora_inmutable ON cuentas_bitacora",
    """
    CREATE TRIGGER cuentas_bitacora_inmutable
        BEFORE UPDATE OR DELETE ON cuentas_bitacora
        FOR EACH ROW EXECUTE FUNCTION cuentas_bitacora_inmutable()
    """,
]

ELIMINAR = [
    "DROP TRIGGER IF EXISTS cuentas_bitacora_inmutable ON cuentas_bitacora",
    "DROP FUNCTION IF EXISTS cuentas_bitacora_inmutable()",
]


def crear_trigger(apps, schema_editor):
    if schema_editor.connection.vendor == "postgresql":
        for sentencia in CREAR:
            schema_editor.execute(sentencia)


def eliminar_trigger(apps, schema_editor):
    if schema_editor.connection.vendor == "postgresql":
        for sentencia in ELIMINAR:
            schema_editor.execute(sentencia)


class Migration(migrations.Migration):
    dependencies = [
        ("cuentas", "0003_alter_bitacora_usuario"),
    ]

    operations = [
        migrations.RunPython(crear_trigger, eliminar_trigger, elidable=False),
    ]
