"""Bitácora inmutable en PostgreSQL: el trigger rechaza UPDATE y DELETE en SQL directo.

Se salta en SQLite (D-09). En PostgreSQL: `DATABASE_URL=postgres://... uv run pytest`.
"""

import pytest
from django.db import DatabaseError, connection, transaction

from apps.cuentas.models import Bitacora
from apps.cuentas.services import registrar

pytestmark = [
    pytest.mark.django_db,
    pytest.mark.skipif(
        connection.vendor != "postgresql", reason="El trigger solo existe en PostgreSQL"
    ),
]


@pytest.fixture
def fila(crear_usuario):
    usuario = crear_usuario()
    return registrar(usuario, "prueba_trigger", usuario, "motivo original")


def test_update_crudo_falla(fila):
    with (
        pytest.raises(DatabaseError, match="solo admite inserciones"),
        transaction.atomic(),
        connection.cursor() as cursor,
    ):
        cursor.execute("UPDATE cuentas_bitacora SET motivo = 'alterado' WHERE id = %s", [fila.pk])
    assert Bitacora.objects.get(pk=fila.pk).motivo == "motivo original"


def test_delete_crudo_falla(fila):
    with (
        pytest.raises(DatabaseError, match="solo admite inserciones"),
        transaction.atomic(),
        connection.cursor() as cursor,
    ):
        cursor.execute("DELETE FROM cuentas_bitacora WHERE id = %s", [fila.pk])
    assert Bitacora.objects.filter(pk=fila.pk).exists()


def test_insert_sigue_permitido(fila):
    assert Bitacora.objects.filter(accion="prueba_trigger").count() == 1


@pytest.mark.django_db(transaction=True)
def test_truncate_de_las_pruebas_no_se_bloquea(crear_usuario):
    """pytest-django vacía las tablas con TRUNCATE al terminar las pruebas transaccionales."""
    usuario = crear_usuario()
    registrar(usuario, "prueba_trigger", usuario)
    with connection.cursor() as cursor:
        cursor.execute("TRUNCATE cuentas_bitacora")
    assert not Bitacora.objects.exists()
