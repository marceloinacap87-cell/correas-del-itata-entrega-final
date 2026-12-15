"""Pantalla /bodega/recepciones/ para recibir correas terminadas por lote (HU-106, T16.10)."""

from typing import cast
from uuid import uuid4

from django import forms
from django.contrib import messages
from django.contrib.auth.decorators import login_required, permission_required
from django.core.exceptions import ValidationError
from django.db.models import Sum
from django.http import Http404, HttpRequest, HttpResponse
from django.shortcuts import redirect, render
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_http_methods

from apps.cuentas.models import Usuario
from apps.ventas.models import EstadoPedido

from .models import Lote, MotivoDiferenciaRecepcion, RecepcionLote
from .recepciones import recibir_lote, terminadas_por_lote


class RecepcionLoteForm(forms.Form):
    lote = forms.IntegerField(min_value=1, widget=forms.HiddenInput)
    conformes = forms.IntegerField(label="Correas conformes")
    diferencia = forms.IntegerField(label="Diferencia", initial=0, required=False)
    motivo_diferencia = forms.ChoiceField(
        label="Motivo de la diferencia",
        choices=[("", "Sin diferencia"), *MotivoDiferenciaRecepcion.choices],
        required=False,
    )
    motivo = forms.CharField(label="Observación o motivo", max_length=200, required=False)
    corrige = forms.IntegerField(min_value=1, required=False, widget=forms.HiddenInput)
    clave = forms.UUIDField(widget=forms.HiddenInput, initial=uuid4)


@login_required
@permission_required("produccion.recibir_lote", raise_exception=True)
@never_cache
@require_http_methods(["GET", "POST"])
def recepciones(request: HttpRequest) -> HttpResponse:
    usuario = cast(Usuario, request.user)
    if request.method == "POST":
        formulario = RecepcionLoteForm(request.POST)
        if formulario.is_valid():
            datos = formulario.cleaned_data
            try:
                recepcion = recibir_lote(
                    usuario=usuario,
                    lote_id=datos["lote"],
                    conformes=datos["conformes"],
                    diferencia=datos.get("diferencia") or 0,
                    motivo_diferencia=datos.get("motivo_diferencia") or "",
                    motivo=datos.get("motivo") or "",
                    corrige_id=datos.get("corrige"),
                    clave=datos["clave"],
                )
            except Lote.DoesNotExist as error:
                raise Http404 from error
            except ValidationError as error:
                messages.error(request, " ".join(error.messages))
            else:
                messages.success(
                    request,
                    f"Recepción registrada para el lote {recepcion.lote}: "
                    f"{recepcion.conformes} correas conformes.",
                )
                return redirect("recepciones_bodega")
        else:
            messages.error(request, "Revisa las cantidades y el motivo de la recepción.")

    lotes_activos = list(
        Lote.objects.filter(
            orden__pedido__estado__in=(
                EstadoPedido.EN_PRODUCCION,
                EstadoPedido.PARCIALMENTE_DESPACHADO,
            )
        )
        .select_related(
            "orden__pedido__cliente",
            "linea_pedido__variante__producto",
        )
        .order_by("orden__numero", "posicion")
    )
    terminadas = terminadas_por_lote(lotes_activos)
    acumulados = {
        fila["lote_id"]: (int(fila["conf"] or 0), int(fila["dif"] or 0))
        for fila in RecepcionLote.objects.filter(lote__in=lotes_activos)
        .values("lote_id")
        .annotate(conf=Sum("conformes"), dif=Sum("diferencia"))
    }
    por_recibir = []
    for lote in lotes_activos:
        term = terminadas.get(lote.pk, 0)
        if term <= 0:
            continue
        conf, dif = acumulados.get(lote.pk, (0, 0))
        pendientes = max(0, term - (conf + dif))
        if pendientes > 0:
            por_recibir.append(
                {
                    "lote": lote,
                    "terminadas": term,
                    "recibidas": conf,
                    "diferencia": dif,
                    "pendientes": pendientes,
                    "clave": uuid4(),
                }
            )

    historial = RecepcionLote.objects.select_related(
        "lote__orden__pedido__cliente",
        "lote__linea_pedido__variante__producto",
        "usuario",
        "defecto",
        "corrige",
    ).order_by("-creada_en", "-pk")[:30]
    return render(
        request,
        "produccion/recepciones.html",
        {
            "por_recibir": por_recibir,
            "historial": historial,
            "motivos_diferencia": MotivoDiferenciaRecepcion.choices,
        },
    )
