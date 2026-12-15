"""Migración 0002 del sitio: cambia el contacto anterior por el que entregó el cliente."""

from importlib import import_module

import pytest
from django.apps import apps

from apps.sitio.models import ConfiguracionSitio

migracion = import_module("apps.sitio.migrations.0002_contacto_actualizado")

pytestmark = pytest.mark.django_db


def _guardar(**campos: str) -> ConfiguracionSitio:
    configuracion = ConfiguracionSitio.vigente()
    for campo, valor in campos.items():
        setattr(configuracion, campo, valor)
    configuracion.save()
    return configuracion


def test_reemplaza_el_contacto_anterior_y_se_revierte():
    configuracion = _guardar(
        whatsapp="+56964020658", telefono="+56964020658", instagram="talabarteriachillan"
    )
    migracion.actualizar(apps, None)
    configuracion.refresh_from_db()
    assert configuracion.whatsapp == configuracion.telefono == "+56989574974"
    assert configuracion.instagram == "talabarteria_chillan"

    migracion.revertir(apps, None)
    configuracion.refresh_from_db()
    assert configuracion.whatsapp == configuracion.telefono == "+56964020658"
    assert configuracion.instagram == "talabarteriachillan"


def test_respeta_lo_que_el_dueno_ya_cambio():
    configuracion = _guardar(
        whatsapp="+56911111111", telefono="+56964020658", instagram="otra_cuenta"
    )
    migracion.actualizar(apps, None)
    configuracion.refresh_from_db()
    assert configuracion.whatsapp == "+56911111111"
    assert configuracion.telefono == "+56989574974"
    assert configuracion.instagram == "otra_cuenta"
