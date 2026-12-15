"""Vistas HU-80: nunca acepta titular ni actor procedentes del formulario."""

from django.conf import settings
from django.contrib import messages
from django.contrib.auth import logout
from django.contrib.auth.decorators import login_required
from django.core.exceptions import ValidationError
from django.http import Http404, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_http_methods, require_safe
from django_ratelimit.decorators import ratelimit

from . import services
from .decorators import identidad_reciente
from .forms import AceptarForm, AtenderForm, ConfirmarForm, ExternaForm, PublicarForm, SolicitudForm
from .models import Aceptacion, Politica, Solicitud


@never_cache
@require_safe
def politica(request, version=None):
    versiones = Politica.objects.all()
    if not getattr(settings, "ES_DEMO_LOCAL", False):
        versiones = versiones.filter(es_demostracion=False)
    actual = get_object_or_404(versiones, version=version) if version else services.vigente()
    if not actual:
        # Compatibilidad visual; el registro no acepta un texto no versionado.
        return render(request, "sitio/legal.html", {"pagina": "privacidad", "sin_version": True})
    return render(request, "privacidad/politica.html", {"politica": actual, "versiones": versiones})


@login_required
@never_cache
@require_http_methods(["GET", "POST"])
@ratelimit(key="user", rate="20/h", method="POST", block=True)
def centro(request):
    services.exigir_cliente(request.user)
    solicitud_form = SolicitudForm(
        request.POST if request.POST.get("accion") == "solicitar" else None
    )
    aceptar_form = AceptarForm(request.POST if request.POST.get("accion") == "aceptar" else None)
    if request.method == "POST":
        if request.POST.get("accion") == "solicitar" and solicitud_form.is_valid():
            try:
                services.solicitar(usuario=request.user, **solicitud_form.cleaned_data)
            except ValidationError as error:
                solicitud_form.add_error(None, error)
            else:
                messages.success(request, "Solicitud recibida. Puedes consultar su estado aquí.")
                return redirect("privacidad:centro")
        elif request.POST.get("accion") == "aceptar" and aceptar_form.is_valid():
            try:
                services.aceptar(
                    usuario=request.user,
                    token=aceptar_form.cleaned_data["politica_token"],
                    metodo="cuenta",
                )
            except ValidationError as error:
                aceptar_form.add_error(None, error)
            else:
                messages.success(request, "Versión registrada.")
                return redirect("privacidad:centro")
    return render(
        request,
        "privacidad/centro.html",
        {
            "formulario": solicitud_form,
            "aceptar_form": aceptar_form,
            "politica": services.vigente(),
            "aceptaciones": Aceptacion.objects.filter(usuario=request.user).select_related(
                "politica"
            ),
            "solicitudes": Solicitud.objects.filter(usuario=request.user).prefetch_related(
                "eventos"
            ),
        },
    )


@login_required
@identidad_reciente
@never_cache
@require_http_methods(["GET", "POST"])
def exportar(request):
    services.exigir_cliente(request.user)
    formulario = ConfirmarForm(request.POST or None)
    descarga = None
    if request.method == "POST" and formulario.is_valid():
        descarga = services.preparar_descarga(request.user)
    return render(
        request,
        "privacidad/accion.html",
        {
            "titulo": "Exportar mis datos de cuenta",
            "formulario": formulario,
            "descarga": descarga,
            "explicacion": (
                "Se entrega un JSON con tus datos de cuenta. El enlace vence "
                "en 10 minutos y solo funciona una vez, con tu sesión. "
                "Para otros datos usa una solicitud de acceso o portabilidad."
            ),
        },
    )


@login_required
@identidad_reciente
@never_cache
@require_safe
def descargar(request, identificador):
    try:
        datos = services.consumir_descarga(usuario=request.user, identificador=identificador)
    except ValidationError as error:
        raise Http404("Descarga no disponible") from error
    respuesta = JsonResponse(datos, json_dumps_params={"ensure_ascii": False, "indent": 2})
    respuesta["Content-Disposition"] = 'attachment; filename="mis-datos.json"'
    respuesta["X-Content-Type-Options"] = "nosniff"
    respuesta["Referrer-Policy"] = "no-referrer"
    return respuesta


