"""Pantallas privadas y exportación de los mismos datos filtrados que el tablero."""

import csv
from typing import cast
from uuid import uuid4

from django import forms
from django.contrib import messages
from django.contrib.auth.decorators import login_required, permission_required
from django.core.exceptions import ValidationError
from django.http import HttpRequest, HttpResponse
from django.shortcuts import redirect, render
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_GET, require_POST

from apps.catalogo.models import Color, Material, Producto
from apps.cuentas.models import Usuario
from motores.proyeccion import desplazar_mes

from .analitica import tablero
from .dashboard import resumen as resumen_dashboard
from .historicos import calidad, hechos, normalizar, registrar_ventana, revisar
from .models import RevisionHistorico, VentanaSinStock
from .views_predictivo import campo_mes


class FiltrosForm(forms.Form):
    desde = campo_mes("Desde")
    hasta = campo_mes("Hasta")
    producto = forms.ModelChoiceField(
        queryset=Producto.objects.order_by("codigo"),
        required=False,
        empty_label="Todos los productos",
    )
    color = forms.ChoiceField(choices=[("", "Todos los colores"), *Color.choices], required=False)

    def clean(self):
        datos = super().clean()
        if datos and "desde" in datos and "hasta" in datos:
            desde, hasta = datos["desde"], datos["hasta"]
            meses = (hasta.year - desde.year) * 12 + hasta.month - desde.month + 1
            if not 1 <= meses <= 36 or hasta > timezone.localdate().replace(day=1):
                raise ValidationError("Selecciona entre 1 y 36 meses, sin períodos futuros.")
        return datos


class RevisionForm(forms.Form):
    periodo = forms.DateField(
        input_formats=["%Y-%m"], widget=forms.DateInput(attrs={"type": "month"}, format="%Y-%m")
    )
    area = forms.ChoiceField(choices=RevisionHistorico.Area.choices)
    estado = forms.ChoiceField(choices=RevisionHistorico.Estado.choices)
    fuente = forms.CharField(max_length=200, label="Fuente o evidencia revisada")
    motivo = forms.CharField(max_length=200)
    disponibilidad_revisada = forms.BooleanField(
        required=False, label="Se revisó la disponibilidad histórica de materiales en el mes"
    )
    clave = forms.UUIDField(widget=forms.HiddenInput, initial=uuid4)


class VentanaForm(forms.Form):
    material = forms.ModelChoiceField(queryset=Material.objects.order_by("codigo"))
    inicio = forms.DateField(widget=forms.DateInput(attrs={"type": "date"}))
    fin = forms.DateField(widget=forms.DateInput(attrs={"type": "date"}))
    fuente = forms.CharField(max_length=200)
    motivo = forms.CharField(max_length=200)
    clave = forms.UUIDField(widget=forms.HiddenInput, initial=uuid4)


def filtros(datos) -> FiltrosForm:
    hoy = timezone.localdate().replace(day=1)
    valores = {
        "desde": desplazar_mes(hoy, -24).strftime("%Y-%m"),
        "hasta": desplazar_mes(hoy, -1).strftime("%Y-%m"),
        **datos.dict(),
    }
    return FiltrosForm(valores)


@login_required
@permission_required("cuentas.ver_bitacora", raise_exception=True)
@never_cache
@require_GET
def analisis(request: HttpRequest) -> HttpResponse:
    formulario = filtros(request.GET)
    resumen = resumen_dashboard(cast(Usuario, request.user))
    contexto = {
        "formulario": formulario,
        "dashboard": resumen,
        "graficos_dashboard": {
            "anual": resumen["anual"],
            "tendencia": resumen["tendencia"],
            "otif": resumen["otif"],
        },
    }
    if formulario.is_valid():
        datos = formulario.cleaned_data
        contexto["datos"] = normalizar(
            tablero(
                usuario=cast(Usuario, request.user),
                desde=datos["desde"],
                hasta=datos["hasta"],
                producto=datos["producto"].pk if datos["producto"] else None,
                color=datos["color"],
            )
        )
    return render(
        request, "indicadores/analisis.html", contexto, status=200 if formulario.is_valid() else 400
    )


