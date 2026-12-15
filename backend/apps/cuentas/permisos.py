"""Ayudas de permisos para las vistas."""

from django.core.exceptions import PermissionDenied
from django.http import HttpRequest


def exigir_permiso(request: HttpRequest, permiso: str) -> None:
    """Responde 403 si el usuario no tiene el permiso."""
    if not request.user.has_perm(permiso):
        raise PermissionDenied
