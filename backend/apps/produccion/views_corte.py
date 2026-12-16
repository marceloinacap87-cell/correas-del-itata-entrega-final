"""Vista previa, publicación y consulta del plan de corte."""

from dataclasses import asdict
from typing import cast
from uuid import UUID, uuid4

from django import forms
from django.contrib import messages
from django.contrib.auth.decorators import login_required, permission_required
from django.core import signing
from django.core.exceptions import PermissionDenied, ValidationError
from django.http import HttpRequest, HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_http_methods, require_safe

from apps.cuentas.models import Usuario
from apps.planificacion.models import Estacion
from motores.corte import ParametrosCorte

from .avances import puede_operar_estacion
from .corte import ahorro_cuero, calcular_corte, dibujo_piel, publicar_corte
from .models import Lote, OrdenTrabajo

FIRMA = "produccion.plan_corte"


class CorteForm(forms.Form):
    largo_piel_cm = forms.IntegerField(
        label="Largo útil de la piel (cm)", min_value=1, max_value=1000
    )
    ancho_piel_cm = forms.IntegerField(
        label="Ancho útil de la piel (cm)", min_value=1, max_value=1000
    )
    extra_tira_cm = forms.IntegerField(label="Extra por tira (cm)", min_value=0, max_value=1000)
    columnas_3 = forms.IntegerField(
        label="Columnas para correas de 3 cm", min_value=1, max_value=333
    )
    columnas_4 = forms.IntegerField(
        label="Columnas para correas de 4 cm", min_value=1, max_value=250
    )
    holgura_pct = forms.DecimalField(
        label="Holgura (%)", min_value=0, max_value=100, max_digits=5, decimal_places=2
    )


def _con_dibujo(grupos, dimensiones):  # type: ignore[no-untyped-def]
    resultado = []
    for grupo, columnas in grupos:
        columnas = list(columnas)
        resultado.append((grupo, columnas, dibujo_piel(grupo, columnas, dimensiones)))
    return resultado


@login_required
@permission_required("produccion.ver_ordenes", raise_exception=True)
@require_http_methods(["GET", "POST"])
def corte_orden(request: HttpRequest, numero: int) -> HttpResponse:
    orden = get_object_or_404(OrdenTrabajo, numero=numero)
    ultimo = orden.planes_corte.prefetch_related("grupos__columnas").order_by("-pk").first()
    puede_publicar = request.user.has_perm("produccion.generar_orden")
    inicial = ultimo.parametros if ultimo else asdict(ParametrosCorte())
    formulario = CorteForm(initial=inicial)
    propuesta = None
    ficha = None
    if request.method == "POST":
        if not puede_publicar:
            raise PermissionDenied
        if request.POST.get("accion") == "publicar":
            try:
                datos = signing.loads(request.POST.get("ficha", ""), salt=FIRMA, max_age=3600)
                if datos["orden"] != orden.pk:
                    raise signing.BadSignature
                formulario = CorteForm(datos["parametros"])
                if not formulario.is_valid():
                    raise ValidationError("Revisa los parámetros de corte.")
                publicar_corte(
                    usuario=cast(Usuario, request.user),
                    numero=numero,
                    parametros=ParametrosCorte(**formulario.cleaned_data),
                    clave=UUID(datos["clave"]),
                )
            except signing.BadSignature:
                messages.error(
                    request, "La vista previa ya no es válida. Vuelve a calcular el plan."
                )
            except ValidationError as error:
                messages.error(request, " ".join(error.messages))
            else:
                messages.success(request, "Plan de corte publicado.")
            return redirect("produccion:corte", numero=numero)
        formulario = CorteForm(request.POST)
        if formulario.is_valid():
            try:
                propuesta = calcular_corte(orden, ParametrosCorte(**formulario.cleaned_data))
            except ValidationError as error:
                formulario.add_error(None, error)
            else:
                parametros = {
                    **formulario.cleaned_data,
                    "holgura_pct": str(formulario.cleaned_data["holgura_pct"]),
                }
                ficha = signing.dumps(
                    {"orden": orden.pk, "parametros": parametros, "clave": str(uuid4())},
                    salt=FIRMA,
                )
    grupos = (
        [(grupo, grupo.columnas) for grupo in propuesta.grupos]
        if propuesta is not None
        else [(grupo, grupo.columnas.all()) for grupo in ultimo.grupos.all()]
        if ultimo
        else []
    )
    dimensiones = formulario.cleaned_data if propuesta is not None else inicial
    return render(
        request,
        "produccion/corte.html",
        {
            "orden": orden,
            "formulario": formulario,
            "plan": propuesta or ultimo,
            "grupos": _con_dibujo(grupos, dimensiones),
            "ahorros": ahorro_cuero(g for g, _ in grupos),
            "puede_publicar": puede_publicar,
            "ficha": ficha,
            "dimensiones": dimensiones,
        },
    )


@login_required
@permission_required("produccion.registrar_avance", raise_exception=True)
@require_safe
def corte_taller(request: HttpRequest, codigo: UUID) -> HttpResponse:
    primera = Estacion.objects.filter(activa=True).first()
    if primera is None or not puede_operar_estacion(cast(Usuario, request.user), primera):
        raise PermissionDenied
    lote = get_object_or_404(Lote.objects.select_related("orden"), codigo_qr=codigo)
    plan = lote.orden.planes_corte.prefetch_related("grupos__columnas").order_by("-pk").first()
    grupos = [(grupo, grupo.columnas.all()) for grupo in plan.grupos.all()] if plan else []
    return render(
        request,
        "produccion/corte.html",
        {
            "orden": lote.orden,
            "plan": plan,
            "grupos": _con_dibujo(grupos, plan.parametros if plan else None),
            "ahorros": ahorro_cuero(g for g, _ in grupos),
            "lote": lote,
            "dimensiones": plan.parametros if plan else None,
        },
    )
