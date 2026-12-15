from decimal import Decimal

from django import forms
from django.contrib.auth.decorators import login_required, permission_required
from django.http import HttpRequest, HttpResponse
from django.shortcuts import render
from django.utils import timezone
from django.views.decorators.http import require_safe

from apps.catalogo.models import Color
from motores.proyeccion import proyectar_demanda

from .abastecimiento import CAPACIDAD_PIELES, simular_reordenes
from .models import DemandaHistorica
from .proyecciones import MEZCLA_CASO, capacidad_excedida, materiales_por_correa


class TemporadaForm(forms.Form):
    color = forms.ChoiceField(choices=Color.choices, initial=Color.NEGRO)
    demanda = forms.IntegerField(
        label="Demanda alternativa (% de la base)", min_value=1, max_value=300, initial=120
    )
    bodega = forms.DecimalField(
        label="Capacidad alternativa de bodega (pieles)",
        min_value=0,
        max_value=500,
        max_digits=5,
        decimal_places=2,
        initial=CAPACIDAD_PIELES,
    )
    credito = forms.DecimalField(
        label="Máximo alternativo de crédito por proveedor",
        min_value=0,
        max_digits=12,
        decimal_places=0,
        required=False,
    )


@login_required
@permission_required("compras.aprobar_orden", raise_exception=True)
@require_safe
def temporada(request: HttpRequest) -> HttpResponse:
    formulario = TemporadaForm(request.GET or None)
    escenarios = []
    if formulario.is_valid():
        datos = formulario.cleaned_data
        historial = dict(DemandaHistorica.objects.values_list("periodo", "correas"))
        try:
            base = proyectar_demanda(historial, meses=6).mensual
            coeficientes = materiales_por_correa(MEZCLA_CASO, datos["color"])
            alternativa = {
                mes: cantidad * Decimal(datos["demanda"]) / 100 for mes, cantidad in base.items()
            }
            for nombre, demanda, bodega, credito in (
                ("Base", base, CAPACIDAD_PIELES, None),
                ("Alternativa", alternativa, datos["bodega"], datos["credito"]),
            ):
                escenarios.append(
                    {
                        "nombre": nombre,
                        "demanda": demanda.items(),
                        "capacidad": capacidad_excedida(demanda, MEZCLA_CASO),
                        "compras": simular_reordenes(
                            timezone.localdate(),
                            demanda,
                            coeficientes,
                            incluir_sin_riesgo=True,
                            capacidad_pieles=bodega,
                            limite_credito=credito,
                        ),
                    }
                )
        except ValueError as error:
            formulario.add_error(None, str(error))
    return render(
        request, "compras/temporada.html", {"formulario": formulario, "escenarios": escenarios}
    )
