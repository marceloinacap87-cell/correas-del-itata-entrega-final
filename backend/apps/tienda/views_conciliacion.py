"""Acción interna para cerrar la revisión de un pago de Webpay (D-37)."""

from typing import cast

from django import forms
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied, ValidationError
from django.http import Http404, HttpRequest, HttpResponse
from django.shortcuts import redirect
from django.urls import reverse
from django.views.decorators.http import require_POST

from apps.cuentas.models import MAX_MOTIVO, Usuario
from apps.ventas.models import Pedido

from .conciliacion import marcar_conciliado, puede_conciliar


class ConciliacionForm(forms.Form):
    motivo = forms.CharField(max_length=MAX_MOTIVO)


@login_required
@require_POST
def conciliar_pago(request: HttpRequest, numero: int) -> HttpResponse:
    if not puede_conciliar(request.user):
        raise PermissionDenied
    destino = (
        reverse("ventas:detalle", args=[numero])
        if request.user.has_perm("ventas.ver_bandeja")
        else f"{reverse('finanzas')}?conciliar=1"
    )
    formulario = ConciliacionForm(request.POST)
    if not formulario.is_valid():
        messages.error(request, "Indica el motivo de la conciliación.")
        return redirect(destino)
    try:
        marcar_conciliado(
            usuario=cast(Usuario, request.user),
            numero=numero,
            motivo=formulario.cleaned_data["motivo"],
        )
    except Pedido.DoesNotExist as error:
        raise Http404 from error
    except ValidationError as error:
        messages.error(request, " ".join(error.messages))
    else:
        messages.success(request, "El pago quedó conciliado y salió del aviso de la bandeja.")
    return redirect(destino)
