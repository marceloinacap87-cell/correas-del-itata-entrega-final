"""La carga BI se serializa con un candado consultivo en PostgreSQL."""

from datetime import date
from uuid import uuid4

import pytest
from django.db import connection
from django.test.utils import CaptureQueriesContext

from apps.bi.carga import cargar

pytestmark = pytest.mark.django_db


def test_cargar_toma_el_candado_solo_en_postgresql():
    with CaptureQueriesContext(connection) as consultas:
        carga = cargar(desde=date(2026, 10, 1), hasta=date(2026, 10, 31), clave=uuid4())
    con_candado = [
        c["sql"] for c in consultas.captured_queries if "pg_advisory_xact_lock" in c["sql"]
    ]
    assert len(con_candado) == (1 if connection.vendor == "postgresql" else 0)
    siguiente = cargar(desde=date(2026, 10, 1), hasta=date(2026, 10, 31), clave=uuid4())
    assert siguiente.version == carga.version + 1
