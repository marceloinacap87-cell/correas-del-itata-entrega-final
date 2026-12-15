from decimal import Decimal
from typing import cast
from uuid import uuid4

from django import forms
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied, ValidationError
from django.http import HttpRequest, HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_http_methods

from apps.catalogo.models import Color
from apps.compras.models import DemandaHistorica
from apps.cuentas.models import Rol, Usuario
from motores.proyeccion import desplazar_mes

from .models import EjecucionPredictiva
from .predictivo import ejecutar, exigir


def campo_mes(etiqueta: str, *, required: bool = True) -> forms.DateField:
    return forms.DateField(
        label=etiqueta,
        required=required,
        input_formats=["%Y-%m"],
        widget=forms.DateInput(attrs={"type": "month"}, format="%Y-%m"),
    )


class MotorForm(forms.Form):
    fuente = forms.ChoiceField(
        label="Datos de partida",
        choices=[("caso", "Referencia mensual del caso"), ("entregas", "Entregas registradas")],
    )
    desde = campo_mes("Primer mes")
    hasta = campo_mes("Último mes cerrado")
    horizonte = forms.IntegerField(label="Meses a proyectar", min_value=1, max_value=6, initial=6)
    alfa = forms.DecimalField(
        label="Peso reciente del suavizado (alfa)",
        min_value=Decimal("0.01"),
        max_value=Decimal("1"),
        decimal_places=2,
        initial="0.3",
    )
    color = forms.ChoiceField(
        label="Color supuesto para la demanda adicional", choices=Color.choices
    )
    ajuste = forms.DecimalField(
        label="Ajuste de escenario (%)", min_value=-100, max_value=200, decimal_places=2, initial=0
    )
    mes_evento = campo_mes("Mes del evento comercial (opcional)", required=False)
    motivo = forms.CharField(label="Evento o motivo del ajuste", max_length=200, required=False)
    clave = forms.UUIDField(widget=forms.HiddenInput, initial=uuid4)


@login_required
@never_cache
@require_http_methods(["GET", "POST"])
def motor(request: HttpRequest, ejecucion_id: int | None = None) -> HttpResponse:
    usuario = cast(Usuario, request.user)
    controles = usuario.rol == Rol.DUENO
    gestion = usuario.rol in (Rol.DUENO, Rol.ADMINISTRACION)
    capacidad = gestion or usuario.rol == Rol.JEFE_PRODUCCION
    materiales = gestion or usuario.rol == Rol.JEFE_BODEGA
    demanda = gestion or usuario.rol == Rol.JEFE_COMERCIAL
    if not usuario.is_active or not (capacidad or materiales or demanda):
        raise PermissionDenied
    if request.method == "POST":
        exigir(usuario)
    # Rol Dueño vigente, no el rol activo: si el dueño cambia de vista en su barra lateral,
    # sus escenarios siguen visibles para él y para el equipo.
    historial = EjecucionPredictiva.objects.filter(
        usuario__asignaciones_rol__rol=Rol.DUENO,
        usuario__asignaciones_rol__revocado_en__isnull=True,
    ).distinct()
    if controles:
        historial = historial.filter(usuario=usuario)
    corrida = get_object_or_404(historial, pk=ejecucion_id) if ejecucion_id else historial.first()
    ultimo_cerrado = desplazar_mes(timezone.localdate().replace(day=1), -1)
    primero = DemandaHistorica.objects.order_by("periodo").first()
    ultimo = (
        DemandaHistorica.objects.filter(periodo__lte=ultimo_cerrado).order_by("-periodo").first()
    )
    formulario = MotorForm(
        request.POST if request.method == "POST" else None,
        initial={
            "desde": primero.periodo if primero else desplazar_mes(ultimo_cerrado, -33),
            "hasta": ultimo.periodo if ultimo else ultimo_cerrado,
            "color": "negro",
        },
    )
    if request.method == "POST" and formulario.is_valid():
        try:
            resultado = ejecutar(usuario=usuario, **formulario.cleaned_data)
        except ValidationError as error:
            formulario.add_error(None, error)
        else:
            return redirect("motor_predictivo_detalle", ejecucion_id=resultado.pk)
    datos = corrida.resultado if corrida else {}
    previsiones = datos.get("pronostico", []) if demanda else []
    meses = datos.get("plan", []) if capacidad else []
    faltantes = (
        [material for material in datos.get("materiales", []) if Decimal(str(material["neto"])) > 0]
        if materiales
        else []
    )
    alertas = [mes for mes in meses if mes.get("capacidad_excedida") is True]
    resumen = {
        "correas": sum(Decimal(str(f["escenario"])) for f in previsiones),
        "meses": len(previsiones),
        "meses_evaluados": sum(f.get("capacidad_excedida") is not None for f in meses),
        "alertas": alertas,
        "faltantes": faltantes,
    }
    return render(
        request,
        "indicadores/predictivo.html",
        {
            "formulario": formulario,
            "corrida": corrida,
            "historial": historial[:20],
            "controles": controles,
            "gestion": gestion,
            "ver_demanda": demanda,
            "ver_capacidad": capacidad,
            "ver_materiales": materiales,
            "resumen": resumen,
            "grafico": {
                "pronostico": corrida.resultado.get("pronostico", [])
                if corrida and demanda
                else [],
                "materiales": [
                    {
                        "codigo": m["codigo"],
                        "unidad": m["unidad"],
                        "neto": m["neto"],
                        "neto_ridge": m.get("neto_ridge")
                        if corrida.resultado.get("regresion", {}).get("cantidad") is not None
                        else None,
                    }
                    for m in corrida.resultado.get("materiales", [])
                ]
                if corrida and materiales
                else [],
                "carga": [
                    {
                        "periodo": f["periodo"],
                        "firme": f["firme"],
                        "adicional": f["adicional"],
                        "adicional_ridge": f.get("adicional_ridge"),
                    }
                    for f in corrida.resultado.get("plan", [])
                ]
                if corrida and capacidad
                else [],
            },
        },
    )
