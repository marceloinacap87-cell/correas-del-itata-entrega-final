"""HU-79: catálogo de prueba idempotente, marcado como prueba y retirable sin tocar lo real."""

from io import StringIO

import pytest
from django.core.files.storage import default_storage
from django.core.management import CommandError, call_command
from django.utils import timezone

from apps.catalogo import catalogo_web as servicio
from apps.catalogo.models import Categoria, FotoProducto, ModoVenta, Producto
from apps.cuentas.models import Bitacora
from apps.sitio.management.commands.cargar_catalogo_demo import PRODUCTOS
from apps.sitio.models import ConfiguracionSitio

pytestmark = pytest.mark.django_db


def _cargar(*opciones: str) -> str:
    salida = StringIO()
    call_command("cargar_catalogo_demo", "--forzar", *opciones, stdout=salida)
    return salida.getvalue()


def test_exige_debug_o_forzar(settings):
    settings.DEBUG = False
    with pytest.raises(CommandError, match="DEBUG"):
        call_command("cargar_catalogo_demo")


def test_carga_idempotente_con_correas_en_linea_y_el_resto_para_cotizar(programable):
    hoy = timezone.localdate()
    salida = _cargar()
    assert "Catálogo de prueba cargado" in salida
    correas = Categoria.objects.get(slug="correas")
    assert not correas.es_prueba
    c4 = Producto.objects.get(codigo="C4-L")
    assert c4.categoria == correas and c4.publicado_web and c4.modo_venta == ModoVenta.EN_LINEA
    assert not c4.es_prueba
    assert c4.fotos.filter(es_prueba=True).count() == 1
    assert "4 cm lisa" in c4.fotos.get().texto_alternativo
    demo = Producto.objects.filter(es_prueba=True)
    assert demo.count() == len(PRODUCTOS)
    assert set(demo.values_list("modo_venta", flat=True)) == {ModoVenta.COTIZAR}
    montura = Producto.objects.get(codigo="DEMO-MON")
    assert (montura.precio_desde, montura.precio_hasta) == (450_000, 650_000)
    assert montura.categoria.slug == "monturas" and montura.categoria.es_prueba
    foto = montura.fotos.get()
    assert foto.es_prueba and foto.texto_alternativo
    assert foto.imagen.name.endswith(".webp") and default_storage.exists(foto.miniatura.name)
    configuracion = ConfiguracionSitio.vigente()
    assert configuracion.portada_video.name.endswith(".mp4")
    assert not configuracion.portada_imagen and configuracion.nosotros_imagen_alt
    textos = " ".join(Producto.objects.values_list("descripcion", flat=True))
    assert "Jazmín" not in textos and "TJ.cl" not in textos
    tarjetas = {t.producto.codigo: t for t in servicio.catalogo_publico(hoy)}
    assert tarjetas["C4-L"].en_linea and tarjetas["C4-L"].precio.texto.startswith("Desde $")
    assert tarjetas["DEMO-MED"].precio.texto == "Cotización personalizada"
    assert tarjetas["DEMO-MON"].precio.texto == "$450.000 a $650.000 con IVA"

    fotos = FotoProducto.objects.count()
    _cargar()
    assert FotoProducto.objects.count() == fotos
    assert Producto.objects.filter(es_prueba=True).count() == len(PRODUCTOS)
    assert Bitacora.objects.filter(accion="cargar_catalogo_demo").count() == 2


def test_retirar_oculta_lo_de_prueba_sin_tocar_lo_real(
    programable, django_capture_on_commit_callbacks
):
    _cargar()
    c4 = Producto.objects.get(codigo="C4-L")
    rutas = [f.imagen.name for f in FotoProducto.objects.all()]
    video = ConfiguracionSitio.vigente().portada_video.name
    with django_capture_on_commit_callbacks(execute=True):
        salida = _cargar("--retirar")
    assert "retirado" in salida
    assert not FotoProducto.objects.exists()
    assert not Producto.objects.filter(es_prueba=True, publicado_web=True).exists()
    assert not Producto.objects.filter(es_prueba=True, activo=True).exists()
    assert not Categoria.objects.filter(es_prueba=True, activa=True).exists()
    c4.refresh_from_db()
    assert c4.activo and c4.publicado_web and not c4.es_prueba
    assert Categoria.objects.get(slug="correas").activa
    configuracion = ConfiguracionSitio.vigente()
    assert not configuracion.portada_video and not configuracion.portada_imagen
    assert configuracion.whatsapp == "+56989574974"
    assert rutas and not any(default_storage.exists(r) for r in [*rutas, video])
    # Volver a cargar reactiva lo de prueba.
    _cargar()
    assert Producto.objects.filter(es_prueba=True, activo=True).count() == len(PRODUCTOS)


def test_no_toca_la_configuracion_real(programable):
    configuracion = ConfiguracionSitio.vigente()
    configuracion.es_prueba = False
    configuracion.save()
    salida = _cargar()
    assert "no se tocó" in salida
    configuracion.refresh_from_db()
    assert not configuracion.portada_video and not configuracion.portada_imagen
