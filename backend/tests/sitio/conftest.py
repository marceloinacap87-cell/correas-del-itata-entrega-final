"""Fixtures del sitio público y del catálogo web: usuarios por rol, archivos y caso mínimo."""

from datetime import date
from decimal import Decimal
from io import BytesIO
from typing import Any

import pytest
from django.core.cache import cache
from django.core.files.uploadedfile import SimpleUploadedFile
from PIL import Image

from apps.catalogo.models import (
    Color,
    LineaLista,
    ListaMateriales,
    Material,
    TipoMaterial,
    Unidad,
    olvidar_colores,
)
from apps.cuentas.models import Rol
from apps.planificacion.models import Estacion, TiempoEstandar


@pytest.fixture(autouse=True)
def _aislado(settings: Any, tmp_path: Any) -> Any:
    """Archivos en una carpeta temporal y caché de colores limpio en cada prueba."""
    settings.MEDIA_ROOT = tmp_path / "media"
    cache.clear()
    olvidar_colores()
    yield
    cache.clear()
    olvidar_colores()


@pytest.fixture
def dueno(crear_usuario: Any, con_totp: Any) -> Any:
    return con_totp(crear_usuario(rol=Rol.DUENO))


@pytest.fixture
def sin_permiso(crear_usuario: Any, con_totp: Any) -> dict[str, Any]:
    """Usuarios usados en los casos de permisos del sitio."""
    return {
        "administracion": con_totp(crear_usuario(rol=Rol.ADMINISTRACION)),
        "finanzas": con_totp(crear_usuario(rol=Rol.FINANZAS)),
        "operario": crear_usuario(rol=Rol.OPERARIO),
        "cliente_empresa": crear_usuario(rol=Rol.CLIENTE_EMPRESA),
        "consumidor": crear_usuario(rol=Rol.CONSUMIDOR),
    }


@pytest.fixture
def cliente_dueno(client: Any, dueno: Any) -> Any:
    client.force_login(dueno)
    return client


def imagen_bytes(
    formato: str = "JPEG", tamano: tuple[int, int] = (800, 600), **opciones: Any
) -> bytes:
    salida = BytesIO()
    modo = "RGBA" if formato == "PNG" else "RGB"
    Image.new(modo, tamano, (120, 70, 30)).save(salida, format=formato, **opciones)
    return salida.getvalue()


def subida(nombre: str = "foto.jpg", contenido: bytes | None = None, tipo: str = "image/jpeg"):
    return SimpleUploadedFile(nombre, contenido if contenido is not None else imagen_bytes(), tipo)


@pytest.fixture
def programable(catalogo: dict[str, Any]) -> dict[str, Any]:
    """C4-L y C3-L con listas de materiales y tiempos en todas las estaciones (cumplen HU-62)."""
    corte = Estacion.objects.create(nombre="Corte", orden=1)
    costura = Estacion.objects.create(nombre="Costura", orden=2)
    cueros = {
        color: Material.objects.create(
            codigo=f"CUE-{color[:3].upper()}",
            nombre=f"Cuero {color}",
            tipo=TipoMaterial.CUERO,
            color=color,
            unidad=Unidad.PIEL,
            stock_fisico=Decimal(10),
        )
        for color in Color.values
    }
    for producto in catalogo.values():
        for estacion in (corte, costura):
            TiempoEstandar.objects.create(
                estacion=estacion,
                producto=producto,
                minutos_100u=Decimal(60),
                vigente_desde=date(2026, 1, 1),
            )
        for variante in producto.variantes.all():
            lista = ListaMateriales.objects.create(
                variante=variante, version=1, vigente_desde=date(2026, 1, 1)
            )
            LineaLista.objects.create(
                lista=lista, material=cueros[variante.color], cantidad=Decimal("0.04")
            )
    return {"productos": catalogo, "estaciones": [corte, costura]}
