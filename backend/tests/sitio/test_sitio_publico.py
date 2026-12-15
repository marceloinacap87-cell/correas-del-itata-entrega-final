"""HU-65 a HU-68: portada, catálogo, Nosotros, contacto, legales, robots, sitemap y metadatos.

Todo lo que muestran las páginas viene de la configuración del sitio y del catálogo web; las
páginas públicas nunca muestran precios de empresa, costos ni datos internos.
"""

from datetime import date
from decimal import Decimal
from typing import Any
from unittest import mock
from urllib.parse import quote, urlencode

import pytest
from django.conf import settings
from django.http import HttpResponse
from django.urls import reverse
from django.utils import timezone

from apps.catalogo import catalogo_web as servicio
from apps.catalogo.models import Categoria, ModoVenta, Producto
from apps.catalogo.services import con_iva, pesos
from apps.cuentas.models import Rol
from apps.sitio.models import ConfiguracionSitio

pytestmark = pytest.mark.django_db

HOY = date(2026, 11, 11)


@pytest.fixture(autouse=True)
def _hoy():
    with mock.patch.object(timezone, "localdate", return_value=HOY):
        yield


@pytest.fixture
def configuracion() -> ConfiguracionSitio:
    c = ConfiguracionSitio.vigente()
    c.whatsapp = "+56911112222"
    c.telefono = "+56422223333"
    c.correo_contacto = "hola@ejemplo.test"
    c.instagram = "cuero_prueba"
    c.direccion = "Calle Larga 123"
    c.comuna = "Chillán"
    c.region = "Ñuble"
    c.horario = "Lunes a viernes: 10:00 a 18:00\nSábado: 10:00 a 13:00"
    c.portada_titulo = "Título de portada de prueba"
    c.portada_lema = "Lema de prueba para la portada"
    c.nosotros_titulo = "Nuestra historia de prueba"
    c.nosotros_texto = "Somos un **taller** de prueba.\n\n<script>alert(1)</script>"
    c.pie_texto = "Texto del pie de prueba"
    c.politica_privacidad = "## Datos de prueba\n\nTratamos tus datos de prueba."
    c.terminos_venta = "## Retracto\n\nTienes derecho a retracto de prueba."
    c.save()
    return c


@pytest.fixture
def publicado(programable, dueno, configuracion) -> dict[str, Any]:
    """C4-L en línea (Correas), un bolso para cotizar y productos que no deben aparecer."""
    correas = Categoria.objects.create(nombre="Correas", slug="correas", orden=1)
    bolsos = Categoria.objects.create(nombre="Bolsos", slug="bolsos", orden=2)
    oculta = Categoria.objects.create(nombre="Oculta", slug="oculta", orden=3)
    c4 = programable["productos"]["C4-L"]
    c4.categoria = correas
    c4.descripcion = "Correa lisa de 4 cm"
    c4.save()
    servicio.publicar_producto(usuario=dueno, producto=c4, publicar=True, motivo="x", hoy=HOY)
    bolso = Producto.objects.create(
        codigo="BOL-1",
        nombre="Bolso de prueba",
        ancho_cm=0,
        categoria=bolsos,
        descripcion="Bolso hecho a mano",
        modo_venta=ModoVenta.COTIZAR,
        precio_desde=35000,
        precio_hasta=95000,
        publicado_web=True,
    )
    Producto.objects.create(
        codigo="NOP-1", nombre="Producto sin publicar", ancho_cm=0, categoria=bolsos
    )
    Producto.objects.create(
        codigo="OCU-1",
        nombre="Producto de categoría oculta",
        ancho_cm=0,
        categoria=oculta,
        modo_venta=ModoVenta.COTIZAR,
        publicado_web=True,
    )
    oculta.activa = False
    oculta.save()
    return {"c4": c4, "bolso": bolso, "correas": correas, "bolsos": bolsos}


def _html(client, nombre: str, **kwargs: Any) -> str:
    respuesta = client.get(reverse(nombre), **kwargs)
    assert respuesta.status_code == 200, (nombre, respuesta.status_code)
    return respuesta.content.decode()


