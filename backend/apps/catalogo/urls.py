"""Rutas de la gestión de precios, bajo /precios/."""

from django.urls import path

from . import views

app_name = "catalogo"

urlpatterns = [
    path("", views.precios, name="precios"),
    path("nuevo/", views.nuevo, name="nuevo"),
    path("<int:pk>/anular/", views.anular, name="anular"),
]
