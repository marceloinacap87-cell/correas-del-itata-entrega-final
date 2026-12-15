from django.urls import path

from . import retazos, sincronizacion, views, views_corte, views_taller

app_name = "produccion"

urlpatterns = [
    path("", views.bandeja, name="bandeja"),
    path("conflictos/", sincronizacion.conflictos, name="conflictos"),
    path("taller/", views_taller.escanear, name="escanear"),
    path("taller/<uuid:codigo>/", views_taller.taller_lote, name="taller_lote"),
    path("taller/<uuid:codigo>/corte/", views_corte.corte_taller, name="corte_taller"),
    path("taller/<uuid:codigo>/retazos/", retazos.retazos, name="retazos"),
    path("orden/<int:numero>/", views.detalle, name="detalle"),
    path("orden/<int:numero>/corte/", views_corte.corte_orden, name="corte"),
    path("orden/<int:numero>/lote/<int:posicion>/etiqueta/", views.etiqueta, name="etiqueta"),
    path(
        "orden/<int:numero>/lote/<int:posicion>/historial/",
        views.historial_lote,
        name="historial_lote",
    ),
    path("pedido/<int:numero_pedido>/", views.preparar, name="preparar"),
]
