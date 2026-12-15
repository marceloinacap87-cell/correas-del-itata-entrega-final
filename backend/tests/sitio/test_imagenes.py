"""HU-63: validación y recodificación de imágenes (tipo real, tamaño, dimensiones y EXIF)."""

from io import BytesIO

import pytest
from django.core.exceptions import ValidationError
from django.core.files.storage import default_storage
from PIL import Image

from apps.sitio import archivos
from apps.sitio.archivos import MAX_LADO, procesar_imagen

from .conftest import imagen_bytes, subida

pytestmark = pytest.mark.django_db


def _abrir(ruta: str) -> Image.Image:
    with default_storage.open(ruta, "rb") as archivo:
        imagen = Image.open(BytesIO(archivo.read()))
        imagen.load()
    return imagen


def test_archivo_falso_con_extension_jpg_se_rechaza():
    falso = subida("foto.jpg", b"<?php echo 'hola'; ?>" * 50, "image/jpeg")
    with pytest.raises(ValidationError, match="no es una imagen válida"):
        procesar_imagen(falso, "pruebas")


def test_imagen_truncada_se_rechaza():
    truncada = imagen_bytes()[:300]
    with pytest.raises(ValidationError):
        procesar_imagen(subida(contenido=truncada), "pruebas")


def test_formato_no_permitido_aunque_sea_imagen():
    with pytest.raises(ValidationError, match="JPEG, PNG o WebP"):
        procesar_imagen(subida("anim.gif", imagen_bytes("GIF"), "image/gif"), "pruebas")


def test_imagen_enorme_en_pixeles_se_rechaza():
    # 8000 × 6000 = 48 megapíxeles en un PNG liviano (una "bomba" de descompresión pequeña).
    enorme = imagen_bytes("PNG", (8000, 6000), optimize=True)
    assert len(enorme) < archivos.MAX_BYTES_IMAGEN
    with pytest.raises(ValidationError, match="demasiado grande"):
        procesar_imagen(subida("grande.png", enorme, "image/png"), "pruebas")


def test_archivo_sobre_el_tamano_maximo_se_rechaza(monkeypatch):
    monkeypatch.setattr(archivos, "MAX_BYTES_IMAGEN", 1000)
    with pytest.raises(ValidationError, match="pesa más de"):
        procesar_imagen(subida(), "pruebas")


def test_quita_exif_limita_dimensiones_y_genera_miniatura():
    exif = Image.Exif()
    exif[0x010F] = "Fabricante del teléfono"  # Make
    exif[0x8825] = {2: (36.0, 36.0, 0.0)}  # GPSInfo
    original = imagen_bytes("JPEG", (3000, 1500), exif=exif)
    assert Image.open(BytesIO(original)).getexif()
    procesada = procesar_imagen(subida("IMG_0001 casa.jpg", original), "pruebas")
    assert procesada.imagen.startswith("pruebas/") and procesada.imagen.endswith(".webp")
    assert "IMG_0001" not in procesada.imagen and "casa" not in procesada.imagen
    imagen = _abrir(procesada.imagen)
    assert imagen.format == "WEBP"
    assert not imagen.getexif()
    assert "exif" not in imagen.info
    assert (imagen.width, imagen.height) == (MAX_LADO, MAX_LADO // 2)
    assert (procesada.ancho, procesada.alto) == (MAX_LADO, MAX_LADO // 2)
    miniatura = _abrir(procesada.miniatura)
    assert max(miniatura.size) == archivos.LADO_MINIATURA


def test_aplica_la_orientacion_del_exif_antes_de_quitarlo():
    exif = Image.Exif()
    exif[0x0112] = 6  # rotada 90°: la foto vertical se guardó acostada
    procesada = procesar_imagen(subida(contenido=imagen_bytes("JPEG", (400, 200), exif=exif)), "p")
    assert (procesada.ancho, procesada.alto) == (200, 400)


def test_png_con_transparencia_y_webp_se_aceptan():
    salida = BytesIO()
    Image.new("RGBA", (300, 200), (120, 70, 30, 0)).save(salida, format="PNG")
    png = procesar_imagen(subida("a.png", salida.getvalue(), "image/png"), "pruebas")
    assert _abrir(png.imagen).mode == "RGBA"
    webp = procesar_imagen(subida("a.webp", imagen_bytes("WEBP"), "image/webp"), "pruebas")
    assert webp.ancho == 800
    sin_mini = procesar_imagen(subida(), "pruebas", con_miniatura=False)
    assert sin_mini.miniatura == ""
