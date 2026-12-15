"""Rutas de la administración de usuarios, bajo /usuarios/ (HU-54)."""

from django.urls import path

from . import views_usuarios as vistas

app_name = "usuarios"

urlpatterns = [
    path("", vistas.lista, name="lista"),
    path("nuevo/", vistas.nuevo, name="nuevo"),
    path("<int:pk>/", vistas.detalle, name="detalle"),
    path("<int:pk>/editar/", vistas.editar, name="editar"),
    path("<int:pk>/roles/", vistas.gestionar_rol, name="gestionar_rol"),
    path("<int:pk>/desactivar/", vistas.desactivar, name="desactivar"),
    path("<int:pk>/activar/", vistas.activar, name="activar"),
    path("<int:pk>/sesiones/", vistas.revocar, name="revocar"),
]
