from django.urls import path

from .views import tienda
from .views_pago import checkout, confirmacion_flow, retorno, retorno_flow, simular

app_name = "tienda"

urlpatterns = [
    path("", tienda, name="inicio"),
    path("checkout/", checkout, name="checkout"),
    path("pago/retorno", retorno, name="retorno"),
    path("pago/flow/retorno", retorno_flow, name="retorno_flow"),
    path("pago/flow/confirmacion", confirmacion_flow, name="confirmacion_flow"),
    path("pago/simular/", simular, name="simular"),
]
