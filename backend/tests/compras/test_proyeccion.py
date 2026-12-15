"""La proyección usa el historial importado y es de acceso interno."""

from datetime import date
from io import StringIO

import pytest
import time_machine
from django.core.management import call_command
from django.urls import reverse

from apps.compras.models import AlertaAbastecimiento, DemandaHistorica
from apps.compras.tasks import actualizar_alertas
from apps.cuentas.models import Rol
from motores.proyeccion import desplazar_mes

pytestmark = pytest.mark.django_db


def test_proyeccion_por_producto_y_periodo(client, jefe_bodega, con_totp):
    url = reverse("proyeccion")
    client.force_login(con_totp(jefe_bodega))
    assert "24 meses" in client.get(url).content.decode()
    DemandaHistorica.objects.bulk_create(
        DemandaHistorica(periodo=desplazar_mes(date(2024, 1, 1), mes), correas=1200)
        for mes in range(24)
    )
    respuesta = client.get(url, {"meses": 6, "producto": "C4-L"})
    assert respuesta.context["filas"][0] == (date(2026, 1, 1), 525, None)
    assert len(respuesta.context["filas"]) == 6
    assert "MAPE" in respuesta.content.decode()


def test_cliente_no_ve_la_proyeccion(client, crear_usuario):
    client.force_login(crear_usuario(rol=Rol.CLIENTE_EMPRESA))
    assert client.get(reverse("proyeccion")).status_code == 403


def test_septiembre_advierte_capacidad_y_proyecta_materiales(
    client, jefe_bodega, con_totp, monkeypatch
):
    monkeypatch.delenv("CLAVE_DEMO", raising=False)
    call_command("cargar_caso", forzar=True, stdout=StringIO())
    DemandaHistorica.objects.filter(periodo__gte=date(2026, 9, 1)).delete()
    client.force_login(con_totp(jefe_bodega))
    respuesta = client.get(reverse("proyeccion"), {"meses": 3, "color": "negro"})
    assert respuesta.context["filas"][0][0] == date(2026, 9, 1)
    assert respuesta.context["filas"][0][2] is True
    insumos = {
        codigo: (cantidad, tope) for codigo, cantidad, tope in respuesta.context["materiales"][0][1]
    }
    assert insumos["CUE-NEG"][0] > 0
    demanda_fragua, tope_fragua = insumos["HEB-FRA"]
    assert demanda_fragua > tope_fragua == 200
    assert "Supera el tope mensual" in respuesta.content.decode()


@time_machine.travel("2026-08-31 15:00:00+00:00", tick=False)
def test_reorden_muestra_alternativa_y_credito_pendiente(
    client, jefe_bodega, con_totp, monkeypatch
):
    monkeypatch.delenv("CLAVE_DEMO", raising=False)
    call_command("cargar_caso", forzar=True, stdout=StringIO())
    DemandaHistorica.objects.filter(periodo__gte=date(2026, 9, 1)).delete()
    client.force_login(con_totp(jefe_bodega))
    respuesta = client.get(reverse("proyeccion"), {"meses": 3, "color": "cafe"})
    cuero = [
        fila for fila in respuesta.context["simulaciones"] if fila.material.codigo == "CUE-CAF"
    ]
    principal, respaldo = cuero
    assert principal.credito_pendiente and principal.resultado.cantidad_posible == 0
    assert respaldo.respaldo and respaldo.resultado.cantidad_posible > 0
    assert respaldo.resultado.costo_neto == respaldo.resultado.cantidad_posible * 145000
    assert "Revisar abastecimiento" in respuesta.content.decode()


@time_machine.travel("2026-08-31 15:00:00+00:00", tick=False)
def test_alertas_diarias_requieren_mezcla_y_no_se_duplican(
    client, crear_usuario, con_totp, monkeypatch
):
    monkeypatch.delenv("CLAVE_DEMO", raising=False)
    call_command("cargar_caso", forzar=True, stdout=StringIO())
    DemandaHistorica.objects.filter(periodo__gte=date(2026, 9, 1)).delete()
    assert actualizar_alertas() == 0
    client.force_login(con_totp(crear_usuario(rol=Rol.DUENO)))
    url = reverse("configurar_mezcla_compras")
    assert client.post(url, {"negro": 0, "cafe": 100, "miel": 0}).status_code == 302
    activas = actualizar_alertas()
    assert activas > 0
    assert actualizar_alertas() == activas
    assert AlertaAbastecimiento.objects.count() == activas
    cuero = AlertaAbastecimiento.objects.get(material__codigo="CUE-CAF")
    assert cuero.fecha_quiebre is not None
    assert "Quiebre estimado" in client.get(reverse("ordenes_compra")).content.decode()
