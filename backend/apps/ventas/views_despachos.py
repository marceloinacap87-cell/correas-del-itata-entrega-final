"""Pantalla de despachos y confirmación de entregas."""

import re
from typing import cast
from uuid import uuid4

from django import forms
from django.contrib import messages
from django.contrib.auth.decorators import login_required, permission_required
from django.core.exceptions import ValidationError
from django.core.paginator import Paginator
from django.http import Http404, HttpRequest, HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_http_methods, require_POST

from apps.cuentas.models import Usuario

from .despachos import (
    estados_despachables,
    registrar_despacho,
    resolver_despacho,
    saldos_despacho,
)
from .models import Despacho, EstadoDespacho, MedioDespacho, OrigenAtencion, Pedido

PERMISO = "ventas.registrar_despacho"
PREFIJO_LOTE = "lote_"
PREFIJO_LINEA = "linea_"


class DespachoForm(forms.Form):
    medio = forms.ChoiceField(label="Medio de entrega", choices=MedioDespacho.choices)
    bultos = forms.IntegerField(min_value=1, max_value=32767, initial=1)
    guia = forms.CharField(label="Referencia de guía", max_length=60, required=False)
    seguimiento = forms.CharField(max_length=60, required=False)
    clave = forms.UUIDField(widget=forms.HiddenInput, initial=uuid4)


class ResultadoDespachoForm(forms.Form):
    estado = forms.ChoiceField(
        choices=[
            (EstadoDespacho.ENTREGADO, "Entregado"),
            (EstadoDespacho.FALLIDO, "Entrega fallida"),
        ]
    )
    motivo = forms.CharField(max_length=200, required=False)


@login_required
@permission_required(PERMISO, raise_exception=True)
@require_http_methods(["GET", "POST"])
def despachos(request: HttpRequest, numero: int) -> HttpResponse:
    pedido = get_object_or_404(Pedido.objects.for_user(request.user), numero=numero)
    es_stock_pt = pedido.origen_atencion == OrigenAtencion.STOCK_PT
    prefijo = PREFIJO_LINEA if es_stock_pt else PREFIJO_LOTE
    patron = r"linea_[1-9][0-9]{0,18}" if es_stock_pt else r"lote_[1-9][0-9]{0,18}"
    saldos = saldos_despacho(pedido)
    pagina = Paginator(saldos, 25).get_page(request.GET.get("pagina"))
    formulario = DespachoForm(request.POST if request.method == "POST" else None)
    nombres = {f"{prefijo}{saldo.item_id}" for saldo in pagina}
    nombres.update(clave for clave in request.POST if re.fullmatch(patron, clave))
    for nombre in nombres:
        formulario.fields[nombre] = forms.IntegerField(min_value=0, required=False)
    if request.method == "POST" and formulario.is_valid():
        datos = formulario.cleaned_data
        cantidades = {
            int(nombre[len(prefijo) :]): datos[nombre] for nombre in nombres if datos[nombre]
        }
        try:
            registrar_despacho(
                usuario=cast(Usuario, request.user),
                numero=numero,
                cantidades=cantidades,
                medio=datos["medio"],
                bultos=datos["bultos"],
                guia=datos["guia"],
                seguimiento=datos["seguimiento"],
                clave=datos["clave"],
            )
        except Pedido.DoesNotExist as error:
            raise Http404 from error
        except ValidationError as error:
            formulario.add_error(None, error)
        else:
            messages.success(request, "Despacho registrado.")
            return redirect("ventas:despachos", numero=numero)
    filas = [(saldo, formulario[f"{prefijo}{saldo.item_id}"]) for saldo in pagina]
    lineas = list(pedido.lineas.all())
    entregadas = sum(linea.cantidad_entregada for linea in lineas)
    # La plantilla imprime la variante de cada línea (su __str__ usa el producto): se precarga
    # para no hacer dos consultas por línea del historial.
    historial = pedido.despachos.prefetch_related(
        "lineas__lote", "lineas__linea_pedido__variante__producto"
    ).order_by("-pk")
    return render(
        request,
        "ventas/despachos.html",
        {
            "pedido": pedido,
            "formulario": formulario,
            "filas": filas,
            "pagina": pagina,
            "puede_enviar": pedido.estado in estados_despachables(pedido)
            and any(s.disponibles for s in saldos),
            "es_stock_pt": es_stock_pt,
            "terminadas": sum(s.terminadas for s in saldos),
            "recibidas": sum(s.recibidas for s in saldos),
            "entregadas": entregadas,
            "pendientes": sum(linea.cantidad for linea in lineas) - entregadas,
            "historial": historial,
        },
    )


@login_required
@permission_required(PERMISO, raise_exception=True)
@require_POST
def resolver(request: HttpRequest, numero: int, despacho_id: int) -> HttpResponse:
    formulario = ResultadoDespachoForm(request.POST)
    if formulario.is_valid():
        try:
            resolver_despacho(
                usuario=cast(Usuario, request.user),
                numero=numero,
                despacho_id=despacho_id,
                **formulario.cleaned_data,
            )
        except (Pedido.DoesNotExist, Despacho.DoesNotExist) as error:
            raise Http404 from error
        except ValidationError as error:
            messages.error(request, " ".join(error.messages))
        else:
            messages.success(request, "Resultado del despacho registrado.")
    else:
        messages.error(request, "Revisa el estado y el motivo del despacho.")
    return redirect("ventas:despachos", numero=numero)
