"""Formulario y vista previa de facturación por período mensual (HU-92) y por rango (HU-114)."""

from datetime import date, timedelta
from typing import Any, cast
from urllib.parse import urlencode
from uuid import uuid4

from django import forms
from django.conf import settings
from django.contrib import messages
from django.contrib.auth.decorators import login_required, permission_required
from django.core.exceptions import ValidationError
from django.db.models import Exists, OuterRef
from django.http import HttpRequest, HttpResponse
from django.shortcuts import redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_http_methods

from apps.cuentas.models import Usuario
from apps.ventas.models import Cliente, TipoCliente

from .exportaciones import PeriodoForm
from .models import DocumentoTributario, EstadoDocumento, TipoDocumento
from .periodo import (
    MAX_REFERENCIAS,
    PERMISO,
    despachos_facturables_mes,
    despachos_facturables_rango,
    emitir_factura_periodo,
    plazo_emision,
    previsualizar_seleccion,
    previsualizar_seleccion_rango,
)


class FacturaPeriodoForm(PeriodoForm):
    cliente = forms.ModelChoiceField(
        queryset=Cliente.objects.filter(tipo=TipoCliente.EMPRESA).order_by("razon_social")
    )


class FacturaRangoForm(forms.Form):
    cliente = forms.ModelChoiceField(
        label="Cliente empresa",
        queryset=Cliente.objects.filter(tipo=TipoCliente.EMPRESA).order_by("razon_social"),
    )
    desde = forms.DateField(
        label="Entrega confirmada desde",
        widget=forms.DateInput(attrs={"type": "date"}),
    )
    hasta = forms.DateField(
        label="Entrega confirmada hasta",
        widget=forms.DateInput(attrs={"type": "date"}),
    )

    def clean(self) -> dict[str, Any]:
        datos = super().clean() or {}
        desde = datos.get("desde")
        hasta = datos.get("hasta")
        if desde and hasta and desde > hasta:
            self.add_error("hasta", "La fecha Hasta debe ser mayor o igual que Desde.")
        return datos


def _subquery_guias() -> Exists:
    return Exists(
        DocumentoTributario.objects.filter(
            despacho_id=OuterRef("pk"),
            tipo=TipoDocumento.GUIA,
            estado=EstadoDocumento.EMITIDO,
            folio__gt=0,
            ambiente=settings.OPENFACTURA_MODO,
        )
    )


def _limpiar_ids(seleccion: list[str], *, limite: int | None = MAX_REFERENCIAS) -> list[int]:
    if not seleccion or (limite is not None and len(seleccion) > limite):
        raise ValidationError(
            f"Selecciona entre 1 y {limite} despachos."
            if limite is not None
            else "Selecciona al menos un despacho."
        )
    campo_id = forms.IntegerField(min_value=1, max_value=2**63 - 1)
    return [campo_id.clean(valor) for valor in seleccion]


@login_required
@permission_required(PERMISO, raise_exception=True)
@never_cache
@require_http_methods(["GET", "POST"])
def factura_periodo(request: HttpRequest) -> HttpResponse:
    hoy = timezone.localdate()
    datos_entrada = request.POST if request.method == "POST" else request.GET
    modo = "rango" if datos_entrada.get("modo") == "rango" else "mensual"

    filtro_mensual = FacturaPeriodoForm(
        datos_entrada if (modo == "mensual" and datos_entrada) else None,
        initial={"ano": hoy.year, "mes": hoy.month},
    )
    filtro_rango = FacturaRangoForm(
        datos_entrada if (modo == "rango" and datos_entrada) else None,
        initial={"desde": hoy - timedelta(days=30), "hasta": hoy},
    )
    contexto: dict[str, Any] = {
        "modo": modo,
        "filtro": filtro_mensual,
        "filtro_rango": filtro_rango,
        "clave": uuid4(),
        "seleccion": [],
    }

    if modo == "mensual" and filtro_mensual.is_valid():
        cliente = filtro_mensual.cleaned_data["cliente"]
        periodo = date(filtro_mensual.cleaned_data["ano"], filtro_mensual.cleaned_data["mes"], 1)
        consulta = {"cliente": cliente.pk, "ano": periodo.year, "mes": periodo.month}
        try:
            contexto.update(
                cliente=cliente,
                periodo=periodo,
                fecha_plazo=plazo_emision(periodo),
                fuera_plazo=hoy > plazo_emision(periodo),
                despachos=despachos_facturables_mes(cliente, periodo)
                .annotate(tiene_guia=_subquery_guias())
                .select_related("pedido", "creado_por")
                .order_by("resuelto_en", "pk"),
                facturas=DocumentoTributario.objects.filter(
                    cliente=cliente, periodo=periodo
                ).order_by("-pk"),
            )
            if request.method == "POST":
                ids = _limpiar_ids(request.POST.getlist("despachos"))
                clave = forms.UUIDField().clean(request.POST.get("clave"))
                if request.POST.get("accion") == "emitir":
                    factura = emitir_factura_periodo(
                        cast(Usuario, request.user), cliente, periodo, ids, clave
                    )
                    messages.success(request, f"Factura {factura.pk} registrada para su emisión.")
                    return redirect(f"{reverse('factura_periodo')}?{urlencode(consulta)}")
                contexto.update(
                    previa=previsualizar_seleccion(cliente, periodo, ids),
                    seleccion=ids,
                    clave=clave,
                )
        except ValidationError as error:
            filtro_mensual.add_error(None, error)
    elif modo == "rango" and filtro_rango.is_valid():
        cliente = filtro_rango.cleaned_data["cliente"]
        desde = filtro_rango.cleaned_data["desde"]
        hasta = filtro_rango.cleaned_data["hasta"]
        consulta_rango = {
            "modo": "rango",
            "cliente": cliente.pk,
            "desde": desde.isoformat(),
            "hasta": hasta.isoformat(),
        }
        try:
            despachos_qs = (
                despachos_facturables_rango(cliente, desde, hasta)
                .annotate(tiene_guia=_subquery_guias())
                .select_related("pedido", "creado_por")
                .order_by("resuelto_en", "pk")
            )
            contexto.update(
                cliente=cliente,
                desde=desde,
                hasta=hasta,
                despachos=despachos_qs,
                facturas=DocumentoTributario.objects.filter(
                    cliente=cliente,
                    periodo__gte=desde.replace(day=1),
                    periodo__lte=hasta.replace(day=1),
                ).order_by("-pk"),
            )
            if request.method == "POST":
                accion = request.POST.get("accion")
                if accion == "emitir_grupo":
                    ids = _limpiar_ids(request.POST.getlist("despachos"))
                    clave = forms.UUIDField().clean(request.POST.get("clave"))
                    periodo_mes = forms.DateField().clean(request.POST.get("periodo_mes"))
                    factura = emitir_factura_periodo(
                        cast(Usuario, request.user), cliente, periodo_mes, ids, clave
                    )
                    messages.success(
                        request,
                        f"Factura {factura.pk} ({periodo_mes:%m-%Y}) registrada para su emisión.",
                    )
                    return redirect(f"{reverse('factura_periodo')}?{urlencode(consulta_rango)}")
                ids = _limpiar_ids(request.POST.getlist("despachos"), limite=None)
                grupos = previsualizar_seleccion_rango(cliente, desde, hasta, ids)
                contexto.update(
                    grupos_rango=grupos,
                    cruza_meses=len(grupos) > 1,
                    seleccion=ids,
                )
        except ValidationError as error:
            filtro_rango.add_error(None, error)

    return render(request, "facturacion/periodo.html", contexto)
