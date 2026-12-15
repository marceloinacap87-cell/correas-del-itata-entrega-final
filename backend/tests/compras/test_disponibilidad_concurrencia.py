from concurrent.futures import ThreadPoolExecutor
from datetime import date
from threading import Barrier
from uuid import uuid4

import pytest
from django.core.exceptions import ValidationError
from django.db import close_old_connections, connection

from apps.catalogo.models import LineaLista, ListaMateriales, Material, Producto, Variante
from apps.compras.disponibilidad import aplicar_alternativa, guardar_evaluacion
from apps.compras.models import AplicacionAbastecimiento, OrdenCompra, Proveedor, ProveedorMaterial
from apps.cuentas.models import Rol, Usuario
from apps.ventas.models import Cliente, LineaPedido, Pedido


@pytest.mark.django_db(transaction=True)
@pytest.mark.parametrize("misma_evaluacion", [True, False])
def test_dos_aprobaciones_concurrentes_no_duplican_compra(misma_evaluacion):
    if connection.vendor != "postgresql":
        pytest.skip("Requiere bloqueo de filas PostgreSQL")
    usuario = Usuario.objects.create_user(
        correo="hu82@talabarteriachillan.test", nombre="Prueba", rol=Rol.DUENO
    )
    producto = Producto.objects.create(codigo="C82", nombre="Correa prueba", ancho_cm=4)
    variante = Variante.objects.create(producto=producto, color="negro", largo_cm=100)
    material = Material.objects.create(
        codigo="CU82", nombre="Cuero prueba", tipo="cuero", unidad="piel"
    )
    lista = ListaMateriales.objects.create(
        variante=variante, version=1, vigente_desde=date(2026, 1, 1)
    )
    LineaLista.objects.create(lista=lista, material=material, cantidad=1)
    proveedor = Proveedor.objects.create(nombre="Proveedor prueba", condicion_pago="Contado")
    oferta = ProveedorMaterial.objects.create(
        proveedor=proveedor,
        material=material,
        lote_minimo=1,
        precio_neto=100,
        plazo_dias=3,
        plazo_peak_dias=5,
    )
    cliente = Cliente.objects.create(razon_social="Cliente sintético", tipo="empresa")
    pedido = Pedido.objects.create(numero=982, cliente=cliente)
    LineaPedido.objects.create(pedido=pedido, variante=variante, cantidad=4, precio_neto=1000)
    primera = guardar_evaluacion(usuario=usuario, clave=uuid4())
    segunda = primera if misma_evaluacion else guardar_evaluacion(usuario=usuario, clave=uuid4())
    barrera = Barrier(2)

    def aprobar(evaluacion_id):
        close_old_connections()
        try:
            titular = Usuario.objects.get(pk=usuario.pk)
            barrera.wait(timeout=15)
            try:
                return aplicar_alternativa(
                    usuario=titular,
                    evaluacion_id=evaluacion_id,
                    oferta_id=oferta.pk,
                    motivo="Compra necesaria",
                ).orden_id
            except ValidationError as error:
                assert "Cambió" in str(error)
                return None
        finally:
            close_old_connections()

    with ThreadPoolExecutor(max_workers=2) as pool:
        resultados = list(pool.map(aprobar, [primera.pk, segunda.pk]))
    assert OrdenCompra.objects.count() == AplicacionAbastecimiento.objects.count() == 1
    assert sum(r is not None for r in resultados) == (2 if misma_evaluacion else 1)
