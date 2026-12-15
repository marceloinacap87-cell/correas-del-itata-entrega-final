"""Administración y consulta local de preguntas frecuentes (HU-100)."""

from dataclasses import asdict
from typing import cast

from django.conf import settings
from django.contrib import messages
from django.contrib.auth.decorators import login_required, permission_required
from django.db import transaction
from django.http import HttpRequest, HttpResponse, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_http_methods, require_POST
from django_ratelimit.core import is_ratelimited

from apps.cuentas.models import Usuario
from apps.cuentas.services import registrar

from .forms import PreguntaFrecuenteForm, UmbralPreguntasForm
from .models import ConfiguracionSitio, PreguntaFrecuente
from .preguntas import responder
from .services import PERMISO


@require_POST
@never_cache
def buscar_preguntas(request: HttpRequest) -> JsonResponse:
    if is_ratelimited(
        request,
        group="sitio.preguntas",
        key="ip",
        rate=settings.PREGUNTAS_TASA,
        method="POST",
        increment=True,
    ):
        return JsonResponse(
            {"detalle": "Espera un momento antes de volver a consultar."}, status=429
        )
    consulta = request.POST.get("consulta", "").strip()
    if not 1 <= len(consulta) <= 200:
        return JsonResponse(
            {"detalle": "Escribe una consulta de hasta 200 caracteres."}, status=400
        )
    return JsonResponse({"respuestas": [asdict(respuesta) for respuesta in responder(consulta)]})


@login_required
@permission_required(PERMISO, raise_exception=True)
@require_http_methods(["GET", "POST"])
def administrar_preguntas(request: HttpRequest, pk: int | None = None) -> HttpResponse:
    configuracion = ConfiguracionSitio.vigente()
    pregunta = get_object_or_404(PreguntaFrecuente, pk=pk) if pk else None
    datos = request.POST if request.method == "POST" else None
    ajusta_umbral = datos is not None and datos.get("accion") == "umbral"
    formulario = PreguntaFrecuenteForm(None if ajusta_umbral else datos, instance=pregunta)
    umbral = UmbralPreguntasForm(
        datos if ajusta_umbral else None,
        initial={"preguntas_umbral": configuracion.preguntas_umbral},
    )
    actor = cast(Usuario, request.user)
    if ajusta_umbral and umbral.is_valid():
        nuevo = umbral.cleaned_data["preguntas_umbral"]
        with transaction.atomic():
            configuracion = ConfiguracionSitio.objects.select_for_update().get(pk=1)
            if nuevo != configuracion.preguntas_umbral:
                configuracion.preguntas_umbral = nuevo
                configuracion.save(update_fields=["preguntas_umbral"])
                registrar(
                    actor,
                    "configurar_sitio",
                    configuracion,
                    f"Puntaje mínimo de preguntas: {nuevo}.",
                )
        messages.success(request, "Puntaje mínimo guardado.")
        return redirect("sitio:preguntas")
    if datos is not None and not ajusta_umbral and formulario.is_valid():
        if formulario.has_changed():
            with transaction.atomic():
                guardada = formulario.save()
                registrar(actor, "guardar_pregunta_frecuente", guardada, guardada.pregunta)
        messages.success(request, "Pregunta guardada.")
        return redirect("sitio:preguntas")
    return render(
        request,
        "sitio/administrar_preguntas.html",
        {
            "formulario": formulario,
            "umbral": umbral,
            "pregunta": pregunta,
            "preguntas": PreguntaFrecuente.objects.all(),
        },
        status=400 if formulario.errors or umbral.errors else 200,
    )
