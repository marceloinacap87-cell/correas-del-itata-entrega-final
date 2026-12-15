"""Rutas del portal del cliente empresa, bajo /portal/."""

from django.urls import path

from apps.facturacion.views_impresion import factura_cliente

from . import views

app_name = "portal"

urlpatterns = [
    path("solicitar/", views.solicitar, name="solicitar"),
    path("precios/", views.precios, name="precios"),
    path("carro/agregar/", views.carro_agregar, name="carro_agregar"),
    path("carro/actualizar/", views.carro_actualizar, name="carro_actualizar"),
    path("carro/<int:variante_id>/quitar/", views.carro_quitar, name="carro_quitar"),
    path("facturas/", views.facturas, name="facturas"),
    path("facturas/<int:pk>/", factura_cliente, name="factura"),
    path("pedidos/", views.mis_pedidos, name="mis_pedidos"),
    path("solicitudes/<int:numero>/", views.solicitud, name="solicitud"),
]
