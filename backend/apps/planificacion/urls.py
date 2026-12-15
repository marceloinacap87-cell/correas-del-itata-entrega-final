from django.urls import path

from . import seguimiento, views

app_name = "planificacion"

urlpatterns = [
    path("", views.configurar, name="configurar"),
    path("gantt/", seguimiento.gantt, name="gantt"),
    path("recalibracion/", seguimiento.recalibracion, name="recalibracion"),
    path("estaciones/<int:estacion_id>/", views.configurar, name="estacion"),
    path("calendario/<int:excepcion_id>/quitar/", views.quitar_excepcion, name="quitar_excepcion"),
]
