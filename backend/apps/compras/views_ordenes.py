"""Pantallas internas de órdenes y recepciones."""

from typing import cast
from uuid import uuid4

from django import forms
from django.contrib import messages
from django.contrib.auth.decorators import login_required, permission_required
from django.core.exceptions import ValidationError
from django.core.paginator import Paginator
from django.http import Http404, HttpRequest, HttpResponse
from django.shortcuts import redirect, render
from django.views.decorators.http import require_POST

from apps.cuentas.models import Usuario

from .cuentas import confirmar_deuda as guardar_deuda
from .models import (
    AlertaAbastecimiento,
    LineaCompra,
    MezclaColores,
    OrdenCompra,
    Proveedor,
    ProveedorMaterial,
)
from .ordenes import aprobar_orden, emitir_orden, recibir_linea
from .ordenes import configurar_mezcla as guardar_mezcla


class OrdenForm(forms.Form):
    oferta = forms.ModelChoiceField(
        queryset=ProveedorMaterial.objects.select_related("material", "proveedor").order_by(
            "material__codigo", "es_respaldo", "proveedor__nombre"
        ),
        label="Material y proveedor",
    )
    cantidad = forms.DecimalField(max_digits=12, decimal_places=2, min_value=0)
    fecha = forms.DateField(
        label="Llegada estimada", widget=forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d")
    )
    clave = forms.UUIDField(widget=forms.HiddenInput, initial=uuid4)


class RecepcionForm(forms.Form):
    aceptada = forms.DecimalField(max_digits=12, decimal_places=2, min_value=0)
    rechazada = forms.DecimalField(max_digits=12, decimal_places=2, min_value=0)
    motivo = forms.CharField(max_length=200, required=False)
    clave = forms.UUIDField()


class MezclaForm(forms.Form):
    negro = forms.IntegerField(label="Negro (%)", min_value=0, max_value=100)
    cafe = forms.IntegerField(label="Café (%)", min_value=0, max_value=100)
    miel = forms.IntegerField(label="Miel (%)", min_value=0, max_value=100)

    def clean(self):
        datos = super().clean()
        if datos and len(datos) == 3 and sum(datos.values()) != 100:
            raise ValidationError("Los porcentajes deben sumar 100.")
        return datos


class DeudaForm(forms.Form):
    proveedor = forms.ModelChoiceField(
        queryset=Proveedor.objects.filter(cupo_credito__isnull=False)
    )
    deuda = forms.DecimalField(label="Deuda vigente", max_digits=12, decimal_places=2, min_value=0)
    motivo = forms.CharField(max_length=145)


@login_required
@permission_required("compras.tramitar_orden", raise_exception=True)
def ordenes(request: HttpRequest) -> HttpResponse:
    datos_propuesta = request.GET.copy()
    datos_propuesta["clave"] = str(uuid4())
    propuesta = OrdenForm(datos_propuesta)
    formulario = OrdenForm(initial=propuesta.cleaned_data) if propuesta.is_valid() else OrdenForm()
    ordenes = (
        OrdenCompra.objects.select_related("proveedor")
        .prefetch_related("lineas__material", "lineas__recepciones")
        .order_by("-pk")
    )
    pagina = Paginator(ordenes, 15).get_page(request.GET.get("pagina"))
    filas = [(orden, [(linea, uuid4()) for linea in orden.lineas.all()]) for orden in pagina]
    mezcla = MezclaColores.objects.values("negro", "cafe", "miel").filter(pk=1).first()
    return render(
        request,
        "compras/ordenes.html",
        {
            "formulario": formulario,
            "filas": filas,
            "pagina": pagina,
            "mezcla": mezcla,
            "formulario_mezcla": MezclaForm(initial=dict(mezcla) if mezcla else None),
            "formulario_deuda": DeudaForm(),
            "alertas": AlertaAbastecimiento.objects.filter(cerrada_en__isnull=True)
            .select_related("material")
            .order_by("fecha_quiebre", "material__codigo"),
        },
    )


@login_required
@permission_required("compras.aprobar_orden", raise_exception=True)
@require_POST
def configurar_mezcla(request: HttpRequest) -> HttpResponse:
    formulario = MezclaForm(request.POST)
    if not formulario.is_valid():
        messages.error(request, "Revisa los tres porcentajes. Deben sumar 100.")
        return redirect("ordenes_compra")
    guardar_mezcla(cast(Usuario, request.user), formulario.cleaned_data)
    messages.success(request, "Mezcla guardada. Se usará en el próximo cálculo diario de alertas.")
    return redirect("ordenes_compra")


@login_required
@permission_required("compras.aprobar_orden", raise_exception=True)
@require_POST
def confirmar_deuda(request: HttpRequest) -> HttpResponse:
    formulario = DeudaForm(request.POST)
    if not formulario.is_valid():
        messages.error(request, "Revisa el proveedor, el saldo y el motivo.")
        return redirect("ordenes_compra")
    datos = formulario.cleaned_data
    try:
        guardar_deuda(
            cast(Usuario, request.user), datos["proveedor"].pk, datos["deuda"], datos["motivo"]
        )
    except Proveedor.DoesNotExist as error:
        raise Http404 from error
    messages.success(request, "Deuda vigente confirmada.")
    return redirect("ordenes_compra")


@login_required
@permission_required("compras.aprobar_orden", raise_exception=True)
@require_POST
def aprobar(request: HttpRequest) -> HttpResponse:
    formulario = OrdenForm(request.POST)
    if not formulario.is_valid():
        messages.error(request, "Revisa el proveedor, la cantidad y la fecha de llegada.")
    else:
        datos = formulario.cleaned_data
        try:
            orden = aprobar_orden(
                usuario=cast(Usuario, request.user),
                oferta_id=datos["oferta"].pk,
                cantidad=datos["cantidad"],
                fecha=datos["fecha"],
                clave=datos["clave"],
            )
        except ProveedorMaterial.DoesNotExist as error:
            raise Http404 from error
        except ValidationError as error:
            messages.error(request, " ".join(error.messages))
        else:
            messages.success(request, f"Orden de compra N° {orden.pk} aprobada.")
    return redirect("ordenes_compra")


@login_required
@permission_required("compras.tramitar_orden", raise_exception=True)
@require_POST
def emitir(request: HttpRequest, orden_id: int) -> HttpResponse:
    try:
        emitir_orden(usuario=cast(Usuario, request.user), orden_id=orden_id)
    except OrdenCompra.DoesNotExist as error:
        raise Http404 from error
    messages.success(request, "Se registró la emisión interna de la orden.")
    return redirect("ordenes_compra")


@login_required
@permission_required("compras.tramitar_orden", raise_exception=True)
@require_POST
def recibir(request: HttpRequest, linea_id: int) -> HttpResponse:
    formulario = RecepcionForm(request.POST)
    if not formulario.is_valid():
        messages.error(request, "Revisa las cantidades aceptadas y rechazadas.")
    else:
        try:
            recibir_linea(
                usuario=cast(Usuario, request.user), linea_id=linea_id, **formulario.cleaned_data
            )
        except LineaCompra.DoesNotExist as error:
            raise Http404 from error
        except ValidationError as error:
            messages.error(request, " ".join(error.messages))
        else:
            messages.success(request, "Recepción registrada.")
    return redirect("ordenes_compra")
