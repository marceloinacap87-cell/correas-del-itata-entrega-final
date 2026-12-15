"""Consulta privada y decisiones explícitas de abastecimiento (HU-82)."""

from typing import cast
from uuid import uuid4

from django import forms
from django.contrib import messages
from django.contrib.auth.decorators import login_required, permission_required
from django.core.exceptions import ValidationError
from django.http import Http404, HttpRequest, HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_http_methods, require_POST

from apps.cuentas.models import Usuario
from apps.inventario.revisiones import evaluados_para_bodega

from .disponibilidad import aplicar_alternativa, calcular_disponibilidad, guardar_evaluacion
from .models import EvaluacionAbastecimiento, ProveedorMaterial


class GuardarForm(forms.Form):
    clave = forms.UUIDField(widget=forms.HiddenInput, initial=uuid4)


class AplicarForm(forms.Form):
    oferta = forms.IntegerField(min_value=1, widget=forms.HiddenInput)
    motivo = forms.CharField(max_length=200, label="Motivo de la compra")


@login_required
@permission_required("compras.tramitar_orden", raise_exception=True)
@never_cache
@require_http_methods(["GET", "POST"])
def disponibilidad(request: HttpRequest) -> HttpResponse:
    formulario = GuardarForm(request.POST if request.method == "POST" else None)
    if request.method == "POST" and formulario.is_valid():
        try:
            evaluacion = guardar_evaluacion(
                usuario=cast(Usuario, request.user), clave=formulario.cleaned_data["clave"]
            )
        except ValidationError as error:
            formulario.add_error(None, error)
        else:
            return redirect("evaluacion_abastecimiento", evaluacion_id=evaluacion.pk)
    return render(
        request,
        "compras/disponibilidad.html",
        {
            "datos": calcular_disponibilidad(usuario=cast(Usuario, request.user)),
            "formulario": formulario,
            "pedidos_evaluados_bodega": evaluados_para_bodega(),
            "historial": EvaluacionAbastecimiento.objects.select_related("usuario").order_by("-pk")[
                :15
            ],
        },
    )


@login_required
@permission_required("compras.tramitar_orden", raise_exception=True)
@never_cache
def detalle(request: HttpRequest, evaluacion_id: int) -> HttpResponse:
    evaluacion = get_object_or_404(
        EvaluacionAbastecimiento.objects.select_related("usuario"), pk=evaluacion_id
    )
    return render(
        request,
        "compras/disponibilidad.html",
        {
            "datos": evaluacion.datos,
            "evaluacion": evaluacion,
            "aplicaciones": evaluacion.aplicaciones.select_related("orden", "oferta"),
        },
    )


@login_required
@permission_required("compras.aprobar_orden", raise_exception=True)
@never_cache
@require_POST
def aplicar(request: HttpRequest, evaluacion_id: int) -> HttpResponse:
    formulario = AplicarForm(request.POST)
    if formulario.is_valid():
        try:
            resultado = aplicar_alternativa(
                usuario=cast(Usuario, request.user),
                evaluacion_id=evaluacion_id,
                oferta_id=formulario.cleaned_data["oferta"],
                motivo=formulario.cleaned_data["motivo"],
            )
        except (EvaluacionAbastecimiento.DoesNotExist, ProveedorMaterial.DoesNotExist) as error:
            raise Http404 from error
        except ValidationError as error:
            messages.error(request, " ".join(error.messages))
        else:
            messages.success(
                request,
                f"Orden de compra {resultado.orden_id} aprobada. "
                "Aún debe emitirse y recibirse; no cambió el stock.",
            )
            return redirect("ordenes_compra")
    else:
        messages.error(
            request, "Selecciona una alternativa válida e indica el motivo de la compra."
        )
    return redirect("evaluacion_abastecimiento", evaluacion_id=evaluacion_id)
