"""Páginas públicas de I6: acceso anónimo, filtros y salida segura."""

import xml.etree.ElementTree as ET

import pytest

from apps.catalogo.models import Categoria, Producto
from apps.sitio.models import ConfiguracionSitio

pytestmark = pytest.mark.django_db


@pytest.mark.parametrize(
    "ruta", ["/", "/catalogo/", "/nosotros/", "/contacto/", "/privacidad/", "/terminos/"]
)
def test_paginas_sin_cuenta(client, ruta):
    respuesta = client.get(ruta)
    assert respuesta.status_code == 200
    assert b"<h1" in respuesta.content
    assert b"og:title" in respuesta.content
    assert client.post(ruta).status_code == 405


def test_catalogo_filtra_y_oculta(client):
    categoria = Categoria.objects.create(nombre="Correas", slug="correas")
    otra = Categoria.objects.create(nombre="Bolsos", slug="bolsos")
    Producto.objects.create(
        ancho_cm=4, codigo="PUB", nombre="Correa visible", categoria=categoria, publicado_web=True
    )
    Producto.objects.create(
        ancho_cm=4, codigo="OTR", nombre="Bolso visible", categoria=otra, publicado_web=True
    )
    Producto.objects.create(
        ancho_cm=4, codigo="OCU", nombre="Producto oculto", categoria=categoria, publicado_web=False
    )
    respuesta = client.get("/catalogo/?categoria=correas")
    assert respuesta.status_code == 200
    texto = respuesta.content.decode()
    assert "Correa visible" in texto
    assert "Bolso visible" not in texto
    assert "Producto oculto" not in texto
    assert client.get("/catalogo/?categoria=inexistente").status_code == 404


def test_textos_configurables_se_escapan(client):
    configuracion = ConfiguracionSitio.vigente()
    configuracion.portada_titulo = "<script>alert(1)</script>"
    configuracion.correo_contacto = "contacto@example.test"
    configuracion.save()
    respuesta = client.get("/")
    assert b"<script>alert(1)</script>" not in respuesta.content
    assert b"&lt;script&gt;" in respuesta.content
    assert b"mailto:contacto@example.test" in respuesta.content


def test_sitemap_y_robots(client):
    respuesta = client.get("/sitemap.xml")
    assert respuesta.status_code == 200
    raiz = ET.fromstring(respuesta.content)  # noqa: S314 - XML propio del servidor de prueba
    urls = [
        elemento.text for elemento in raiz.iter("{http://www.sitemaps.org/schemas/sitemap/0.9}loc")
    ]
    assert "http://testserver/catalogo/" in urls
    assert all("equipo" not in url for url in urls)
    robots = client.get("/robots.txt")
    assert robots.status_code == 200
    assert b"Sitemap: http://testserver/sitemap.xml" in robots.content