@login_required
@permission_required("cuentas.ver_bitacora", raise_exception=True)
@never_cache
@require_GET
def exportar(request: HttpRequest) -> HttpResponse:
    formulario = filtros(request.GET)
    if not formulario.is_valid():
        return HttpResponse("Filtros inválidos.", status=400)
    d = formulario.cleaned_data
    datos = tablero(
        usuario=cast(Usuario, request.user),
        desde=d["desde"],
        hasta=d["hasta"],
        producto=d["producto"].pk if d["producto"] else None,
        color=d["color"],
    )
    entrenamiento = request.GET.get("uso") == "entrenamiento"
    filas = [p for p in datos["ventas"] if not entrenamiento or p["preparado"]]
    if entrenamiento and (datos["demo"] or not filas):
        return HttpResponse(
            "Sin meses reales preparados. La demo nunca se exporta como entrenamiento real.",
            status=409,
        )
    respuesta = HttpResponse(content_type="text/csv; charset=utf-8")
    respuesta["Content-Disposition"] = 'attachment; filename="historico_mensual.csv"'
    respuesta.write("\ufeff")
    escritor = csv.writer(respuesta)
    escritor.writerow(
        [
            "mes",
            "producto_id",
            "color",
            "entregadas_unidades",
            "devueltas_unidades",
            "valor_neto_entregado_clp",
            "valor_neto_devuelto_clp",
            "estado",
            "sintetico",
            "preparado",
            "corte",
            "revision_ventas",
            "huella_ventas",
            "disponibilidad_revisada",
            "intervalos_sin_stock_declarados",
            "origen",
        ]
    )
    for fila in filas:
        calidad_mes = next(c for c in datos["calidad"] if c["mes"] == fila["mes"])
        escritor.writerow(
            [
                fila["mes"],
                datos["producto"] or "todos",
                datos["color"] or "todos",
                fila["entregadas"] if fila["entregadas"] is not None else "",
                fila["devueltas"] if fila["devueltas"] is not None else "",
                str(fila["neto_entregado"]) if fila["entregadas"] is not None else "",
                str(fila["neto_devuelto"]) if fila["devueltas"] is not None else "",
                fila["estado"],
                datos["demo"],
                fila["preparado"],
                datos["corte"],
                calidad_mes["areas"][0]["revision"] or "",
                calidad_mes["areas"][0]["huella"],
                calidad_mes["areas"][0]["disponibilidad"],
                calidad_mes["ventanas_declaradas"],
                "Despachos entregados y devoluciones aceptadas",
            ]
        )
    return respuesta


@login_required
@permission_required("cuentas.ver_bitacora", raise_exception=True)
@never_cache
def centro_calidad(request: HttpRequest) -> HttpResponse:
    formulario = filtros(request.GET)
    if not formulario.is_valid():
        return HttpResponse("Filtros inválidos.", status=400)
    desde, hasta = formulario.cleaned_data["desde"], formulario.cleaned_data["hasta"]
    return render(
        request,
        "indicadores/calidad.html",
        {
            "filtros": formulario,
            "filas": calidad(hechos(desde, hasta), desde, hasta),
            "revision_form": RevisionForm(auto_id="revision_%s"),
            "ventana_form": VentanaForm(auto_id="ventana_%s"),
            "revisiones": RevisionHistorico.objects.select_related("usuario").order_by("-pk")[:20],
            "ventanas": VentanaSinStock.objects.select_related("material")
            .filter(inicio__lt=desplazar_mes(hasta, 1), fin__gte=desde)
            .order_by("-inicio"),
        },
    )


@login_required
@permission_required("cuentas.ver_bitacora", raise_exception=True)
@never_cache
@require_POST
def guardar_revision(request: HttpRequest) -> HttpResponse:
    formulario = RevisionForm(request.POST)
    if formulario.is_valid():
        try:
            revisar(usuario=cast(Usuario, request.user), **formulario.cleaned_data)
        except ValidationError as error:
            messages.error(request, " ".join(error.messages))
        else:
            messages.success(
                request, "Revisión registrada. Se comprobará su vigencia al consultar los datos."
            )
    else:
        messages.error(request, "Revisa el mes, la fuente y los campos obligatorios.")
    return redirect("calidad_historicos")


@login_required
@permission_required("cuentas.ver_bitacora", raise_exception=True)
@never_cache
@require_POST
def guardar_ventana(request: HttpRequest) -> HttpResponse:
    formulario = VentanaForm(request.POST)
    if formulario.is_valid():
        datos = formulario.cleaned_data
        try:
            registrar_ventana(
                usuario=cast(Usuario, request.user), material_id=datos.pop("material").pk, **datos
            )
        except ValidationError as error:
            messages.error(request, " ".join(error.messages))
        else:
            messages.success(
                request,
                "Intervalo registrado como evidencia histórica; no se modificó el inventario.",
            )
    else:
        messages.error(request, "Revisa material, fechas, fuente y motivo.")
    return redirect("calidad_historicos")
