"""Vista y exportación CSV del resumen mensual de facturación (HU-93, T13.6)."""

import csv
from datetime import date

from django.contrib.auth.decorators import login_required, permission_required
from django.http import HttpRequest, HttpResponse
from django.shortcuts import render
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_safe

from .exportaciones import PeriodoForm, _texto
from .periodo import PERMISO
from .resumen import resumen_mensual


@login_required
@permission_required(PERMISO, raise_exception=True)
@never_cache
@require_safe
def resumen_facturacion(request: HttpRequest) -> HttpResponse:
    """Resumen por cliente y mes: facturado, pendiente, cobrado y vencido con CSV (CA-93.1 a 4)."""
    hoy = timezone.localdate()
    formulario = PeriodoForm(request.GET or None, initial={"ano": hoy.year, "mes": hoy.month})
    if formulario.is_valid():
        periodo = date(formulario.cleaned_data["ano"], formulario.cleaned_data["mes"], 1)
    else:
        periodo = hoy.replace(day=1)
        if not request.GET:
            formulario = PeriodoForm(initial={"ano": periodo.year, "mes": periodo.month})

    resumen = resumen_mensual(periodo, hoy=hoy)

    if request.GET.get("formato") == "csv":
        respuesta = HttpResponse("\ufeff", content_type="text/csv; charset=utf-8")
        respuesta["Content-Disposition"] = (
            f'attachment; filename="resumen-facturacion-{periodo:%Y-%m}.csv"'
        )
        escritor = csv.writer(respuesta, delimiter=";")
        escritor.writerow(
            [
                "RUT",
                "Cliente",
                "Facturado",
                "Pendiente de facturar",
                "Cobrado",
                "Vencido",
            ]
        )
        for fila in resumen.filas:
            escritor.writerow(
                [
                    _texto(fila.cliente.rut),
                    _texto(fila.cliente.razon_social),
                    fila.facturado,
                    fila.pendiente_facturar,
                    fila.cobrado,
                    fila.vencido,
                ]
            )
        escritor.writerow(
            [
                "",
                "Totales",
                resumen.total_facturado,
                resumen.total_pendiente,
                resumen.total_cobrado,
                resumen.total_vencido,
            ]
        )
        return respuesta

    return render(
        request,
        "facturacion/resumen.html",
        {
            "formulario": formulario,
            "resumen": resumen,
            "periodo": periodo,
        },
    )
