"""Consulta de facturas emitidas por folio, cliente y fecha de emisión."""

from django import forms
from django.contrib.auth.decorators import login_required, permission_required
from django.core.paginator import Paginator
from django.db.models import Q
from django.db.models.functions import Coalesce
from django.http import HttpRequest, HttpResponse
from django.shortcuts import render
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_safe

from apps.ventas.models import Pedido

from .models import DocumentoTributario, EstadoDocumento, TipoDocumento


class BuscarFacturasForm(forms.Form):
    folio = forms.IntegerField(label="Folio", required=False, min_value=1, max_value=2**63 - 1)
    cliente = forms.CharField(
        label="Cliente o RUT",
        required=False,
        max_length=160,
        widget=forms.TextInput(attrs={"placeholder": "Razón social o RUT"}),
    )
    mes = forms.DateField(
        label="Mes de emisión",
        required=False,
        input_formats=["%Y-%m"],
        widget=forms.DateInput(format="%Y-%m", attrs={"type": "month", "placeholder": "AAAA-MM"}),
    )
    desde = forms.DateField(
        label="Emitida desde", required=False, widget=forms.DateInput(attrs={"type": "date"})
    )
    hasta = forms.DateField(
        label="Emitida hasta", required=False, widget=forms.DateInput(attrs={"type": "date"})
    )

    def clean(self):
        datos = super().clean()
        desde, hasta, mes = datos.get("desde"), datos.get("hasta"), datos.get("mes")
        if desde and hasta and desde > hasta:
            self.add_error("hasta", "La fecha final debe ser igual o posterior a la inicial.")
        if mes and (desde or hasta):
            self.add_error("mes", "Elige un mes o usa las fechas Desde y Hasta.")
        return datos


@login_required
@permission_required("facturacion.gestionar_documentos", raise_exception=True)
@never_cache
@require_safe
def buscar_facturas(request: HttpRequest) -> HttpResponse:
    formulario = BuscarFacturasForm(request.GET)
    documentos = DocumentoTributario.objects.filter(
        tipo=TipoDocumento.FACTURA, estado=EstadoDocumento.EMITIDO, folio__gt=0
    ).filter(
        Q(despacho__isnull=True) | Q(despacho__pedido__in=Pedido.objects.for_user(request.user))
    )

    if formulario.is_valid():
        datos = formulario.cleaned_data
        if datos["folio"]:
            documentos = documentos.filter(folio=datos["folio"])
        if datos["cliente"]:
            nombre = datos["cliente"]
            rut = nombre.replace(".", "")
            documentos = documentos.filter(
                Q(cliente__razon_social__icontains=nombre)
                | Q(cliente__rut__icontains=rut)
                | Q(despacho__pedido__cliente__razon_social__icontains=nombre)
                | Q(despacho__pedido__cliente__rut__icontains=rut)
            )
        if mes := datos["mes"]:
            documentos = documentos.filter(
                fecha_emision__year=mes.year, fecha_emision__month=mes.month
            )
        if desde := datos["desde"]:
            documentos = documentos.filter(fecha_emision__gte=desde)
        if hasta := datos["hasta"]:
            documentos = documentos.filter(fecha_emision__lte=hasta)
    else:
        documentos = documentos.none()

    documentos = (
        documentos.select_related("despacho__pedido")
        .annotate(
            cliente_nombre=Coalesce(
                "despacho__pedido__cliente__razon_social", "cliente__razon_social"
            ),
            cliente_rut=Coalesce("despacho__pedido__cliente__rut", "cliente__rut"),
        )
        .order_by("-fecha_emision", "-folio", "-pk")
    )
    return render(
        request,
        "facturacion/buscar.html",
        {
            "formulario": formulario,
            "pagina": Paginator(documentos, 25).get_page(request.GET.get("pagina")),
        },
    )
