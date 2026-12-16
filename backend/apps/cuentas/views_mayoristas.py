"""Solicitud de cuenta mayorista (HU-70) y bandeja del dueño (HU-71)."""

from typing import cast

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction
from django.http import HttpRequest, HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_http_methods

from .forms_mayoristas import (
    ActividadPermitidaForm,
    AprobarSolicitudForm,
    ComentarioMayoristaForm,
    RechazarSolicitudForm,
    SolicitudMayoristaForm,
)
from .mayoristas import (
    aprobar_solicitud,
    cliente_con_rut,
    comentar_solicitud,
    crear_solicitud,
    rechazar_solicitud,
    solicitud_pendiente_de,
    solicitudes_pendientes,
)
from .models import (
    ESTADOS_SOLICITUD_ABIERTA,
    ActividadPermitida,
    EstadoSolicitud,
    Rol,
    SolicitudMayorista,
    Usuario,
)
from .services import registrar

DECIDIDAS_RECIENTES = 20
ESTADOS_DECIDIDOS = (EstadoSolicitud.APROBADA, EstadoSolicitud.RECHAZADA)


@never_cache
@login_required
@require_http_methods(["GET", "POST"])
def solicitud_mayorista(request: HttpRequest) -> HttpResponse:
    """Datos de la empresa para pedir la cuenta mayorista (también tras registrarse con Google)."""
    usuario = cast(Usuario, request.user)
    if usuario.rol == Rol.CLIENTE_EMPRESA:
        return redirect("portal:solicitar")
    if not usuario.has_perm("cuentas.solicitar_cuenta_mayorista"):
        raise PermissionDenied
    pendiente = solicitud_pendiente_de(usuario)
    if pendiente is not None:
        return render(request, "cuentas/solicitud_mayorista.html", {"pendiente": pendiente})
    rechazada = (
        SolicitudMayorista.objects.filter(
            usuario=usuario, estado__in=(EstadoSolicitud.RECHAZADA, EstadoSolicitud.NO_ADMITIDA)
        )
        .order_by("-creada_en", "-pk")
        .first()
    )
    formulario = SolicitudMayoristaForm(request.POST or None)
    if request.method == "POST" and formulario.is_valid():
        try:
            solicitud = crear_solicitud(usuario=usuario, datos=formulario.cleaned_data)
        except ValidationError as error:
            for mensaje in error.messages:
                formulario.add_error(None, mensaje)
        else:
            if solicitud.estado == EstadoSolicitud.NO_ADMITIDA:
                return redirect("solicitud_mayorista")
            messages.success(
                request,
                "Recibimos tu solicitud. Puedes consultar el estado desde Mi cuenta.",
            )
            return redirect("mi_cuenta")
    return render(
        request,
        "cuentas/solicitud_mayorista.html",
        {"formulario": formulario, "rechazada": rechazada},
    )


def _dueno(request: HttpRequest) -> Usuario:
    if not request.user.has_perm("cuentas.decidir_solicitud_mayorista"):
        raise PermissionDenied
    return cast(Usuario, request.user)


def _consulta_solicitudes(request: HttpRequest) -> bool:
    puede_decidir = request.user.has_perm("cuentas.decidir_solicitud_mayorista")
    if not puede_decidir and not request.user.has_perm("cuentas.revisar_solicitud_mayorista"):
        raise PermissionDenied
    return puede_decidir


@login_required
@never_cache
@require_http_methods(["GET", "POST"])
def actividades_mayoristas(request: HttpRequest, codigo: str | None = None) -> HttpResponse:
    actor = _dueno(request)
    actividad = get_object_or_404(ActividadPermitida, codigo=codigo) if codigo else None
    formulario = ActividadPermitidaForm(request.POST or None, instance=actividad)
    if request.method == "POST" and formulario.is_valid():
        with transaction.atomic():
            guardada = formulario.save()
            estado = "habilitada" if guardada.activa else "deshabilitada"
            registrar(
                actor,
                "guardar_actividad_mayorista",
                guardada,
                f"Actividad {guardada.codigo} {estado}.",
            )
        messages.success(request, "Actividad guardada.")
        return redirect("actividades_mayoristas")
    return render(
        request,
        "cuentas/actividades_mayoristas.html",
        {
            "actividades": ActividadPermitida.objects.order_by("codigo"),
            "formulario": formulario,
            "actividad": actividad,
        },
    )


