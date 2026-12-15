from django.urls import path

from . import views

app_name = "notificaciones"
urlpatterns = [
    path("", views.centro, name="centro"),
    path("resumen/", views.resumen, name="resumen"),
    path("configurar/", views.configurar, name="configurar"),
    path("<int:pk>/", views.detalle, name="detalle"),
    path("<int:pk>/accion/", views.accion, name="accion"),
]
