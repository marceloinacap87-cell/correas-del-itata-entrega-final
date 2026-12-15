"""Rutas del flujo integrado entre secciones, trabajos y documentos operativos."""

from django.urls import path

from . import views, views_documentos, views_trabajos

app_name = "flujo"

urlpatterns = [
    path("por-atender/", views.bandeja_por_atender, name="por_atender"),
    path("flujo/", views.tablero_flujo, name="tablero"),
    path("trabajos/", views_trabajos.lista_trabajos, name="trabajos"),
    path("trabajos/<int:numero>/", views_trabajos.ficha_trabajo, name="trabajo_detalle"),
    path(
        "trabajos/<int:numero>/ficha-trabajo/",
        views_documentos.doc_ficha_trabajo,
        name="doc_ficha_trabajo",
    ),
    path(
        "trabajos/<int:numero>/boleta-operativa/",
        views_documentos.doc_boleta_operativa,
        name="doc_boleta_operativa",
    ),
    path(
        "trabajos/<int:numero>/despachos/<int:despacho_id>/envio/",
        views_documentos.doc_datos_envio,
        name="doc_datos_envio",
    ),
]
