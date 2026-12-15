"""Bodega de productos terminados: saldos y registro de entradas o ajustes."""

from typing import Any, cast
from uuid import uuid4

from django import forms
from django.contrib import messages
from django.contrib.auth.decorators import login_required, permission_required
from django.core.exceptions import PermissionDenied, ValidationError
from django.core.paginator import Paginator
from django.http import HttpRequest, HttpResponse
from django.shortcuts import redirect, render

from apps.catalogo.models import Variante
from apps.cuentas.models import Usuario

from .models import MovimientoProductoTerminado, StockProductoTerminado, TipoMovimientoPT
from .productos_terminados import registrar_movimiento_pt

TIPOS_BODEGA = [
    (TipoMovimientoPT.ENTRADA_INICIAL, "Carga inicial"),
    (TipoMovimientoPT.ENTRADA_PRODUCCION, "Entrada de producción"),
    (TipoMovimientoPT.DEVOLUCION, "Devolución a bodega"),
]


class MovimientoPTForm(forms.Form):
    variante = forms.ModelChoiceField(
        label="Producto y variante",
        queryset=Variante.objects.filter(activa=True).select_related("producto"),
    )
    tipo = forms.ChoiceField(label="Tipo de movimiento", choices=TIPOS_BODEGA)
    cantidad = forms.IntegerField(
        label="Cantidad (unidades)",
        help_text=(
            "Positivo para cargas, entradas o devoluciones. "
            "En un ajuste, usa signo positivo o negativo."
        ),
    )
    motivo = forms.CharField(
        label="Motivo",
        required=False,
        max_length=200,
        help_text="Obligatorio para ajustes.",
    )
    referencia = forms.CharField(label="Referencia", required=False, max_length=60)
    clave = forms.UUIDField(widget=forms.HiddenInput, initial=uuid4)

    def __init__(self, *args: Any, puede_ajustar: bool = False, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        opciones = list(TIPOS_BODEGA)
        if puede_ajustar:
            opciones.append((TipoMovimientoPT.AJUSTE, "Ajuste"))
        campo_tipo = cast(forms.ChoiceField, self.fields["tipo"])
        campo_tipo.choices = opciones


def _saldos_pt() -> list[dict[str, Any]]:
    variantes = list(
        Variante.objects.filter(activa=True)
        .select_related("producto")
        .order_by("producto__codigo", "color", "largo_cm")
    )
    stocks = {
        s.variante_id: s
        for s in StockProductoTerminado.objects.filter(variante_id__in=[v.pk for v in variantes])
    }
    filas: list[dict[str, Any]] = []
    for variante in variantes:
        stock = stocks.get(variante.pk)
        fisico = stock.stock_fisico if stock is not None else 0
        reservado = stock.stock_reservado if stock is not None else 0
        filas.append(
            {
                "variante": variante,
                "fisico": fisico,
                "reservado": reservado,
                "disponible": max(0, fisico - reservado),
            }
        )
    return filas


@login_required
@permission_required("inventario.registrar_movimiento", raise_exception=True)
def productos_terminados(request: HttpRequest) -> HttpResponse:
    usuario = cast(Usuario, request.user)
    puede_ajustar = bool(usuario.has_perm("inventario.aprobar_ajuste"))
    formulario = MovimientoPTForm(
        request.POST if request.method == "POST" else None,
        puede_ajustar=puede_ajustar,
    )
    if request.method == "POST" and formulario.is_valid():
        datos = formulario.cleaned_data
        try:
            registrar_movimiento_pt(
                usuario=usuario,
                variante=datos["variante"],
                tipo=datos["tipo"],
                cantidad=datos["cantidad"],
                referencia=datos["referencia"],
                motivo=datos["motivo"],
                clave=datos["clave"],
            )
        except PermissionDenied:
            formulario.add_error("tipo", "Solo el dueño puede registrar ajustes de stock.")
        except ValidationError as error:
            formulario.add_error(None, error)
        else:
            messages.success(request, "El movimiento de producto terminado quedó registrado.")
            return redirect("inventario_terminados")
    movimientos = MovimientoProductoTerminado.objects.select_related(
        "variante__producto", "usuario"
    ).order_by("-creado_en", "-id")
    pagina = Paginator(movimientos, 30).get_page(request.GET.get("pagina"))
    return render(
        request,
        "inventario/productos_terminados.html",
        {
            "saldos": _saldos_pt(),
            "formulario": formulario,
            "movimientos": pagina,
            "puede_ajustar": puede_ajustar,
        },
    )
