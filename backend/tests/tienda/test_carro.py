from datetime import date, datetime

import pytest
from django.test import Client
from django.urls import reverse
from django.utils import timezone

from apps.catalogo.models import CanalPrecio, FotoProducto, PrecioCliente
from apps.planificacion.models import ParametrosPlanificacion
from apps.ventas.models import Canal, EstadoPedido, LineaPedido, Pedido

pytestmark = pytest.mark.django_db


@pytest.fixture(autouse=True)
def hoy(monkeypatch):
    monkeypatch.setattr("apps.tienda.views.timezone.localdate", lambda: date(2026, 11, 10))


def test_carro_publico_aplica_precio_general_y_actualiza_por_sesion(client, variante, consumidor):
    PrecioCliente.objects.create(
        producto=variante.producto,
        canal=CanalPrecio.CONSUMIDOR,
        cliente=consumidor,
        precio_neto=1,
        vigente_desde=date(2026, 10, 1),
    )
    url = reverse("tienda:inicio")
    assert client.get(url).status_code == 200
    datos = {"accion": "agregar", "variante": variante.pk, "cantidad": 1}
    respuesta = client.post(url, datos, follow=True)
    assert respuesta.context["total"] == "$15.000"
    assert respuesta.context["fecha_estimada"] == date(2026, 11, 17)
    assert "no-store" in respuesta["Cache-Control"]
    assert Client().get(url).context["total_correas"] == 0
    assert client.post(url, datos, follow=True).context["total"] == "$30.000"
    datos["accion"] = "actualizar"
    assert client.post(url, {**datos, "cantidad": 3}, follow=True).context["total"] == "$45.000"
    assert client.post(url, {**datos, "cantidad": 0}, follow=True).context["total_correas"] == 0
    assert not Pedido.objects.exists()


@pytest.mark.parametrize("legado", [False, True])
def test_carro_recalcula_cupo_y_busca_la_semana_siguiente(
    client, administracion, consumidor, variante, legado
):
    ParametrosPlanificacion.objects.update_or_create(
        pk=1, defaults={"cupo_consumidores_semana": 2, "cupo_consumidores_peak": 2}
    )
    pedido = Pedido.objects.create(
        numero=1,
        cliente=consumidor,
        creado_por=administracion,
        canal=Canal.PRESENCIAL,
        semana_consumidor=None if legado else date(2026, 11, 9),
    )
    if legado:
        Pedido.objects.filter(pk=pedido.pk).update(
            creado_en=timezone.make_aware(datetime(2026, 11, 10, 12))
        )
    LineaPedido.objects.create(pedido=pedido, variante=variante, cantidad=2, precio_neto=12000)
    url = reverse("tienda:inicio")
    datos = {"accion": "agregar", "variante": variante.pk, "cantidad": 1}
    respuesta = client.post(url, datos, follow=True)
    assert respuesta.context["fecha_estimada"] == date(2026, 11, 23)
    assert "16-11-2026" in respuesta.context["detalle_plazo"]
    pedido.estado = EstadoPedido.CANCELADO
    pedido.save(update_fields=["estado"])
    assert client.get(url).context["fecha_estimada"] == date(2026, 11, 17)
    respuesta = client.post(url, {**datos, "accion": "actualizar", "cantidad": 3}, follow=True)
    assert respuesta.context["fecha_estimada"] is None
    assert "supera el cupo semanal" in respuesta.context["detalle_plazo"]


def test_carro_rechaza_variantes_no_publicadas_y_exige_csrf(client, variante):
    url = reverse("tienda:inicio")
    datos = {"accion": "agregar", "variante": variante.pk, "cantidad": 1}
    assert Client(enforce_csrf_checks=True).post(url, datos).status_code == 403
    client.post(url, datos)
    variante.activa = False
    variante.save(update_fields=["activa"])
    respuesta = client.post(url, datos)
    assert respuesta.context["agregar"].errors["variante"]
    assert respuesta.context["total_correas"] == 0


def test_tienda_muestra_foto_del_producto_en_selector_y_en_carro(client, variante):
    FotoProducto.objects.create(
        producto=variante.producto,
        imagen="correa_c4_l.webp",
        miniatura="correa_c4_l_mini.webp",
        ancho=800,
        alto=800,
        texto_alternativo="Correa de cuero café de 4 cm lisa",
    )
    url = reverse("tienda:inicio")
    respuesta = client.get(f"{url}?producto={variante.producto_id}")
    assert respuesta.status_code == 200
    html = respuesta.content.decode()
    assert "correa_c4_l.webp" in html
    assert 'alt="Correa de cuero café de 4 cm lisa"' in html
    assert 'id="tienda-fotos-variantes"' in html

    respuesta_carro = client.post(
        url, {"accion": "agregar", "variante": variante.pk, "cantidad": 1}, follow=True
    )
    html_carro = respuesta_carro.content.decode()
    assert 'class="tienda-linea-foto"' in html_carro
    assert "correa_c4_l_mini.webp" in html_carro