@login_required
@identidad_reciente
@never_cache
@require_http_methods(["GET", "POST"])
def accion(request, tipo):
    services.exigir_cliente(request.user)
    if tipo not in ("cerrar", "desvincular"):
        raise Http404
    formulario = ConfirmarForm(request.POST or None)
    if request.method == "POST" and formulario.is_valid():
        try:
            if tipo == "cerrar":
                services.cerrar(request.user)
                logout(request)
                messages.success(
                    request,
                    "Cuenta cerrada. Los registros con obligaciones pendientes "
                    "se conservan según corresponda.",
                )
                return redirect("inicio")
            services.desvincular_google(request.user)
        except ValidationError as error:
            formulario.add_error(None, error)
        else:
            messages.success(
                request, "Google desconectado. Puedes ingresar con correo y contraseña."
            )
            return redirect("privacidad:centro")
    return render(
        request,
        "privacidad/accion.html",
        {
            "formulario": formulario,
            "titulo": "Cerrar mi cuenta" if tipo == "cerrar" else "Desconectar Google",
            "explicacion": (
                "El cierre desactiva tu acceso y elimina nombre y correo de la cuenta. "
                "No borra pedidos ni documentos que deban conservarse. "
                "Si hay pedidos pendientes solicita revisión desde tus derechos."
            )
            if tipo == "cerrar"
            else (
                "Primero necesitas contraseña y correo verificado. También puedes revisar "
                "o retirar permisos en tu cuenta Google; hacerlo allí no elimina "
                "tus datos en este sitio."
            ),
        },
    )


@login_required
@never_cache
@require_http_methods(["GET", "POST"])
def gestion(request):
    services.exigir_gestor(request.user)
    externa_form = ExternaForm(request.POST if request.POST.get("accion") == "externa" else None)
    formulario = PublicarForm(
        request.POST
        if request.method == "POST" and request.POST.get("accion") != "externa"
        else None
    )
    if (
        request.method == "POST"
        and request.POST.get("accion") == "externa"
        and externa_form.is_valid()
    ):
        try:
            services.registrar_externa(actor=request.user, **externa_form.cleaned_data)
        except ValidationError as error:
            externa_form.add_error(None, error)
        else:
            messages.success(
                request, "Solicitud externa registrada; verifica identidad antes de responder."
            )
            return redirect("privacidad:gestion")
    elif (
        request.method == "POST"
        and request.POST.get("accion") != "externa"
        and formulario.is_valid()
    ):
        datos = formulario.cleaned_data.copy()
        datos.pop("aprobada")
        try:
            services.publicar(actor=request.user, **datos)
        except ValidationError as error:
            formulario.add_error(None, error)
        else:
            messages.success(request, "Política publicada como nueva versión.")
            return redirect("privacidad:gestion")
    return render(
        request,
        "privacidad/gestion.html",
        {
            "formulario": formulario,
            "solicitudes": Solicitud.objects.select_related("usuario", "responsable"),
            "externa_form": externa_form,
            "sin_plazo": settings.PRIVACIDAD_PLAZO_DIAS <= 0,
        },
    )


@login_required
@never_cache
@require_http_methods(["GET", "POST"])
def atender(request, referencia):
    services.exigir_gestor(request.user)
    solicitud = get_object_or_404(Solicitud, referencia=referencia)
    formulario = AtenderForm(
        request.POST or None,
        initial={
            "version": solicitud.version,
            "estado": solicitud.estado,
            "vence_en": solicitud.vence_en,
            "respuesta": solicitud.respuesta,
        },
    )
    if request.method == "POST" and formulario.is_valid():
        try:
            services.atender(
                actor=request.user, solicitud_id=solicitud.pk, **formulario.cleaned_data
            )
        except ValidationError as error:
            formulario.add_error(None, error)
        else:
            return redirect("privacidad:gestion")
    return render(
        request, "privacidad/atender.html", {"formulario": formulario, "solicitud": solicitud}
    )
