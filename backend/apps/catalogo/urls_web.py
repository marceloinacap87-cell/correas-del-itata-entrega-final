"""Rutas del catálogo web del dueño, bajo /catalogo-web/ (HU-61 a HU-64)."""

from django.urls import path

from . import views_web

app_name = "catalogo_web"

urlpatterns = [
    path("", views_web.lista, name="lista"),
    path("productos/nuevo/", views_web.producto, name="producto_nuevo"),
    path("productos/<int:pk>/", views_web.producto, name="producto"),
    path("productos/<int:pk>/publicar/", views_web.publicar, name="publicar"),
    path("productos/<int:pk>/fotos/", views_web.subir_foto, name="subir_foto"),
    path("fotos/<int:pk>/", views_web.foto, name="foto"),
    path("productos/<int:pk>/variantes/", views_web.variante_nueva, name="variante_nueva"),
    path("variantes/<int:pk>/", views_web.variante, name="variante"),
    path("categorias/", views_web.categorias, name="categorias"),
    path("categorias/<int:pk>/", views_web.categorias, name="categoria"),
    path("colores/", views_web.colores, name="colores"),
    path("colores/<int:pk>/", views_web.colores, name="color"),
]
