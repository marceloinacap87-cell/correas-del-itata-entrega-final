"""Subida segura de imágenes y del video de portada (HU-63).

Imágenes: se aceptan solo JPEG, PNG o WebP verdaderos (Pillow lee el contenido, no se confía en
la extensión ni en el tipo que declara el navegador), bajo un tamaño y unas dimensiones máximas.
Se recodifican a WebP, lo que descarta EXIF, GPS y cualquier otro metadato, se limita el lado
mayor y se genera una miniatura para las tarjetas. Los nombres de archivo se generan: el nombre
que trae el usuario nunca llega al almacenamiento.

Video: solo MP4 (se revisa la firma `ftyp` del contenedor), bajo un tamaño máximo, y se guarda
tal cual. Recodificar video exigiría ffmpeg, que no está entre las dependencias aprobadas
(docs/03_LIBRERIAS.md); el dueño debe subir un MP4 ya optimizado para la web (H.264, sin audio,
unos 10 a 20 segundos). El video no lleva metadatos personales relevantes como el GPS de una
foto de teléfono, pero aun así conviene exportarlo desde un editor.

Todo se guarda con el almacenamiento por defecto de Django: carpeta local en desarrollo y
Spaces/S3 en producción (config/settings/prod.py).
"""

import io
import uuid
import warnings
from collections.abc import Iterable
from dataclasses import dataclass
from typing import IO, Any, cast

from django.core.exceptions import ValidationError
from django.core.files.base import ContentFile
from django.core.files.storage import default_storage
from django.db.models import Field, Model
from PIL import Image, ImageOps, UnidentifiedImageError

MB = 1024 * 1024
MAX_BYTES_IMAGEN = 5 * MB
# Más de 40 megapíxeles no es una foto de producto razonable y protege contra "bombas" de
# descompresión (una imagen pequeña en bytes que ocupa gigas al abrirla).
MAX_PIXELES = 40_000_000
MAX_LADO = 2000
LADO_MINIATURA = 600
CALIDAD_WEBP = 82
FORMATOS_IMAGEN = {"JPEG", "PNG", "WEBP"}
MAX_BYTES_VIDEO = 20 * MB


@dataclass(frozen=True)
class ImagenProcesada:
    """Rutas guardadas de una imagen recodificada y de su miniatura."""

    imagen: str
    miniatura: str
    ancho: int
    alto: int


def _tamano(archivo: Any) -> int:
    tamano = getattr(archivo, "size", None)
    if tamano is None:
        archivo.seek(0, io.SEEK_END)
        tamano = archivo.tell()
        archivo.seek(0)
    return int(tamano)


def _abrir_imagen(archivo: IO[bytes]) -> Image.Image:
    """Abre y valida la imagen; rechaza lo que no sea JPEG, PNG o WebP de verdad."""
    archivo.seek(0)
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("error", Image.DecompressionBombWarning)
            imagen = Image.open(archivo)
            formato = imagen.format
            ancho, alto = imagen.size
            if formato not in FORMATOS_IMAGEN:
                raise ValidationError("La imagen debe ser JPEG, PNG o WebP.")
            if ancho * alto > MAX_PIXELES:
                raise ValidationError(
                    f"La imagen mide {ancho} × {alto} píxeles: es demasiado grande. "
                    f"Redúcela a menos de {MAX_PIXELES // 1_000_000} megapíxeles."
                )
            imagen.verify()
            # verify() deja la imagen inutilizable: se vuelve a abrir para decodificarla.
            archivo.seek(0)
            imagen = Image.open(archivo)
            imagen.load()
    except ValidationError:
        raise
    except (
        UnidentifiedImageError,
        Image.DecompressionBombError,
        Image.DecompressionBombWarning,
        OSError,
        SyntaxError,
        ValueError,
    ) as error:
        raise ValidationError(
            "El archivo no es una imagen válida. Sube una foto JPEG, PNG o WebP."
        ) from error
    return imagen


def _a_webp(imagen: Image.Image, lado: int) -> tuple[bytes, int, int]:
    copia = imagen.copy()
    copia.thumbnail((lado, lado), Image.Resampling.LANCZOS)
    salida = io.BytesIO()
    # Sin exif= ni icc_profile=: el archivo nuevo no lleva metadatos.
    copia.save(salida, format="WEBP", quality=CALIDAD_WEBP, method=4)
    return salida.getvalue(), copia.width, copia.height


def procesar_imagen(archivo: Any, carpeta: str, *, con_miniatura: bool = True) -> ImagenProcesada:
    """Valida, recodifica y guarda una imagen; devuelve las rutas en el almacenamiento.

    `carpeta` es el prefijo dentro del almacenamiento (por ejemplo, "catalogo/fotos").
    """
    if _tamano(archivo) > MAX_BYTES_IMAGEN:
        raise ValidationError(
            f"La imagen pesa más de {MAX_BYTES_IMAGEN // MB} MB. Sube una versión más liviana."
        )
    imagen = _abrir_imagen(archivo)
    # La orientación que indica el EXIF se aplica a los píxeles antes de descartarlo.
    imagen = ImageOps.exif_transpose(imagen)
    imagen = imagen.convert(
        "RGBA" if "A" in imagen.getbands() or "transparency" in imagen.info else "RGB"
    )
    nombre = uuid.uuid4().hex
    datos, ancho, alto = _a_webp(imagen, MAX_LADO)
    ruta = default_storage.save(f"{carpeta}/{nombre}.webp", ContentFile(datos))
    ruta_miniatura = ""
    if con_miniatura:
        datos_mini, _, _ = _a_webp(imagen, LADO_MINIATURA)
        ruta_miniatura = default_storage.save(
            f"{carpeta}/{nombre}-mini.webp", ContentFile(datos_mini)
        )
    return ImagenProcesada(imagen=ruta, miniatura=ruta_miniatura, ancho=ancho, alto=alto)


def guardar_video(archivo: Any, carpeta: str) -> str:
    """Valida que sea un MP4 bajo el tamaño máximo y lo guarda sin procesar, con nombre nuevo."""
    nombre_original = (getattr(archivo, "name", "") or "").lower()
    if not nombre_original.endswith(".mp4"):
        raise ValidationError("El video debe ser un archivo MP4.")
    if _tamano(archivo) > MAX_BYTES_VIDEO:
        raise ValidationError(
            f"El video pesa más de {MAX_BYTES_VIDEO // MB} MB. Exporta una versión más corta "
            "o con menos calidad."
        )
    archivo.seek(0)
    cabecera = archivo.read(12)
    archivo.seek(0)
    if len(cabecera) < 12 or cabecera[4:8] != b"ftyp":
        raise ValidationError("El archivo no es un video MP4 válido.")
    return default_storage.save(f"{carpeta}/{uuid.uuid4().hex}.mp4", archivo)


def etiqueta(modelo: type[Model], campo: str) -> str:
    """Nombre visible de un campo de modelo, para las descripciones de la bitácora."""
    return str(cast(Field, modelo._meta.get_field(campo)).verbose_name)  # type: ignore[type-arg]


def borrar_archivos(rutas: Iterable[str | None]) -> None:
    """Borra varios archivos; pensado para `transaction.on_commit`."""
    for ruta in rutas:
        borrar_archivo(ruta or "")


def borrar_archivo(ruta: str) -> None:
    """Borra un archivo del almacenamiento si existe (fotos y videos reemplazados)."""
    if ruta and default_storage.exists(ruta):
        default_storage.delete(ruta)
