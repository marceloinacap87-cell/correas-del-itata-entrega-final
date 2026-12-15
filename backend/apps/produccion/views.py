"""Bandeja, detalle y confirmación de órdenes de trabajo."""

from datetime import datetime
from decimal import Decimal
from typing import Any, cast
from uuid import uuid4

from django import forms
from django.contrib import messages
from django.contrib.auth.decorators import login_required, permission_required
from django.core.exceptions import ValidationError
from django.core.paginator import Paginator
from django.db.models import Q, Sum
from django.http import Http404, HttpRequest, HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.template.loader import render_to_string
from django.views.decorators.http import require_http_methods, require_POST, require_safe

from apps.cuentas.models import Rol, Usuario
from apps.cuentas.services import registrar
from apps.inventario.models import MovimientoInventario, Reserva, TipoMovimiento
from apps.ventas.models import Pedido

from .etiquetas import generar_pdf, qr_lote
from .models import Lote, OrdenTrabajo, RegistroAvance, ResolucionDefecto, TipoAvance
from .services import generar_orden, limite_lote, proponer_lotes, tiene_reserva_incompleta


class OrdenForm(forms.Form):
    maximo = forms.IntegerField(label="Máximo de correas por lote", min_value=1)
    clave = forms.UUIDField(widget=forms.HiddenInput, initial=uuid4)


@login_required
@permission_required("produccion.ver_ordenes", raise_exception=True)
@require_safe
def bandeja(request: HttpRequest) -> HttpResponse:
    ordenes = OrdenTrabajo.objects.select_related("pedido").order_by("-numero")
    pagina = Paginator(ordenes, 25).get_page(request.GET.get("pagina"))
    return render(request, "produccion/bandeja.html", {"pagina": pagina})


@login_required
@permission_required("produccion.ver_ordenes", raise_exception=True)
@require_safe
def detalle(request: HttpRequest, numero: int) -> HttpResponse:
    orden = get_object_or_404(
        OrdenTrabajo.objects.select_related("pedido", "creada_por"), numero=numero
    )
    lotes = orden.lotes.select_related("linea_pedido__variante__producto").annotate(
        descartadas=Sum(
            "defectos__cantidad",
            filter=Q(defectos__resolucion=ResolucionDefecto.DESCARTAR),
            default=0,
        )
    )
    return render(request, "produccion/detalle.html", {"orden": orden, "lotes": lotes})


