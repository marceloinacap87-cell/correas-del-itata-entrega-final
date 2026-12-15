from concurrent.futures import ThreadPoolExecutor
from datetime import date
from threading import Barrier
from uuid import uuid4

import pytest
from django.db import close_old_connections, connection

from apps.cuentas.models import Bitacora, Usuario
from apps.indicadores.historicos import revisar
from apps.indicadores.models import RevisionHistorico


@pytest.mark.django_db(transaction=True)
def test_reintento_concurrente_registra_una_revision_y_una_bitacora():
    if connection.vendor != "postgresql":
        pytest.skip("Requiere PostgreSQL real")
    usuario = Usuario.objects.create_user(
        correo="revision@talabarteriachillan.test", nombre="Prueba", rol="dueno"
    )
    clave = uuid4()
    barrera = Barrier(2)

    def guardar(_):
        close_old_connections()
        try:
            titular = Usuario.objects.get(pk=usuario.pk)
            barrera.wait(timeout=15)
            return revisar(
                usuario=titular,
                periodo=date(2026, 9, 1),
                area="ventas",
                estado="parcial",
                fuente="Registro sintético",
                motivo="Prueba concurrente",
                disponibilidad_revisada=False,
                clave=clave,
            ).pk
        finally:
            close_old_connections()

    with ThreadPoolExecutor(max_workers=2) as pool:
        resultados = list(pool.map(guardar, range(2)))
    assert resultados[0] == resultados[1]
    assert RevisionHistorico.objects.count() == 1
    assert Bitacora.objects.filter(accion="revisar_historico").count() == 1
