"""Preámbulo común de las API JSON internas: sesión, permiso y errores de validación."""

from collections.abc import Callable
from functools import wraps
from typing import Concatenate, ParamSpec

from django.core.exceptions import ValidationError
from django.http import HttpRequest, JsonResponse

P = ParamSpec("P")
Vista = Callable[Concatenate[HttpRequest, P], JsonResponse]

SESION_TERMINADA = "Tu sesión terminó. Vuelve a ingresar."


def api_con_permiso(permiso: str, mensaje_403: str) -> Callable[[Vista[P]], Vista[P]]:
    """401 sin sesión y 403 sin el permiso global, ambos con cuerpo {"detalle": ...}.

    Va debajo de `never_cache` y de `require_*` para que esas respuestas conserven sus cabeceras.
    """

    def decorador(vista: Vista[P]) -> Vista[P]:
        @wraps(vista)
        def envoltura(request: HttpRequest, *args: P.args, **kwargs: P.kwargs) -> JsonResponse:
            usuario = request.user
            if not usuario.is_authenticated:
                return JsonResponse({"detalle": SESION_TERMINADA}, status=401)
            if not usuario.has_perm(permiso):
                return JsonResponse({"detalle": mensaje_403}, status=403)
            return vista(request, *args, **kwargs)

        return envoltura

    return decorador


def error_json(error: ValidationError, status: int = 422) -> JsonResponse:
    """Mensajes de una ValidationError unidos por espacios, como {"detalle": ...}."""
    return JsonResponse({"detalle": " ".join(error.messages)}, status=status)
