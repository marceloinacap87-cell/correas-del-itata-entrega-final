"""Consulta interna de proyección de demanda (HU-19)."""

from decimal import ROUND_HALF_UP, Decimal
from typing import Any

from django import forms
from django.contrib.auth.decorators import login_required, permission_required
from django.http import HttpRequest, HttpResponse
from django.shortcuts import render
from django.utils import timezone

from apps.catalogo.models import Color, Material
from motores.proyeccion import proyectar_demanda

from .abastecimiento import simular_reordenes
from .models import DemandaHistorica
from .proyecciones import MEZCLA_CASO, PESO_TOTAL, capacidad_excedida, materiales_por_correa


class ProyeccionForm(forms.Form):
    meses = forms.TypedChoiceField(
        choices=[(3, "3 meses"), (6, "6 meses"), (12, "12 meses")],
        coerce=int,
        initial=3,
        label="Horizonte",
    )
    producto = forms.ChoiceField(
        choices=[("", "Todos"), *((codigo, codigo) for codigo in MEZCLA_CASO)],
        required=False,
    )
    color = forms.ChoiceField(
        choices=[("", "Sin escenario de materiales"), *Color.choices],
        required=False,
        label="Color del escenario de materiales",
    )


@login_required
@permission_required("compras.tramitar_orden", raise_exception=True)
def proyeccion(request: HttpRequest) -> HttpResponse:
    formulario = ProyeccionForm(request.GET or None)
    contexto: dict[str, Any] = {"formulario": formulario}
    if not formulario.is_bound or formulario.is_valid():
        datos = formulario.cleaned_data if formulario.is_bound else formulario.initial
        meses = datos.get("meses", 3)
        producto = datos.get("producto", "")
        color = datos.get("color", "")
        historial = dict(DemandaHistorica.objects.values_list("periodo", "correas"))
        try:
            resultado = proyectar_demanda(historial, meses=meses)
        except ValueError as error:
            contexto["error"] = str(error)
        else:
            mezcla = {producto: MEZCLA_CASO[producto]} if producto else MEZCLA_CASO
            peso = Decimal(sum(mezcla.values())) / PESO_TOTAL
            capacidad = capacidad_excedida(resultado.mensual, mezcla)
            contexto.update(
                {
                    "resultado": resultado,
                    "producto": producto,
                    "ultimo_mes": max(historial),
                    "capacidad": capacidad is not None,
                    "color": Color(color).label if color else "",
                    "filas": [
                        (
                            periodo,
                            (cantidad * peso).quantize(Decimal(1), rounding=ROUND_HALF_UP),
                            capacidad[periodo] if capacidad is not None else None,
                        )
                        for periodo, cantidad in resultado.mensual.items()
                    ],
                }
            )
            if color:
                try:
                    coeficientes = materiales_por_correa(mezcla, color)
                except ValueError as error:
                    contexto["error_materiales"] = str(error)
                else:
                    topes = dict(
                        Material.objects.filter(
                            codigo__in=coeficientes, tope_mensual__isnull=False
                        ).values_list("codigo", "tope_mensual")
                    )
                    contexto["materiales"] = [
                        (
                            periodo,
                            [
                                (codigo, cantidad * factor, topes.get(codigo))
                                for codigo, factor in sorted(coeficientes.items())
                            ],
                        )
                        for periodo, cantidad in resultado.mensual.items()
                    ]
                    contexto["simulaciones"] = simular_reordenes(
                        timezone.localdate(), resultado.mensual, coeficientes
                    )
    return render(request, "compras/proyeccion.html", contexto)
