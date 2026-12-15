"""Rutas de pedidos internos, bajo /pedidos/."""

from django.urls import path

from apps.facturacion import views as facturacion
from apps.flujo import views as flujo
from apps.indicadores.operacion import costo_real
from apps.tienda.views_conciliacion import conciliar_pago

from . import avisos, cambios, cobranza, postventa, views, views_despachos

app_name = "ventas"

urlpatterns = [
    path("", views.bandeja, name="bandeja"),
    path("nuevo/", views.nuevo, name="nuevo"),
    path("<int:numero>/", views.detalle, name="detalle"),
    path("<int:numero>/trazabilidad/", flujo.trazabilidad_pedido, name="trazabilidad"),
    path("<int:numero>/documentos/", facturacion.documentos, name="documentos"),
    path("<int:numero>/cambios/", cambios.cambios, name="cambios"),
    path("<int:numero>/avisos/", avisos.avisos, name="avisos"),
    path("<int:numero>/cobranza/", cobranza.cobranza, name="cobranza"),
    path("<int:numero>/costo-real/", costo_real, name="costo_real"),
    path("<int:numero>/despachos/<int:despacho_id>/guia/", facturacion.guia, name="guia"),
    path("<int:numero>/evaluar/", views.evaluar, name="evaluar"),
    path("<int:numero>/simular/", views.simular, name="simular"),
    path("<int:numero>/simular/aplicar/", views.aplicar_simulacion, name="aplicar_urgencia"),
    path("<int:numero>/alternativas/", views.alternativas, name="alternativas"),
    path("<int:numero>/propuesta/", views.decidir_propuesta, name="decidir_propuesta"),
    path("<int:numero>/conciliar-webpay/", conciliar_pago, name="conciliar_webpay"),
    path("<int:numero>/despachos/", views_despachos.despachos, name="despachos"),
    path("<int:numero>/despachos/<int:despacho_id>/reclamos/", postventa.reclamos, name="reclamos"),
    path("<int:numero>/despachos/<int:despacho_id>/courier/", postventa.courier, name="courier"),
    path(
        "<int:numero>/despachos/<int:despacho_id>/resolver/",
        views_despachos.resolver,
        name="resolver_despacho",
    ),
]
