"""Pantalla del dueño para configurar el sitio (HU-60), bajo /sitio/configurar/."""

from typing import cast

from django.contrib import messages
from django.contrib.auth.decorators import login_required, permission_required
from django.core.exceptions import ValidationError
from django.db import transaction
from django.db.models import Q
from django.http import HttpRequest, HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views.decorators.http import require_http_methods

from apps.cuentas.models import Bitacora, Usuario
from apps.cuentas.services import registrar

from .forms import ConfiguracionForm, HitoHistoriaForm
from .models import ConfiguracionSitio, HitoHistoria
from .publico import DatosSitio
from .services import PERMISO, guardar_configuracion


@login_required
@permission_required(PERMISO, raise_exception=True)
@require_http_methods(["GET", "POST"])
def configurar(request: HttpRequest) -> HttpResponse:
    configuracion = ConfiguracionSitio.vigente()
    formulario = ConfiguracionForm(
        request.POST if request.method == "POST" else None,
        request.FILES if request.method == "POST" else None,
        instance=configuracion,
    )
    if request.method == "POST" and formulario.is_valid():
        datos = {c: formulario.cleaned_data[c] for c in formulario.Meta.fields}
        if "historia_texto" not in request.POST:
            datos.pop("historia_texto", None)
        try:
            guardar_configuracion(
                usuario=cast(Usuario, request.user),
                datos=datos,
                motivo=formulario.cleaned_data["motivo"],
                archivos=formulario.archivos(),
                quitar=formulario.quitar(),
            )
        except ValidationError as error:
            campos = {
                "portada_imagen": "portada_imagen_archivo",
                "portada_video": "portada_video_archivo",
                "nosotros_imagen": "nosotros_imagen_archivo",
            }
            if hasattr(error, "error_dict"):
                for campo, errores in error.message_dict.items():
                    destino = campos.get(campo, campo)
                    formulario.add_error(destino if destino in formulario.fields else None, errores)
            else:
                formulario.add_error(None, error)
        else:
            messages.success(request, "Configuración del sitio guardada.")
            return redirect("sitio:configurar")
    configuracion.refresh_from_db()
    historial = (
        Bitacora.objects.filter(
            Q(accion="configurar_sitio", entidad="sitio.configuracionsitio")
            | Q(accion="guardar_hito_historia", entidad="sitio.hitohistoria")
        )
        .select_related("usuario")
        .order_by("-creado_en", "-pk")[:10]
    )
    return render(
        request,
        "sitio/configurar.html",
        {
            "formulario": formulario,
            "vista": DatosSitio(configuracion),
            "configuracion": configuracion,
            "historial": historial,
            "hitos": HitoHistoria.objects.all(),
        },
        status=400 if formulario.errors else 200,
    )


@login_required
@permission_required(PERMISO, raise_exception=True)
@require_http_methods(["GET", "POST"])
def hito_historia(request: HttpRequest, pk: int | None = None) -> HttpResponse:
    hito = get_object_or_404(HitoHistoria, pk=pk) if pk else None
    formulario = HitoHistoriaForm(request.POST if request.method == "POST" else None, instance=hito)
    if request.method == "POST" and formulario.is_valid():
        if hito is None or set(formulario.changed_data) - {"motivo"}:
            motivo = formulario.cleaned_data["motivo"]
            with transaction.atomic():
                guardado = formulario.save()
                registrar(
                    cast(Usuario, request.user),
                    "guardar_hito_historia",
                    guardado,
                    f"{motivo} · Hito: {guardado.titulo}"[:200],
                )
        messages.success(request, "Hito guardado.")
        return redirect(reverse("sitio:configurar", fragment="hitos-historia"))
    return render(
        request,
        "sitio/hito_historia.html",
        {"formulario": formulario, "hito": hito},
        status=400 if formulario.errors else 200,
    )
