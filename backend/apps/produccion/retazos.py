from decimal import Decimal
from typing import cast
from uuid import UUID, uuid4

from django import forms
from django.contrib.auth.decorators import login_required, permission_required
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction
from django.http import HttpRequest, HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views.decorators.http import require_http_methods

from apps.cuentas.models import Usuario
from apps.cuentas.services import registrar
from apps.planificacion.models import Estacion
from apps.ventas.models import Pedido

from .avances import puede_operar_estacion
from .models import Lote, Retazo, TipoAvance


class RetazoForm(forms.Form):
    cantidad = forms.DecimalField(
        label="Superficie aprovechable (cm²)",
        min_value=Decimal("0.01"),
        max_digits=10,
        decimal_places=2,
    )
    destino = forms.CharField(max_length=120)
    clave = forms.UUIDField(widget=forms.HiddenInput, initial=uuid4)


def _corte(lote: Lote, usuario: Usuario) -> Estacion:
    estaciones = Estacion.objects.filter(activa=True)
    if lote.orden.estacion_corte_id:
        estaciones = estaciones.filter(pk=lote.orden.estacion_corte_id)
    corte = estaciones.first()
    if corte is None or not puede_operar_estacion(usuario, corte):
        raise PermissionDenied
    return corte


@login_required
@permission_required("produccion.registrar_avance", raise_exception=True)
@require_http_methods(["GET", "POST"])
def retazos(request: HttpRequest, codigo: UUID) -> HttpResponse:
    usuario = cast(Usuario, request.user)
    lote = get_object_or_404(Lote.objects.select_related("orden"), codigo_qr=codigo)
    corte = _corte(lote, usuario)
    formulario = RetazoForm(request.POST or None)
    if request.method == "POST" and formulario.is_valid():
        datos = formulario.cleaned_data
        try:
            with transaction.atomic():
                Pedido.objects.select_for_update().get(pk=lote.orden.pedido_id)
                if not lote.avances.filter(estacion=corte, tipo=TipoAvance.INICIO).exists():
                    raise ValidationError("Registra el inicio del corte antes de guardar retazos.")
                retazo, creado = Retazo.objects.get_or_create(
                    clave=datos["clave"],
                    defaults={
                        "lote": lote,
                        "usuario": usuario,
                        "cantidad": datos["cantidad"],
                        "destino": datos["destino"],
                    },
                )
                if (retazo.lote_id, retazo.usuario_id, retazo.cantidad, retazo.destino) != (
                    lote.pk,
                    usuario.pk,
                    datos["cantidad"],
                    datos["destino"],
                ):
                    raise ValidationError("La clave ya pertenece a otro retazo.")
                if creado:
                    registrar(usuario, "registrar_retazo", retazo, retazo.destino)
        except ValidationError as error:
            formulario.add_error(None, error)
        else:
            return redirect("produccion:retazos", codigo=codigo)
    return render(
        request,
        "operacion.html",
        {
            "titulo": f"Retazos del lote {lote.posicion}",
            "formulario": formulario,
            "volver": reverse("produccion:taller_lote", args=[codigo]),
            "columnas": ["Superficie (cm²)", "Destino", "Fecha"],
            "filas": [
                (fila.cantidad, fila.destino, fila.creado_en)
                for fila in lote.retazos.order_by("-pk")[:50]
            ],
        },
    )
