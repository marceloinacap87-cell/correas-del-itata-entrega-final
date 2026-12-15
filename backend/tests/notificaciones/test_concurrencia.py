from concurrent.futures import ThreadPoolExecutor

import pytest
from django.db import close_old_connections, connection

from apps.cuentas.models import Rol, Usuario
from apps.notificaciones.models import Aviso, Recepcion
from apps.notificaciones.services import emitir, procesar_pendientes
from apps.ventas.models import Cliente, Pedido


@pytest.mark.django_db(transaction=True)
def test_dos_distribuidores_no_duplican_aviso_ni_recepcion():
    if connection.vendor != "postgresql":
        pytest.skip("El bloqueo concurrente de la bandeja requiere PostgreSQL real")
    usuario = Usuario.objects.create_user(
        correo="noti@talabarteriachillan.test", nombre="Prueba", rol=Rol.DUENO
    )
    cliente = Cliente.objects.create(razon_social="Cliente sintético", tipo="empresa")
    pedido = Pedido.objects.create(numero=654, cliente=cliente, canal="portal")
    emitir(clave="concurrencia", tipo="pedido_revision", pedido=pedido, despertar=False)

    def distribuir(_):
        close_old_connections()
        try:
            return procesar_pendientes()
        finally:
            close_old_connections()

    with ThreadPoolExecutor(max_workers=2) as pool:
        resultados = list(pool.map(distribuir, range(2)))
    assert sum(resultados) == 1
    assert Aviso.objects.count() == 1
    assert Recepcion.objects.filter(usuario=usuario).count() == 1