# --- Portada y páginas públicas sin sesión


@pytest.mark.parametrize(
    "nombre",
    [
        "inicio",
        "sitio:catalogo",
        "sitio:nosotros",
        "sitio:contacto",
        "sitio:privacidad",
        "sitio:terminos",
        "tienda:inicio",
    ],
)
def test_paginas_publicas_responden_sin_sesion_con_metadatos(client, publicado, nombre):
    respuesta = client.get(reverse(nombre))
    assert respuesta.status_code == 200
    html = respuesta.content.decode()
    assert "<title>" in html and settings.NOMBRE_SITIO in html
    assert '<meta name="description" content="' in html
    assert 'property="og:title"' in html and 'property="og:url"' in html
    assert '<link rel="canonical" href="http://testserver' in html
    assert 'content="index, follow"' in html
    assert 'rel="icon" href="/static/sitio/marca.svg"' in html
    assert 'href="#contenido"' in html  # saltar al contenido
    assert "unsafe-inline" not in respuesta.headers["Content-Security-Policy"]
    # Encabezado público: Ingresar y Crear cuenta; pie con el acceso del equipo.
    consulta = urlencode({"next": reverse(nombre)})
    assert f'href="{reverse("ingreso_clientes")}?{consulta}"' in html
    assert f'href="{reverse("crear_cuenta")}"' in html
    assert f'href="{reverse("ingreso_trabajadores")}"' in html
    assert settings.RAZON_SOCIAL in html


def test_portada_muestra_configuracion_y_catalogo(client, publicado):
    html = _html(client, "inicio")
    for texto in (
        "Título de portada de prueba",
        "Lema de prueba para la portada",
        "Nuestra historia de prueba",
        "Texto del pie de prueba",
        "Lunes a viernes: 10:00 a 18:00",
        "Calle Larga 123, Chillán, Ñuble",
        "Correa lisa de 4 cm",
        "Bolso de prueba",
        "$35.000 a $95.000 con IVA",
    ):
        assert texto in html, texto
    assert "<strong>taller</strong>" in html
    assert "<script>alert(1)</script>" not in html
    assert 'href="https://wa.me/56911112222"' in html
    assert 'href="tel:+56422223333"' in html
    assert 'href="mailto:hola@ejemplo.test"' in html
    assert 'href="https://www.instagram.com/cuero_prueba/"' in html
    assert "https://www.google.com/maps/search/?api=1" in html
    assert "boton-whatsapp" in html
    assert "Pausar video" not in html
    assert 'popovertarget="preguntas-frecuentes"' in html
    assert "Preguntas frecuentes" in html
    assert "boton-preguntas-solo" not in html


def test_productos_no_publicados_o_de_categoria_oculta_no_aparecen(client, publicado):
    for nombre in ("inicio", "sitio:catalogo"):
        html = _html(client, nombre)
        assert "Producto sin publicar" not in html
        assert "Producto de categoría oculta" not in html
        assert "?categoria=oculta" not in html


def test_en_linea_lleva_a_la_tienda_y_cotizar_a_whatsapp(client, publicado):
    html = _html(client, "sitio:catalogo")
    c4 = publicado["c4"]
    assert f'href="{reverse("tienda:inicio")}?producto={c4.pk}#catalogo-tienda"' in html
    assert "Ver en la tienda" in html
    mensaje = quote("Hola, quiero cotizar: Bolso de prueba")
    assert f'href="https://wa.me/56911112222?text={mensaje}"' in html
    assert "Cotizar por WhatsApp" in html


def test_sin_whatsapp_cotizar_lleva_a_contacto(client, publicado, configuracion):
    configuracion.whatsapp = ""
    configuracion.save()
    html = _html(client, "sitio:catalogo")
    assert "Cotizar por WhatsApp" not in html
    assert f'href="{reverse("sitio:contacto")}"' in html
    assert "boton-whatsapp" not in html
    assert "boton-preguntas-solo" in html


