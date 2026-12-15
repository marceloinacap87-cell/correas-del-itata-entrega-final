"""La preparación de demo nunca debe cargar datos en la base habitual."""

from unittest.mock import patch

import pytest
from django.core.management import call_command
from django.core.management.base import CommandError


@pytest.mark.parametrize("marca", [False, True])
def test_preparar_demo_rechaza_cualquier_otra_base(settings, marca):
    settings.ES_DEMO_LOCAL = marca
    with (
        patch("apps.sitio.management.commands.preparar_demo.call_command") as cargar,
        pytest.raises(CommandError, match="base separada"),
    ):
        call_command("preparar_demo")
    cargar.assert_not_called()


def test_contexto_identifica_demostracion_sin_consultar_base(settings):
    from django.test import RequestFactory

    from apps.sitio.context_processors import sitio

    settings.ES_DEMO_LOCAL = True
    assert sitio(RequestFactory().get("/"))["demo_local"] is True
    settings.ES_DEMO_LOCAL = False
    assert sitio(RequestFactory().get("/"))["demo_local"] is False
