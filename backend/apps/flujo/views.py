"""Vistas del flujo integrado entre secciones (HU-108 y HU-109)."""

from decimal import Decimal
from typing import cast

from django import forms
from django.contrib import messages
from django.contrib.auth.decorators import login_required, permission_required
from django.core.exceptions import ValidationError
from django.http import HttpRequest, HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.template.loader import render_to_string
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_http_methods, require_safe

from apps.catalogo.services import pesos
from apps.cuentas.models import Rol, Usuario
from apps.produccion.etiquetas import generar_pdf
from apps.ventas.models import Pedido

from .bandejas import por_atender, roles_sin_responsable
from .documentos_operativos import ESTILOS_TRAZABILIDAD
from .etapas import Etapa, etapa_de
from .responsables import responsable_de
from .tablero import actualizar_tiempo_referencia, calcular_tablero
from .trazabilidad import linea_de_tiempo


@login_required
@permission_required("flujo.ver_bandeja", raise_exception=True)
@never_cache
@require_safe
def bandeja_por_atender(request: HttpRequest) -> HttpResponse:
    """Bandeja «Por atender» de la sección correspondiente al rol activo (CA-108.1, CA-108.6)."""
    usuario = cast(Usuario, request.user)
    tareas = por_atender(usuario)
    secciones_sin_persona = (
        [Rol(rol).label for rol in roles_sin_responsable()] if usuario.rol == Rol.DUENO else []
    )
    return render(
        request,
        "flujo/por_atender.html",
        {
            "tareas": tareas,
            "rol_activo": usuario.get_rol_display(),
            "secciones_sin_persona": secciones_sin_persona,
        },
    )


@login_required
@permission_required("flujo.ver_trazabilidad", raise_exception=True)
@never_cache
@require_safe
def trazabilidad_pedido(request: HttpRequest, numero: int) -> HttpResponse:
    """Línea de tiempo completa de un pedido en HTML o PDF (HU-109, CA-109.1 a 109.6)."""
    usuario = cast(Usuario, request.user)
    pedido = get_object_or_404(
        Pedido.objects.for_user(usuario)
        .select_related("cliente", "creado_por", "aprobado_por")
        .prefetch_related("lineas"),
        numero=numero,
    )
    puede_ver_importes = bool(usuario.has_perm("ventas.ver_importes"))
    hitos = linea_de_tiempo(pedido, usuario)
    etapa_actual = etapa_de(pedido)
    responsable_etapa = responsable_de(etapa_actual.rol_responsable) if etapa_actual else None
    total_neto = (
        pesos(sum((linea.subtotal for linea in pedido.lineas.all()), Decimal(0)))
        if puede_ver_importes
        else ""
    )
    contexto = {
        "pedido": pedido,
        "hitos": hitos,
        "etapa_actual": etapa_actual,
        "responsable_etapa": responsable_etapa,
        "puede_ver_importes": puede_ver_importes,
        "total_neto": total_neto,
        "puede_ver_detalle": bool(usuario.has_perm("ventas.ver_bandeja")),
        "generado_en": timezone.localtime(),
    }
    if request.GET.get("formato") == "pdf":
        html = render_to_string("flujo/trazabilidad_pdf.html", contexto, request=request)
        pdf = generar_pdf(html, estilos=ESTILOS_TRAZABILIDAD)
        if pdf is None:
            respuesta = render(
                request, "flujo/trazabilidad_pdf.html", {**contexto, "vista_impresion": True}
            )
        else:
            respuesta = HttpResponse(pdf, content_type="application/pdf")
            respuesta["Content-Disposition"] = (
                f'inline; filename="trazabilidad-pedido-{pedido.numero}.pdf"'
            )
        respuesta["Cache-Control"] = "private, no-store"
        return respuesta
    return render(request, "flujo/trazabilidad.html", contexto)


class TiempoReferenciaForm(forms.Form):
    etapa = forms.ChoiceField(choices=Etapa.choices)
    horas = forms.IntegerField(min_value=1, max_value=8760)


@login_required
@permission_required("flujo.ver_tablero", raise_exception=True)
@never_cache
@require_http_methods(["GET", "POST"])
def tablero_flujo(request: HttpRequest) -> HttpResponse:
    """Tablero con pedidos por etapa y lista de pedidos detenidos (HU-110, CA-110.1 a 110.4)."""
    usuario = cast(Usuario, request.user)
    puede_configurar = bool(usuario.has_perm("flujo.configurar_tiempos"))
    if request.method == "POST":
        if not puede_configurar:
            from django.core.exceptions import PermissionDenied

            raise PermissionDenied
        formulario = TiempoReferenciaForm(request.POST)
        if formulario.is_valid():
            datos = formulario.cleaned_data
            try:
                tiempo = actualizar_tiempo_referencia(
                    usuario=usuario,
                    etapa=datos["etapa"],
                    horas=datos["horas"],
                )
            except ValidationError as error:
                messages.error(request, " ".join(error.messages))
            else:
                messages.success(
                    request,
                    f"Tiempo de referencia de «{tiempo.get_etapa_display()}» "
                    f"actualizado a {tiempo.horas} h.",
                )
                return redirect("flujo:tablero")
        else:
            messages.error(request, "Indica una etapa válida y una cantidad de horas mayor a 0.")

    # Una sola pasada: el resumen y los detenidos salen del mismo cálculo.
    etapas, lista_detenidos = calcular_tablero(usuario)
    return render(
        request,
        "flujo/tablero.html",
        {
            "etapas": etapas,
            "detenidos": lista_detenidos,
            "total_en_flujo": sum(e.cantidad for e in etapas),
            "total_detenidos": len(lista_detenidos),
            "puede_configurar": puede_configurar,
            "rol_activo": usuario.get_rol_display(),
        },
    )
