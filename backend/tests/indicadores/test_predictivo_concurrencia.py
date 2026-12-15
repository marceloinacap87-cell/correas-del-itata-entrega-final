from concurrent.futures import ThreadPoolExecutor
from datetime import date
from decimal import Decimal
from threading import Barrier
from uuid import uuid4

import pytest
from django.db import close_old_connections, connection

from apps.compras.models import DemandaHistorica
from apps.cuentas.models import Bitacora, Usuario
from apps.indicadores.models import EjecucionPredictiva
from apps.indicadores.predictivo import ejecutar
from motores.proyeccion import desplazar_mes


@pytest.mark.django_db(transaction=True)
def test_dos_reintentos_concurrentes_conservan_una_ejecucion():
    if connection.vendor != "postgresql":
        pytest.skip("Requiere PostgreSQL real")
    dueno = Usuario.objects.create_user(correo="motor@ejemplo.test", nombre="Motor", rol="dueno")
    DemandaHistorica.objects.bulk_create(
        [
            DemandaHistorica(periodo=desplazar_mes(date(2023, 1, 1), n), correas=100)
            for n in range(24)
        ]
    )
    clave = uuid4()
    barrera = Barrier(2)

    def calcular(_):
        close_old_connections()
        try:
            usuario = Usuario.objects.get(pk=dueno.pk)
            barrera.wait(timeout=15)
            return ejecutar(
                usuario=usuario,
                desde=date(2023, 1, 1),
                hasta=date(2024, 12, 1),
                horizonte=1,
                fuente="caso",
                alfa=Decimal("0.3"),
                color="negro",
                ajuste=Decimal(0),
                mes_evento=None,
                motivo="",
                clave=clave,
            ).pk
        finally:
            close_old_connections()

    with ThreadPoolExecutor(max_workers=2) as pool:
        ids = list(pool.map(calcular, range(2)))
    assert ids[0] == ids[1]
    assert EjecucionPredictiva.objects.count() == 1
    assert Bitacora.objects.filter(accion="ejecutar_motor_predictivo").count() == 1
