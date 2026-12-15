from django.urls import path

from . import views

app_name = "bi"

urlpatterns = [
    path("", views.panel_bi, name="panel"),
    path("actualizar/", views.actualizar_bi, name="actualizar"),
]
