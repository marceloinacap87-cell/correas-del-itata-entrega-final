"""Rutas de la carga inicial de datos, bajo /cargas/ (HU-13)."""

from django.urls import path

from . import views

app_name = "cargas"

urlpatterns = [
    path("", views.inicio, name="inicio"),
    path("confirmar/", views.confirmar, name="confirmar"),
    path("plantilla/<str:tipo>/", views.plantilla, name="plantilla"),
]