def _duracion(inicio: datetime | None, termino: datetime | None) -> str:
    if inicio is None or termino is None or termino < inicio:
        return ""
    minutos = int((termino - inicio).total_seconds() // 60)
    horas, resto = divmod(minutos, 60)
    return f"{horas} h {resto} min" if horas else f"{resto} min"


def _por_estacion(avances: list[RegistroAvance]) -> list[dict[str, Any]]:
    """Primer inicio, último término, duración y correas terminadas en cada estación."""
    filas: dict[int, dict[str, Any]] = {}
    for avance in avances:
        fila = filas.setdefault(
            avance.estacion_id,
            {"estacion": avance.estacion, "inicio": None, "termino": None, "terminadas": 0},
        )
        if avance.tipo == TipoAvance.INICIO and fila["inicio"] is None:
            fila["inicio"] = avance.ocurrido_en
        elif avance.tipo == TipoAvance.TERMINO:
            fila["termino"] = avance.ocurrido_en
            fila["terminadas"] += avance.cantidad
    for fila in filas.values():
        fila["duracion"] = _duracion(fila["inicio"], fila["termino"])
    return sorted(filas.values(), key=lambda fila: (fila["estacion"].orden, fila["estacion"].pk))


def _consumos(avances: list[RegistroAvance]) -> list[tuple[Any, Decimal]]:
    """Material consumido por los términos de corte del lote (reserva y stock libre)."""
    referencias = [
        referencia
        for avance in avances
        if avance.tipo == TipoAvance.TERMINO
        for referencia in (
            f"Avance de corte {avance.pk}",
            f"Avance de corte {avance.pk} (stock libre)",
        )
    ]
    totales: dict[int, tuple[Any, Decimal]] = {}
    for movimiento in (
        MovimientoInventario.objects.filter(tipo=TipoMovimiento.CONSUMO, referencia__in=referencias)
        .select_related("material")
        .order_by("material_id", "pk")
    ):
        material, total = totales.get(movimiento.material_id, (movimiento.material, Decimal(0)))
        totales[movimiento.material_id] = (material, total - movimiento.cantidad)
    return list(totales.values())


@login_required
@permission_required("produccion.ver_ordenes", raise_exception=True)
@require_safe
def historial_lote(request: HttpRequest, numero: int, posicion: int) -> HttpResponse:
    lote = get_object_or_404(
        Lote.objects.select_related("orden__pedido__cliente", "linea_pedido__variante__producto"),
        orden__numero=numero,
        posicion=posicion,
    )
    linea = str(lote.linea_pedido_id)
    avances = list(lote.avances.select_related("estacion", "usuario").order_by("ocurrido_en", "pk"))
    materiales = [
        (reserva.material, reserva.distribucion[linea][1])
        for reserva in Reserva.objects.filter(
            pedido_id=lote.orden.pedido_id, distribucion__has_key=linea
        ).select_related("material")
    ]
    return render(
        request,
        "produccion/historial_lote.html",
        {
            "lote": lote,
            "materiales": materiales,
            "avances": avances,
            "estaciones": _por_estacion(avances),
            "consumos": _consumos(avances),
            "defectos": lote.defectos.select_related("estacion", "movimiento__material").order_by(
                "ocurrido_en", "pk"
            ),
            "despachos": lote.lineadespacho_set.select_related("despacho").order_by(
                "despacho__fecha", "pk"
            ),
        },
    )


@login_required
@permission_required("produccion.ver_ordenes", raise_exception=True)
@require_POST
def etiqueta(request: HttpRequest, numero: int, posicion: int) -> HttpResponse:
    lote = get_object_or_404(
        Lote.objects.select_related("orden__pedido", "linea_pedido__variante__producto"),
        orden__numero=numero,
        posicion=posicion,
    )
    contexto = {"lote": lote, "qr": qr_lote(str(lote.codigo_qr))}
    html = render_to_string("produccion/etiqueta.html", contexto)
    pdf = generar_pdf(html)
    if pdf is None:
        respuesta = render(
            request, "produccion/etiqueta.html", {**contexto, "vista_impresion": True}
        )
    else:
        respuesta = HttpResponse(pdf, content_type="application/pdf")
        respuesta["Content-Disposition"] = f'inline; filename="ot-{numero}-lote-{posicion}.pdf"'
    respuesta["Cache-Control"] = "private, no-store"
    registrar(cast(Usuario, request.user), "emitir_etiqueta_lote", lote)
    return respuesta


@login_required
@permission_required("produccion.generar_orden", raise_exception=True)
@require_http_methods(["GET", "POST"])
def preparar(request: HttpRequest, numero_pedido: int) -> HttpResponse:
    pedido = get_object_or_404(Pedido.objects.for_user(request.user), numero=numero_pedido)
    existente = OrdenTrabajo.objects.filter(pedido=pedido).first()
    if request.method == "GET" and existente is not None:
        return redirect("produccion:detalle", numero=existente.numero)
    maximo = limite_lote()
    formulario = OrdenForm(
        request.POST if request.method == "POST" else None, initial={"maximo": maximo}
    )
    propuesta = []
    try:
        if request.method == "GET":
            propuesta = proponer_lotes(pedido, maximo)
        elif formulario.is_valid():
            maximo = formulario.cleaned_data["maximo"]
            if request.POST.get("accion") == "generar":
                orden = generar_orden(
                    usuario=cast(Usuario, request.user),
                    numero_pedido=numero_pedido,
                    maximo=maximo,
                    clave=formulario.cleaned_data["clave"],
                    sin_reserva_completa=request.POST.get("sin_reserva_completa")
                    in ("true", "on", "1"),
                    motivo=request.POST.get("motivo", ""),
                )
                messages.success(request, "Orden de trabajo disponible.")
                return redirect("produccion:detalle", numero=orden.numero)
            propuesta = proponer_lotes(pedido, maximo)
    except Pedido.DoesNotExist as error:
        raise Http404 from error
    except ValidationError as error:
        if formulario.is_bound:
            formulario.add_error(None, error)
        else:
            messages.error(request, " ".join(error.messages))
    return render(
        request,
        "produccion/preparar.html",
        {
            "pedido": pedido,
            "formulario": formulario,
            "propuesta": propuesta,
            "maximo": maximo,
            "reserva_incompleta": tiene_reserva_incompleta(pedido),
            "es_dueno": getattr(request.user, "rol", None) == Rol.DUENO,
        },
    )
