from typing import Any
from uuid import uuid4

from django import forms
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied, ValidationError
from django.db.models import Count
from django.db.models.functions import ExtractYear
from django.http import HttpRequest, HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_http_methods

from apps.compras.models import DemandaHistorica
from apps.cuentas.models import Rol, Usuario

from .comparaciones import ejecutar
from .models import ComparacionAnual


class ComparacionForm(forms.Form):
    ano = forms.TypedChoiceField(label="Año de la demanda", coerce=int)
    retraso = forms.IntegerField(
        label="Días de atraso simulado del proveedor", min_value=0, max_value=30, initial=2
    )
    clave = forms.UUIDField(widget=forms.HiddenInput)

    def __init__(self, *args: Any, anos: list[int], **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        campo = self.fields["ano"]
        assert isinstance(campo, forms.TypedChoiceField)
        campo.choices = [(ano, str(ano)) for ano in anos]


@login_required
@require_http_methods(["GET", "POST"])
def comparacion(request: HttpRequest, corrida_id: int | None = None) -> HttpResponse:
    usuario = request.user
    if not isinstance(usuario, Usuario) or usuario.rol != Rol.DUENO or not usuario.is_active:
        raise PermissionDenied
    historial = ComparacionAnual.objects.order_by("-pk")
    corrida = (
        get_object_or_404(historial, pk=corrida_id) if corrida_id is not None else historial.first()
    )
    anos = list(
        DemandaHistorica.objects.order_by()
        .annotate(ano=ExtractYear("periodo"))
        .values("ano")
        .annotate(meses=Count("pk"))
        .filter(meses=12)
        .order_by("-ano")
        .values_list("ano", flat=True)
    )
    formulario = ComparacionForm(
        request.POST if request.method == "POST" else None,
        anos=anos,
        initial={"clave": uuid4()},
    )
    if request.method == "POST" and formulario.is_valid():
        datos = formulario.cleaned_data
        try:
            resultado = ejecutar(usuario, datos["ano"], datos["retraso"], datos["clave"])
        except ValidationError as error:
            formulario.add_error(None, error)
        else:
            return redirect("comparacion_detalle", corrida_id=resultado.pk)
    metricas = []
    if corrida:
        sin_sistema = corrida.resultados["sin_sistema"]["resumen"]
        con_sistema = corrida.resultados["con_sistema"]["resumen"]
        for clave, etiqueta in (
            ("pedidos", "Pedidos simulados"),
            ("entregados", "Pedidos completos"),
            ("otif_solicitado", "OTIF sobre fecha solicitada (%)"),
            ("otif_prometido", "OTIF sobre fecha prometida (%)"),
            ("error_medio_dias", "Error absoluto medio de la promesa (días)"),
            ("fechas_acertadas", "Promesas acertadas (±1 día)"),
            ("faltas_material", "Pedidos sin stock al ingresar"),
        ):
            sin, con = sin_sistema[clave], con_sistema[clave]
            diferencia = round(con - sin, 2) if sin is not None and con is not None else None
            metricas.append((etiqueta, sin, con, diferencia))
    return render(
        request,
        "indicadores/comparacion.html",
        {
            "formulario": formulario,
            "anos": anos,
            "corrida": corrida,
            "historial": historial[:20],
            "metricas": metricas,
        },
    )
