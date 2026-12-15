"""Rutas del sitio y sus archivos subidos para el servidor local de defensa."""

from django.conf import settings
from django.urls import re_path
from django.views.static import serve

from .urls import urlpatterns as rutas_sitio

urlpatterns = [
    *rutas_sitio,
    re_path(r"^media/(?P<path>.+)$", serve, {"document_root": settings.MEDIA_ROOT}),
]
