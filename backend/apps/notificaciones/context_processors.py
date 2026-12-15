from typing import Any

from django.http import HttpRequest

from apps.sitio.menu import es_trabajador


def centro(request: HttpRequest) -> dict[str, Any]:
    if not es_trabajador(request.user):
        return {}
    # El contador se obtiene por su endpoint: cero consultas nuevas en páginas de negocio.
    return {
        "notificaciones_no_leidas": "…",
        "notificaciones_urgentes": None,
        "notificaciones_intervalo": 30,
    }
