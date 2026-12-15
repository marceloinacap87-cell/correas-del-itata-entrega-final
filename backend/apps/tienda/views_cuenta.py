"""Mi cuenta del cliente de la tienda (HU-74): sus encargos, su estado y sus datos de entrega."""

from typing import cast

from django import forms
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.core.paginator import Paginator
from django.db.models import Sum
from django.http import Http404, HttpRequest, HttpResponse
from django.shortcuts import redirect, render
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_http_methods

from apps.cuentas.mayoristas import solicitud_pendiente_de
from apps.cuentas.models import Usuario
from apps.portal.estados import presentar
from apps.portal.views import _registrar_acceso_ajeno
from apps.ventas.models import Canal, Pedido

from .cuenta import datos_entrega, guardar_datos_entrega

POR_PAGINA = 20


class DatosEntregaForm(forms.Form):
    nombre = forms.CharField(
        label="Nombre completo",
        max_length=150,
        widget=forms.TextInput(attrs={"autocomplete": "name"}),
    )
    telefono = forms.CharField(
        label="Teléfono",
        max_length=30,
        widget=forms.TextInput(attrs={"type": "tel", "autocomplete": "tel"}),
    )
    direccion = forms.CharField(
        label="Dirección de entrega",
        max_length=200,
        widget=forms.TextInput(attrs={"autocomplete": "street-address"}),
    )
    ciudad = forms.CharField(label="Ciudad o comuna", max_length=80)


def _cliente(request: HttpRequest) -> Usuario:
    if not request.user.has_perm("tienda.ver_mi_cuenta"):
        raise PermissionDenied
    return cast(Usuario, request.user)


def _encargos(usuario: Usuario):  # type: ignore[no-untyped-def]
    """Solo los encargos de la tienda del cliente de la cuenta (nunca los de otra cuenta)."""
    if usuario.cliente_tienda_id is None:
        return Pedido.objects.none()
    return Pedido.objects.filter(cliente_id=usuario.cliente_tienda_id, canal=Canal.TIENDA)


@never_cache
@login_required
@require_http_methods(["GET", "POST"])
def mi_cuenta(request: HttpRequest) -> HttpResponse:
    usuario = _cliente(request)
    formulario = DatosEntregaForm(request.POST or None, initial=datos_entrega(usuario))
    if request.method == "POST" and formulario.is_valid():
        guardar_datos_entrega(usuario, formulario.cleaned_data)
        messages.success(request, "Guardamos tus datos de entrega.")
        return redirect("mi_cuenta")
    encargos = (
        _encargos(usuario).annotate(total_correas=Sum("lineas__cantidad")).order_by("-numero")
    )
    pagina = Paginator(encargos, POR_PAGINA).get_page(request.GET.get("pagina"))
    for pedido in pagina:
        presentar(pedido)
    return render(
        request,
        "tienda/mi_cuenta.html",
        {
            "formulario": formulario,
            "encargos": pagina,
            "page_obj": pagina,
            "solicitud_pendiente": solicitud_pendiente_de(usuario),
        },
    )


@never_cache
@login_required
def mi_encargo(request: HttpRequest, numero: int) -> HttpResponse:
    """Detalle de un encargo propio. Uno ajeno responde 404 y queda en la bitácora (CU-02)."""
    usuario = _cliente(request)
    pedido = _encargos(usuario).filter(numero=numero).first()
    if pedido is None:
        ajeno = Pedido.objects.filter(numero=numero).only("pk").first()
        if ajeno is not None:
            _registrar_acceso_ajeno(usuario, ajeno)
        raise Http404
    lineas = list(pedido.lineas.select_related("variante__producto"))
    presentar(pedido)
    return render(
        request,
        "tienda/mi_encargo.html",
        {"pedido": pedido, "lineas": lineas, "total_correas": sum(x.cantidad for x in lineas)},
    )
