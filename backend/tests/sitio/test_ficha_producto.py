import pytest
from django.db import connection
from django.db.migrations.executor import MigrationExecutor
from django.urls import reverse

from apps.catalogo.models import Categoria, FotoProducto, ModoVenta, Producto, Variante

pytestmark = pytest.mark.django_db


def test_catalogo_abre_ficha_con_precio_minorista_fotos_y_variantes(client, programable):
    producto = programable["productos"]["C4-L"]
    producto.descripcion = "Correa lisa de cuero con hebilla."
    producto.publicado_web = True
    producto.save(update_fields=["descripcion", "publicado_web"])
    FotoProducto.objects.create(
        producto=producto,
        imagen="correa.jpg",
        miniatura="miniatura.jpg",
        ancho=800,
        alto=600,
        texto_alternativo="Correa negra con hebilla",
    )
    Variante.objects.filter(producto=producto, largo_cm=120).update(activa=False)
    url = reverse("sitio:producto", args=[producto.slug])
    html_catalogo = client.get(reverse("sitio:catalogo")).content.decode()
    assert f'href="{url}"' in html_catalogo
    url_tienda = f"{reverse('tienda:inicio')}?producto={producto.pk}#catalogo-tienda"
    assert f'class="tarjeta-imagen-enlace" href="{url_tienda}"' in html_catalogo

    respuesta = client.get(url)
    assert respuesta.status_code == 200
    html = respuesta.content.decode()
    assert "Correa lisa de cuero con hebilla." in html
    assert 'alt="Correa negra con hebilla"' in html
    assert "Ancho: 4 cm" in html and "Negro" in html and "90, 100, 110" in html
    assert "90, 100, 110, 120" not in html
    assert "$15.000 con IVA" in html
    assert "$10.000" not in html
    assert "stock_fisico" not in html and "CUE-NEG" not in html
    assert "<title>4 cm lisa" in html
    assert 'name="description" content="Correa lisa de cuero con hebilla."' in html
    assert f' rel="canonical" href="http://testserver{url}"' in html
    assert f"http://testserver{url}" in client.get(reverse("sitio:sitemap")).content.decode()


def test_reutilizar_un_codigo_no_cambia_la_url_de_la_ficha_anterior():
    anterior = Producto.objects.create(codigo="C4-L", nombre="Correa lisa", ancho_cm=4)
    original = anterior.slug
    anterior.codigo = "C4-A"
    anterior.save(update_fields=["codigo"])
    nueva = Producto.objects.create(codigo="C4-L", nombre="Correa lisa", ancho_cm=4)
    anterior.refresh_from_db()
    assert anterior.slug == original and nueva.slug != original


def test_ficha_sin_precio_y_productos_no_visibles(client):
    categoria = Categoria.objects.create(nombre="Correas", slug="correas")
    producto = Producto.objects.create(
        codigo="C4-L",
        nombre="Correa para cotizar",
        ancho_cm=4,
        categoria=categoria,
        publicado_web=True,
        modo_venta=ModoVenta.COTIZAR,
    )
    url = reverse("sitio:producto", args=[producto.slug])
    assert "A cotizar" in client.get(url).content.decode()

    categoria.activa = False
    categoria.save(update_fields=["activa"])
    assert client.get(url).status_code == 404
    categoria.activa = True
    categoria.save(update_fields=["activa"])
    producto.publicado_web = False
    producto.save(update_fields=["publicado_web"])
    assert client.get(url).status_code == 404
    assert url not in client.get(reverse("sitio:sitemap")).content.decode()
    assert client.get(reverse("sitio:producto", args=["desconocido"])).status_code == 404


@pytest.mark.django_db(transaction=True)
def test_migracion_asigna_slugs_estables_sin_colisiones_y_es_reversible():
    anterior = [("catalogo", "0008_catalogo_web")]
    ejecutor = MigrationExecutor(connection)
    final = ejecutor.loader.graph.leaf_nodes()
    try:
        ejecutor.migrate(anterior)
        producto_anterior = ejecutor.loader.project_state(anterior).apps.get_model(
            "catalogo", "Producto"
        )
        codigos = ["C4-L", "c4-l", "C4 L", "C4_L"]
        for codigo in codigos:
            producto_anterior.objects.create(codigo=codigo, nombre="Correa lisa", ancho_cm=4)

        MigrationExecutor(connection).migrate(final)
        slugs = set(Producto.objects.values_list("slug", flat=True))
        assert len(slugs) == len(codigos)
        producto = Producto.objects.get(codigo="C4-L")
        original = producto.slug
        producto.nombre = "Correa actualizada"
        producto.save()
        assert Producto.objects.get(pk=producto.pk).slug == original

        MigrationExecutor(connection).migrate(anterior)
        assert set(producto_anterior.objects.values_list("codigo", flat=True)) == set(codigos)
    finally:
        MigrationExecutor(connection).migrate(final)
