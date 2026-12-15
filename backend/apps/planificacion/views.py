"""Configuración de planificación con trazabilidad."""

from typing import cast

from django.contrib import messages
from django.contrib.auth.decorators import login_required, permission_required
from django.core.exceptions import ValidationError
from django.db import transaction
from django.http import HttpRequest, HttpResponse, HttpResponseBadRequest
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_http_methods, require_POST

from apps.cuentas.models import Usuario

from .forms import CalendarioForm, EstacionForm, TiempoForm
from .models import Calendario, Estacion, TiempoEstandar
from .services import (
    bloquear_configuracion,
    configurar_estacion,
    guardar_excepcion,
    guardar_tiempo,
)
from .services import quitar_excepcion as retirar_excepcion

PERMISO = "planificacion.configurar_taller"


def _guardar_estacion(usuario: Usuario, formulario: EstacionForm) -> bool:
    """Valida y guarda la estación bajo el bloqueo de configuración.

    El bloqueo se toma antes de validar: así la unicidad de nombre y orden del formulario se
    comprueba contra lo ya confirmado y un doble envío da error de formulario, no un 500.
    """
    with transaction.atomic():
        bloquear_configuracion(usuario)
        if not formulario.is_valid():
            return False
        if not formulario.has_changed():
            return True
        try:
            configurar_estacion(usuario, formulario.instance)
        except ValidationError as error:
            formulario.add_error("activa", error)
            return False
    return True


@login_required
@permission_required(PERMISO, raise_exception=True)
@require_http_methods(["GET", "POST"])
def configurar(request: HttpRequest, estacion_id: int | None = None) -> HttpResponse:
    accion = request.POST.get("accion", "")
    if request.method == "POST" and accion not in {"estacion", "tiempo", "calendario"}:
        return HttpResponseBadRequest("Acción de configuración no válida.")
    estacion = get_object_or_404(Estacion, pk=estacion_id) if estacion_id is not None else None
    estacion_form = EstacionForm(
        request.POST if accion == "estacion" else None, instance=estacion, prefix="estacion"
    )
    tiempo_form = TiempoForm(request.POST if accion == "tiempo" else None, prefix="tiempo")
    calendario_form = CalendarioForm(
        request.POST if accion == "calendario" else None, prefix="calendario"
    )
    usuario = cast(Usuario, request.user)
    if accion == "estacion" and _guardar_estacion(usuario, estacion_form):
        messages.success(request, "Estación guardada.")
        return redirect("planificacion:configurar")
    if accion == "tiempo" and tiempo_form.is_valid():
        guardar_tiempo(usuario, tiempo_form.cleaned_data)
        messages.success(request, "Tiempo estándar guardado.")
        return redirect("planificacion:configurar")
    if accion == "calendario" and calendario_form.is_valid():
        try:
            guardar_excepcion(usuario, calendario_form.cleaned_data)
        except ValidationError as error:
            calendario_form.add_error(None, error)
        else:
            messages.success(request, "Excepción de calendario guardada.")
            return redirect("planificacion:configurar")
    hoy = timezone.localdate()
    tiempos = TiempoEstandar.objects.select_related("estacion", "producto").order_by(
        "-vigente_desde", "estacion__orden", "producto__codigo"
    )
    return render(
        request,
        "planificacion/configurar.html",
        {
            "estacion_form": estacion_form,
            "tiempo_form": tiempo_form,
            "calendario_form": calendario_form,
            "estacion_editada": estacion,
            "estaciones": Estacion.objects.select_related("responsable"),
            "tiempos": tiempos[:60],
            "hoy": hoy,
            "excepciones": Calendario.objects.filter(fecha__gte=hoy).select_related("estacion")[
                :60
            ],
        },
    )


@login_required
@permission_required(PERMISO, raise_exception=True)
@require_POST
def quitar_excepcion(request: HttpRequest, excepcion_id: int) -> HttpResponse:
    if retirar_excepcion(cast(Usuario, request.user), excepcion_id):
        messages.success(request, "Excepción retirada del calendario.")
    else:
        messages.info(request, "La excepción ya no está disponible para quitar.")
    return redirect("planificacion:configurar")
