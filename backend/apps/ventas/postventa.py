"""Trazabilidad de reclamos y eventos comunicados por el courier."""

from typing import Any, cast
from uuid import uuid4

from django import forms
from django.contrib import messages
from django.contrib.auth.decorators import login_required, permission_required
from django.db import transaction
from django.db.models import Sum
from django.http import HttpRequest, HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_http_methods

from apps.cuentas.models import Usuario
from apps.cuentas.services import registrar
from apps.facturacion.models import DocumentoTributario, EstadoDocumento

from .models import (
    Despacho,
    EstadoDespacho,
    EventoCourier,
    LineaDespacho,
    MedioDespacho,
    Pedido,
    ReclamoEntrega,
)

ESTADOS_COURIER = [
    ("admitido", "Admitido por el courier"),
    ("en_transito", "En tránsito"),
    ("en_reparto", "En reparto"),
    ("entregado", "Informado como entregado"),
    ("incidencia", "Incidencia"),
    ("retornado", "Retornado"),
]


class ReclamoForm(forms.Form):
    linea = forms.ModelChoiceField(queryset=LineaDespacho.objects.none(), label="Lote entregado")
    documento = forms.ModelChoiceField(queryset=DocumentoTributario.objects.none(), required=False)
    tipo = forms.ChoiceField(choices=ReclamoEntrega.Tipo.choices)
    cantidad = forms.IntegerField(min_value=1)
    motivo = forms.CharField(max_length=200)
    clave = forms.UUIDField(widget=forms.HiddenInput, initial=uuid4)

    def __init__(self, *args: Any, despacho: Despacho, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        self.fields["linea"].queryset = despacho.lineas.select_related("lote")  # type: ignore[attr-defined]
        self.fields["linea"].label_from_instance = lambda linea: str(linea.lote)  # type: ignore[attr-defined]
        documento = self.fields["documento"]
        assert isinstance(documento, forms.ModelChoiceField)
        documento.queryset = despacho.documentos.filter(estado=EstadoDocumento.EMITIDO)


class ResolverForm(forms.Form):
    reclamo = forms.IntegerField(min_value=1, widget=forms.HiddenInput)
    resultado = forms.ChoiceField(choices=ReclamoEntrega.Resultado.choices)
    resolucion = forms.CharField(label="Resolución del reclamo", max_length=200)


class CourierForm(forms.Form):
    empresa = forms.CharField(label="Empresa de courier", max_length=80)
    seguimiento = forms.CharField(label="Número de seguimiento", max_length=60)
    estado = forms.ChoiceField(choices=ESTADOS_COURIER)
    clave = forms.UUIDField(widget=forms.HiddenInput, initial=uuid4)


@login_required
@permission_required("ventas.registrar_despacho", raise_exception=True)
@require_http_methods(["GET", "POST"])
def reclamos(request: HttpRequest, numero: int, despacho_id: int) -> HttpResponse:
    usuario = cast(Usuario, request.user)
    despacho = get_object_or_404(
        Despacho,
        pk=despacho_id,
        pedido__numero=numero,
        estado=EstadoDespacho.ENTREGADO,
    )
    formulario = ReclamoForm(request.POST or None, despacho=despacho)
    if request.method == "POST":
        with transaction.atomic():
            Pedido.objects.select_for_update().get(pk=despacho.pedido_id)
            if request.POST.get("accion") == "resolver":
                resolver = ResolverForm(request.POST)
                if resolver.is_valid():
                    fila = get_object_or_404(
                        ReclamoEntrega,
                        pk=resolver.cleaned_data["reclamo"],
                        linea__despacho=despacho,
                    )
                    if fila.resuelto_en is None:
                        resultado = resolver.cleaned_data["resultado"]
                        if (
                            resultado == ReclamoEntrega.Resultado.ACEPTADO
                            and fila.tipo == ReclamoEntrega.Tipo.DEVOLUCION
                        ):
                            devuelto = fila.linea.reclamos.filter(
                                tipo=fila.tipo,
                                resultado=resultado,
                            ).aggregate(total=Sum("cantidad", default=0))["total"]
                            if devuelto + fila.cantidad > fila.linea.cantidad:
                                messages.error(
                                    request, "La devolución supera el saldo entregado del lote."
                                )
                                return redirect(
                                    "ventas:reclamos", numero=numero, despacho_id=despacho_id
                                )
                        fila.resultado = resultado
                        fila.resolucion = resolver.cleaned_data["resolucion"]
                        fila.resuelto_en = timezone.now()
                        fila.save(update_fields=["resultado", "resolucion", "resuelto_en"])
                        registrar(usuario, "resolver_reclamo", fila, fila.resolucion)
                    return redirect("ventas:reclamos", numero=numero, despacho_id=despacho_id)
            elif formulario.is_valid():
                datos = formulario.cleaned_data
                linea = datos["linea"]
                existente = ReclamoEntrega.objects.filter(clave=datos["clave"]).first()
                if existente:
                    if existente.linea_id == linea.pk and existente.usuario_id == usuario.pk:
                        return redirect("ventas:reclamos", numero=numero, despacho_id=despacho_id)
                    formulario.add_error(None, "La clave ya pertenece a otro reclamo.")
                elif datos["cantidad"] > linea.cantidad:
                    formulario.add_error(
                        "cantidad", "El reclamo supera la cantidad entregada del lote."
                    )
                else:
                    fila = ReclamoEntrega.objects.create(usuario=usuario, **datos)
                    registrar(usuario, "registrar_reclamo", fila, fila.motivo)
                    return redirect("ventas:reclamos", numero=numero, despacho_id=despacho_id)
    filas = (
        ReclamoEntrega.objects.filter(linea__despacho=despacho)
        .select_related("documento", "linea__lote")
        .order_by("-pk")
    )
    return render(
        request,
        "ventas/reclamos.html",
        {
            "despacho": despacho,
            "numero": numero,
            "formulario": formulario,
            "filas": filas,
        },
    )


@login_required
@permission_required("ventas.registrar_despacho", raise_exception=True)
@require_http_methods(["GET", "POST"])
def courier(request: HttpRequest, numero: int, despacho_id: int) -> HttpResponse:
    usuario = cast(Usuario, request.user)
    despacho = get_object_or_404(
        Despacho, pk=despacho_id, pedido__numero=numero, medio=MedioDespacho.COURIER
    )
    formulario = CourierForm(request.POST or None, initial={"seguimiento": despacho.seguimiento})
    if request.method == "POST" and formulario.is_valid():
        datos = formulario.cleaned_data
        with transaction.atomic():
            Pedido.objects.select_for_update().get(pk=despacho.pedido_id)
            despacho.refresh_from_db()
            evento, creado = EventoCourier.objects.get_or_create(
                clave=datos["clave"],
                defaults={**datos, "despacho": despacho, "usuario": usuario},
            )
            if (
                evento.despacho_id,
                evento.usuario_id,
                evento.empresa,
                evento.seguimiento,
                evento.estado,
            ) != (
                despacho.pk,
                usuario.pk,
                datos["empresa"],
                datos["seguimiento"],
                datos["estado"],
            ):
                formulario.add_error(None, "La clave ya pertenece a otro evento.")
            else:
                if creado:
                    despacho.seguimiento = evento.seguimiento
                    despacho.save(update_fields=["seguimiento"])
                    registrar(usuario, "registrar_evento_courier", evento, evento.estado)
                return redirect("ventas:courier", numero=numero, despacho_id=despacho_id)
    return render(
        request,
        "operacion.html",
        {
            "titulo": f"Seguimiento del despacho {despacho.pk}",
            "formulario": formulario,
            "volver": reverse("ventas:despachos", args=[numero]),
            "descripcion": (
                "Registra el estado informado por el courier. Confirma la entrega en Despachos."
            ),
            "columnas": ["Courier", "Seguimiento", "Estado informado", "Fecha"],
            "filas": [
                (
                    e.empresa,
                    e.seguimiento,
                    dict(ESTADOS_COURIER).get(e.estado, e.estado),
                    e.creado_en,
                )
                for e in despacho.eventos_courier.order_by("-pk")[:50]
            ],
        },
    )