def test_ninguna_pagina_publica_revela_precios_de_empresa_ni_datos_internos(client, publicado):
    # C4-L: 10.000 neto para empresas (11.900 con IVA) y 12.605,04 para consumidores.
    consumidor = pesos(con_iva(Decimal("12605.04")))
    empresa = pesos(con_iva(Decimal("10000")))
    for nombre in ("inicio", "sitio:catalogo", "sitio:nosotros", "sitio:contacto"):
        html = _html(client, nombre)
        assert empresa not in html and "11.900" not in html
        for interno in (
            # Con href="...": /portal/pedidos/ (Mis pedidos del cliente) contiene /pedidos/.
            f'href="{reverse("ventas:bandeja")}"',
            f'href="{reverse("catalogo:precios")}"',
            f'href="{reverse("materiales:lista")}"',
            "/administracion-sitio/",
            "Bitácora",
            "costo",
            "C4-L",  # el código interno del producto no se publica
        ):
            assert interno not in html, (nombre, interno)
    assert f"Desde {consumidor} con IVA" in _html(client, "sitio:catalogo")


# --- Filtros


def test_filtro_por_categoria_sin_javascript(client, publicado):
    html = _html(client, "sitio:catalogo", data={"categoria": "bolsos"})
    assert "Bolso de prueba" in html
    assert "Correa lisa de 4 cm" not in html
    activo = 'data-filtro="bolsos" aria-current="true"'
    assert f'href="/catalogo/?categoria=bolsos" class="boton-categoria" {activo}' in html
    # Filtrado en el servidor: la grilla no está completa y el JS no filtra en la página.
    assert "data-grilla-completa" not in html
    completo = _html(client, "sitio:catalogo")
    assert "data-grilla-completa" in completo and 'data-categoria="correas"' in completo


@pytest.mark.parametrize("slug", ["no-existe", "oculta"])
def test_categoria_desconocida_u_oculta_da_404(client, publicado, slug):
    assert client.get(reverse("sitio:catalogo"), {"categoria": slug}).status_code == 404


def test_catalogo_vacio_invita_a_contactar(client, configuracion):
    html = _html(client, "sitio:catalogo")
    assert "Estamos preparando el catálogo" in html


# --- Legales, robots y sitemap


def test_paginas_legales_editables(client, configuracion):
    privacidad = _html(client, "sitio:privacidad")
    assert "<h2>Datos de prueba</h2>" in privacidad
    terminos = _html(client, "sitio:terminos")
    assert "Tienes derecho a retracto de prueba." in terminos


def test_robots_y_sitemap_solo_publicos(client):
    robots = client.get("/robots.txt")
    assert robots.status_code == 200
    assert robots["Content-Type"].startswith("text/plain")
    texto = robots.content.decode()
    assert "Sitemap: http://testserver/sitemap.xml" in texto
    assert "administracion-sitio" not in texto and "/api/" not in texto
    sitemap = client.get("/sitemap.xml")
    assert sitemap.status_code == 200
    assert sitemap["Content-Type"].startswith("application/xml")
    xml = sitemap.content.decode()
    assert xml.startswith('<?xml version="1.0" encoding="UTF-8"?>')
    publicas = ("/", "/catalogo/", "/nosotros/", "/contacto/", "/tienda/", "/privacidad/")
    for ruta in (*publicas, "/terminos/"):
        assert f"<loc>http://testserver{ruta}</loc>" in xml
    for interna in ("/pedidos/", "/cuentas/", "/sitio/configurar/", "/mi-cuenta/", "/equipo/"):
        assert interna not in xml


def test_paginas_publicas_no_aceptan_post(client):
    assert client.post(reverse("sitio:catalogo")).status_code == 405
    assert client.post(reverse("inicio")).status_code == 405


# --- Raíz con sesión


def test_con_sesion_la_raiz_delega_en_inicio(client, crear_usuario, con_totp):
    with mock.patch("apps.cuentas.views.inicio", return_value=HttpResponse("panel")) as inicio:
        client.force_login(con_totp(crear_usuario(rol=Rol.DUENO)))
        respuesta = client.get(reverse("inicio"))
    assert inicio.called
    assert respuesta.content == b"panel"