@never_cache
@login_required
def solicitudes_mayoristas(request: HttpRequest) -> HttpResponse:
    """Solicitudes por decidir para el dueño y revisión previa para Comercial."""
    puede_decidir = _consulta_solicitudes(request)
    pendientes = (
        solicitudes_pendientes()
        if puede_decidir
        else SolicitudMayorista.objects.filter(estado__in=ESTADOS_SOLICITUD_ABIERTA)
    )
    decididas = (
        SolicitudMayorista.objects.filter(estado__in=ESTADOS_DECIDIDOS)
        .select_related("usuario", "decidida_por", "cliente")
        .order_by("-decidida_en")[:DECIDIDAS_RECIENTES]
        if puede_decidir
        else ()
    )
    return render(
        request,
        "cuentas/solicitudes_mayoristas.html",
        {
            "pendientes": pendientes,
            "decididas": decididas,
            "puede_decidir": puede_decidir,
            "no_admitidas": (
                SolicitudMayorista.objects.filter(estado=EstadoSolicitud.NO_ADMITIDA).order_by(
                    "-creada_en", "-pk"
                )[:DECIDIDAS_RECIENTES]
                if puede_decidir
                else ()
            ),
        },
    )


@never_cache
@login_required
@require_http_methods(["GET", "POST"])
def solicitud_mayorista_detalle(request: HttpRequest, solicitud_id: int) -> HttpResponse:
    """Detalle de una solicitud; aprobar (crear o vincular el cliente) o rechazar con motivo."""
    puede_decidir = _consulta_solicitudes(request)
    accion = request.POST.get("accion")
    if not puede_decidir and request.method == "POST" and accion != "comentar":
        raise PermissionDenied
    actor = cast(Usuario, request.user)
    estados_visibles = (
        (EstadoSolicitud.PENDIENTE, EstadoSolicitud.NO_ADMITIDA, *ESTADOS_DECIDIDOS)
        if puede_decidir
        else ESTADOS_SOLICITUD_ABIERTA
    )
    solicitud = get_object_or_404(
        SolicitudMayorista.objects.filter(estado__in=estados_visibles).select_related(
            "usuario", "cliente", "decidida_por"
        ),
        pk=solicitud_id,
    )
    existente = cliente_con_rut(solicitud.rut) if puede_decidir else None
    inicial = {}
    if existente is not None:
        inicial = {
            "categoria": existente.categoria or "C",
            "plazo_pago_dias": existente.plazo_pago_dias,
            "cupo_credito": existente.cupo_credito,
        }
    aprobar = AprobarSolicitudForm(request.POST if accion == "aprobar" else None, initial=inicial)
    rechazar = RechazarSolicitudForm(request.POST if accion == "rechazar" else None)
    comentario = ComentarioMayoristaForm(request.POST if accion == "comentar" else None)
    if request.method == "POST":
        try:
            if accion == "aprobar" and aprobar.is_valid():
                datos = aprobar.cleaned_data
                aprobar_solicitud(
                    actor=actor,
                    solicitud_id=solicitud.pk,
                    categoria=datos["categoria"],
                    plazo_pago_dias=datos["plazo_pago_dias"],
                    cupo_credito=datos["cupo_credito"],
                    vincular=datos["vincular"],
                    motivo=datos["motivo"],
                )
                messages.success(
                    request, f"Aprobaste la cuenta mayorista de {solicitud.razon_social}."
                )
                return redirect("solicitud_mayorista_detalle", solicitud_id=solicitud.pk)
            if accion == "rechazar" and rechazar.is_valid():
                rechazar_solicitud(
                    actor=actor, solicitud_id=solicitud.pk, motivo=rechazar.cleaned_data["motivo"]
                )
                messages.info(request, f"Rechazaste la solicitud de {solicitud.razon_social}.")
                return redirect("solicitud_mayorista_detalle", solicitud_id=solicitud.pk)
            if accion == "comentar" and comentario.is_valid():
                comentar_solicitud(actor, solicitud_id, **comentario.cleaned_data)
                messages.success(request, "Comentario guardado.")
                return redirect("solicitud_mayorista_detalle", solicitud_id=solicitud.pk)
        except ValidationError as error:
            formulario = {"aprobar": aprobar, "rechazar": rechazar, "comentar": comentario}[
                accion or ""
            ]
            for mensaje in error.messages:
                formulario.add_error(None, mensaje)
    return render(
        request,
        "cuentas/solicitud_mayorista_detalle.html",
        {
            "solicitud": solicitud,
            "existente": existente,
            "aprobar": aprobar,
            "rechazar": rechazar,
            "pendiente": solicitud.estado == EstadoSolicitud.PENDIENTE,
            "puede_decidir": puede_decidir,
            "comentarios": solicitud.comentarios.select_related("usuario"),
            "comentario": comentario if not puede_decidir else None,
        },
    )
