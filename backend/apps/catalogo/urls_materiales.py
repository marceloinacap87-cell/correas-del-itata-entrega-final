"""Rutas de materiales y listas de materiales, bajo /materiales/ (HU-08)."""

from django.urls import path

from . import views_materiales as vistas

app_name = "materiales"

urlpatterns = [
    path("", vistas.lista, name="lista"),
    path("variantes/<int:pk>/", vistas.variante, name="variante"),
    path("variantes/<int:pk>/nueva/", vistas.nueva_version, name="nueva_version"),
]
