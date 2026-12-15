"""Vistas de vista previa imprimible y descarga PDF de documentos operativos (HU-113)."""

from typing import Any, cast

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied, ValidationError
from django.http import HttpRequest, HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.template.loader import render_to_string
from django.views.decorators.http import require_safe

from apps.cuentas.models import Usuario
from apps.produccion.etiquetas import generar_pdf
from apps.ventas.models import Despacho, Pedido

from .documentos_operativos import (
    ESTILOS_OPERATIVO,
    contexto_boleta_operativa,
    contexto_datos_envio,
    contexto_ficha_operativa,
)


def _responder_documento(
    request: HttpRequest,
    plantilla: str,
    contexto: dict[str, Any],
    *,
    nombre_pdf: str,
    url_fallback: str,
    kwargs_fallback: dict[str, Any],
) -> HttpResponse:
    if request.GET.get("formato") == "pdf":
        html = render_to_string(plantilla, {**contexto, "es_pdf": True}, request=request)
        pdf = generar_pdf(html, estilos=ESTILOS_OPERATIVO)
        if pdf is None:
            messages.warning(
                request,
                "El generador PDF no está disponible en este entorno. "
                "Usa «Imprimir» para guardar en PDF desde tu navegador.",
            )
            return redirect(url_fallback, **kwargs_fallback)
        respuesta = HttpResponse(pdf, content_type="application/pdf")
        respuesta["Content-Disposition"] = f'attachment; filename="{nombre_pdf}"'
        return respuesta
    return render(request, plantilla, {**contexto, "es_pdf": False})


@login_required
@require_safe
def doc_ficha_trabajo(request: HttpRequest, numero: int) -> HttpResponse:
    """Vista previa imprimible y PDF de la ficha de trabajo (CA-113.1 y CA-113.4)."""
    usuario = cast(Usuario, request.user)
    pedido = get_object_or_404(Pedido.objects.select_related("cliente"), numero=numero)
    if not usuario.has_perm("flujo.ver_ficha_operativa", pedido):
        raise PermissionDenied
    try:
        contexto = contexto_ficha_operativa(pedido)
    except ValidationError as error:
        messages.error(request, " ".join(error.messages))
        return redirect("flujo:trabajo_detalle", numero=pedido.numero)
    return _responder_documento(
        request,
        "flujo/doc_ficha_trabajo.html",
        contexto,
        nombre_pdf=f"ficha-trabajo-pedido-{pedido.numero}.pdf",
        url_fallback="flujo:doc_ficha_trabajo",
        kwargs_fallback={"numero": pedido.numero},
    )


@login_required
@require_safe
def doc_boleta_operativa(request: HttpRequest, numero: int) -> HttpResponse:
    """Vista previa imprimible y PDF de la boleta operativa por pedido (CA-113.2 y CA-113.4)."""
    usuario = cast(Usuario, request.user)
    pedido = get_object_or_404(Pedido.objects.select_related("cliente"), numero=numero)
    if not usuario.has_perm("flujo.ver_boleta_operativa") or not usuario.has_perm(
        "flujo.ver_ficha_trabajo", pedido
    ):
        raise PermissionDenied
    ver_importes = usuario.has_perm("ventas.ver_importes")
    try:
        contexto = contexto_boleta_operativa(pedido, ver_importes=ver_importes)
    except ValidationError as error:
        messages.error(request, " ".join(error.messages))
        return redirect("flujo:trabajo_detalle", numero=pedido.numero)
    return _responder_documento(
        request,
        "flujo/doc_boleta_operativa.html",
        contexto,
        nombre_pdf=f"boleta-operativa-pedido-{pedido.numero}.pdf",
        url_fallback="flujo:doc_boleta_operativa",
        kwargs_fallback={"numero": pedido.numero},
    )


@login_required
@require_safe
def doc_datos_envio(request: HttpRequest, numero: int, despacho_id: int) -> HttpResponse:
    """Vista previa imprimible y PDF de los datos de envío por despacho (CA-113.3 y CA-113.4)."""
    usuario = cast(Usuario, request.user)
    pedido = get_object_or_404(Pedido.objects.select_related("cliente"), numero=numero)
    if not usuario.has_perm("flujo.ver_datos_envio") or not usuario.has_perm(
        "flujo.ver_ficha_trabajo", pedido
    ):
        raise PermissionDenied
    despacho = get_object_or_404(Despacho, pk=despacho_id, pedido=pedido)
    contexto = contexto_datos_envio(pedido, despacho)
    return _responder_documento(
        request,
        "flujo/doc_datos_envio.html",
        contexto,
        nombre_pdf=f"envio-pedido-{pedido.numero}-despacho-{despacho.pk}.pdf",
        url_fallback="flujo:doc_datos_envio",
        kwargs_fallback={"numero": pedido.numero, "despacho_id": despacho.pk},
    )
