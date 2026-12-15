from io import StringIO
from uuid import uuid4

import pytest
from django.core.management import call_command
from django.urls import reverse

from apps.compras.models import DemandaHistorica
from apps.cuentas.models import Rol
from apps.indicadores.models import ComparacionAnual
from apps.sitio.menu import menu_trabajador
from apps.ventas.models import Pedido

pytestmark = pytest.mark.django_db


def test_reproduce_y_guarda_un_ano_sin_cambiar_operaciones(
    client,
    crear_usuario,
    con_totp,
    monkeypatch,
):
    monkeypatch.delenv("CLAVE_DEMO", raising=False)
    call_command("cargar_caso", forzar=True, stdout=StringIO())
    cantidad_pedidos = Pedido.objects.count()
    client.force_login(con_totp(crear_usuario(rol=Rol.DUENO)))
    url = reverse("comparacion")
    assert client.get(url).status_code == 200
    datos = {"ano": 2025, "retraso": 2, "clave": uuid4()}
    respuesta = client.post(url, datos, follow=True)
    assert respuesta.status_code == 200
    assert "Serie 2025" in respuesta.content.decode(), respuesta.context["formulario"].errors
    client.post(url, datos)
    corrida = ComparacionAnual.objects.get()
    assert len(corrida.parametros["demanda"]) == 12
    cantidad_anual = sum(
        DemandaHistorica.objects.filter(periodo__year=2025).values_list("correas", flat=True)
    )
    assert sum(fila["cantidad"] for fila in corrida.parametros["pedidos"]) == cantidad_anual
    sin = corrida.resultados["sin_sistema"]
    con = corrida.resultados["con_sistema"]
    assert sin["resumen"]["pedidos"] == con["resumen"]["pedidos"]
    assert sin["resumen"]["entregados"] > 0 and con["resumen"]["entregados"] > 0
    assert 0 <= con["resumen"]["otif_solicitado"] <= 100
    assert Pedido.objects.count() == cantidad_pedidos
    assert client.post(url, {**datos, "ano": 2026, "clave": uuid4()}).status_code == 200
    assert ComparacionAnual.objects.count() == 1


def test_comparacion_solo_para_dueno(client, administracion, con_totp):
    client.force_login(con_totp(administracion))
    assert client.get(reverse("comparacion")).status_code == 403


def test_graficos_enlaza_la_comparacion_anual(client, crear_usuario, con_totp):
    """D-79: la comparación anual se abre desde Gráficos y marca esa entrada del menú."""
    client.force_login(con_totp(crear_usuario(rol=Rol.DUENO)))
    contenido = client.get(reverse("analisis")).content.decode()
    assert f'href="{reverse("comparacion")}"' in contenido
    respuesta = client.get(reverse("comparacion"))
    graficos = next(
        enlace
        for grupo in menu_trabajador(respuesta.wsgi_request)
        for enlace in grupo.enlaces
        if enlace.texto == "Gráficos"
    )
    assert graficos.actual