def test_sin_sesion_la_raiz_no_llama_a_inicio(client, configuracion):
    with mock.patch("apps.cuentas.views.inicio") as inicio:
        assert client.get(reverse("inicio")).status_code == 200
    assert not inicio.called


@pytest.mark.parametrize("rol", [Rol.CONSUMIDOR, Rol.CLIENTE_EMPRESA])
def test_cliente_puede_volver_a_portada_con_sesion(client, crear_usuario, configuracion, rol):
    usuario = crear_usuario(rol=rol)
    client.force_login(usuario)
    with mock.patch("apps.cuentas.views.inicio") as inicio:
        respuesta = client.get(reverse("inicio"))
    assert respuesta.status_code == 200
    assert "sitio/portada.html" in [plantilla.name for plantilla in respuesta.templates]
    assert "Título de portada de prueba" in respuesta.content.decode()
    assert not inicio.called
    assert int(client.session["_auth_user_id"]) == usuario.pk


# --- Tienda preseleccionada desde el catálogo


def test_tienda_preselecciona_el_producto_del_catalogo(client, publicado):
    c4 = publicado["c4"]
    html = _html(client, "tienda:inicio", data={"producto": c4.pk})
    assert "selected" in html.split('name="variante"')[1].split("</select>")[0]


def test_tienda_ignora_preseleccion_ajena(client, publicado):
    html = _html(client, "tienda:inicio", data={"producto": publicado["bolso"].pk})
    assert "selected" not in html.split('name="variante"')[1].split("</select>")[0].replace(
        'value="" selected', ""
    )
    assert client.get(reverse("tienda:inicio"), {"variante": "x"}).status_code == 200


# --- Encabezado de clientes con sesión


def test_cliente_con_sesion_ve_su_nombre_mi_cuenta_y_salir(client, crear_usuario, configuracion):
    client.force_login(crear_usuario(rol=Rol.CONSUMIDOR, nombre="Ana Cliente"))
    html = _html(client, "sitio:catalogo")
    assert "Ana Cliente" in html
    assert f'href="{reverse("mi_cuenta")}"' in html
    assert f'action="{reverse("account_logout")}"' in html
    assert f'href="{reverse("crear_cuenta")}"' not in html
    assert "tema-publico" in html
    assert "data-carrito-enlace" in html
    assert "data-notificaciones" not in html
    assert "centro-campana" not in html


def test_cliente_empresa_ve_el_portal_en_el_encabezado(client, crear_usuario, configuracion):
    client.force_login(crear_usuario(rol=Rol.CLIENTE_EMPRESA))
    html = _html(client, "sitio:catalogo")
    assert f'href="{reverse("portal:solicitar")}"' in html
    assert f'href="{reverse("portal:mis_pedidos")}"' in html
    assert f'href="{reverse("ventas:bandeja")}"' not in html
    assert "data-carrito-enlace" in html
    assert "data-notificaciones" not in html


def test_icono_carrito_muestra_contador_y_enlace_en_encabezado_publico(client, configuracion):
    html_vacio = _html(client, "inicio")
    assert "data-carrito-enlace" in html_vacio
    assert 'aria-label="Carrito de compras (vacío)"' in html_vacio
    assert "data-carrito-contador" not in html_vacio

    sesion = client.session
    sesion["carro_tienda"] = {"10": 2, "11": 1}
    sesion.save()

    html_con_items = _html(client, "sitio:catalogo")
    assert f'href="{reverse("tienda:inicio")}#carro-tienda"' in html_con_items
    assert 'aria-label="Carrito de compras (3 productos)"' in html_con_items
    assert "data-carrito-contador>3</span>" in html_con_items


def test_notificaciones_solo_visibles_para_trabajadores(
    client, crear_usuario, con_totp, configuracion
):
    administracion = crear_usuario(rol=Rol.ADMINISTRACION)
    con_totp(administracion)
    client.force_login(administracion)
    html_admin = _html(client, "inicio")
    assert "data-notificaciones" in html_admin
    assert "centro-campana" in html_admin
    assert "data-carrito-enlace" not in html_admin
