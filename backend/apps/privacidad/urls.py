from django.urls import path

from . import views

app_name = "privacidad"
urlpatterns = [
    path("mi-cuenta/privacidad/", views.centro, name="centro"),
    path("mi-cuenta/privacidad/exportar/", views.exportar, name="exportar"),
    path("mi-cuenta/privacidad/descargar/<uuid:identificador>/", views.descargar, name="descargar"),
    path("mi-cuenta/privacidad/accion/<str:tipo>/", views.accion, name="accion"),
    path("privacidad/version/<str:version>/", views.politica, name="version"),
    path("gestion-privacidad/", views.gestion, name="gestion"),
    path("gestion-privacidad/<uuid:referencia>/", views.atender, name="atender"),
]
