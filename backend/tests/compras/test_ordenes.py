"""Compra aprobada, emisión y recepción parcial CA-19."""

from datetime import timedelta
from decimal import Decimal
from uuid import uuid4

import pytest
from django.urls import reverse
from django.utils import timezone

from apps.catalogo.models import Material, TipoMaterial, Unidad
from apps.compras.models import (
    EstadoCompra,
    OrdenCompra,
    Proveedor,
    ProveedorMaterial,
    RecepcionCompra,
)
from apps.cuentas.models import Bitacora, Rol
from apps.inventario.models import MovimientoInventario

pytestmark = pytest.mark.django_db


@pytest.fixture
def oferta():
    proveedor = Proveedor.objects.create(
        nombre="Curtiembre de prueba",
        condicion_pago="Crédito",
        cupo_credito=1_000_000,
        deuda_vigente=50000,
    )
    material = Material.objects.create(
        codigo="CU-17", nombre="Cuero", tipo=TipoMaterial.CUERO, unidad=Unidad.PIEL, stock_fisico=2
    )
    return ProveedorMaterial.objects.create(
        proveedor=proveedor,
        material=material,
        lote_minimo=10,
        precio_neto=50000,
        plazo_dias=5,
        plazo_peak_dias=8,
    )


def _datos(oferta, cantidad="10"):
    return {
        "oferta": oferta.pk,
        "cantidad": cantidad,
        "fecha": (timezone.localdate() + timedelta(days=5)).isoformat(),
        "clave": str(uuid4()),
    }


def test_ca19_recepcion_parcial_y_rechazo(client, crear_usuario, jefe_bodega, con_totp, oferta):
    aprobacion = reverse("aprobar_orden_compra")
    datos = _datos(oferta)
    con_totp(jefe_bodega)
    client.force_login(jefe_bodega)
    assert client.post(aprobacion, datos).status_code == 403
    client.force_login(con_totp(crear_usuario(rol=Rol.DUENO)))
    propuesta = client.get(
        reverse("ordenes_compra"), {k: v for k, v in datos.items() if k != "clave"}
    )
    assert propuesta.context["formulario"].initial["oferta"] == oferta
    assert client.post(aprobacion, datos).status_code == 302
    assert client.post(aprobacion, datos).status_code == 302
    orden = OrdenCompra.objects.get()
    linea = orden.lineas.get()
    url = reverse("recibir_linea_compra", args=[linea.pk])
    client.force_login(jefe_bodega)
    recepcion = {
        "aceptada": "7",
        "rechazada": "1",
        "motivo": "Dos faltantes y una defectuosa",
        "clave": str(uuid4()),
    }
    client.post(url, recepcion)
    assert not RecepcionCompra.objects.exists()
    client.post(reverse("emitir_orden_compra", args=[orden.pk]))
    client.post(url, {**recepcion, "motivo": ""})
    assert not RecepcionCompra.objects.exists()
    client.post(url, recepcion)
    respuesta = client.post(url, recepcion, follow=True)
    assert "Recepción parcial" in respuesta.content.decode()
    linea.refresh_from_db()
    oferta.material.refresh_from_db()
    oferta.proveedor.refresh_from_db()
    assert linea.pendiente == 3 and oferta.material.stock_fisico == 9
    assert oferta.proveedor.deuda_vigente == Decimal(400000)
    assert MovimientoInventario.objects.get().cantidad == 7
    assert Bitacora.objects.filter(accion="recibir_orden_compra").count() == 1
    client.post(url, {"aceptada": "3", "rechazada": "0", "clave": str(uuid4())})
    orden.refresh_from_db()
    assert orden.estado == EstadoCompra.RECIBIDA


def test_compra_exige_lote_y_cupo(client, crear_usuario, con_totp, oferta):
    client.force_login(con_totp(crear_usuario(rol=Rol.DUENO)))
    url = reverse("aprobar_orden_compra")
    assert "múltiplo" in client.post(url, _datos(oferta, "9"), follow=True).content.decode()
    client.post(url, _datos(oferta))
    assert "cupo de crédito" in client.post(url, _datos(oferta), follow=True).content.decode()
    assert OrdenCompra.objects.count() == 1
