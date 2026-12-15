import csv
from datetime import date
from decimal import Decimal

from django import forms
from django.contrib.auth.decorators import login_required, permission_required
from django.http import HttpRequest, HttpResponse
from django.shortcuts import render
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_safe

from apps.catalogo.services import con_iva
from apps.compras.models import FacturaProveedor
from motores.proyeccion import desplazar_mes

from .models import DocumentoTributario, EstadoDocumento, TipoDocumento


class PeriodoForm(forms.Form):
    ano = forms.IntegerField(label="Año", min_value=2000, max_value=2099)
    mes = forms.IntegerField(min_value=1, max_value=12)


def _texto(valor: str | None) -> str:
    valor = valor or ""
    if valor.lstrip().startswith(("=", "+", "-", "@")) or valor.startswith(("\t", "\r")):
        return "'" + valor
    return valor


@never_cache
@login_required
@permission_required("cuentas.ver_costos", raise_exception=True)
@require_safe
def exportar(request: HttpRequest) -> HttpResponse:
    hoy = timezone.localdate()
    formulario = PeriodoForm(request.GET or None, initial={"ano": hoy.year, "mes": hoy.month})
    if not formulario.is_valid():
        return render(
            request,
            "operacion.html",
            {
                "titulo": "Exportar ventas y compras",
                "formulario": formulario,
                "metodo": "get",
                "boton": "Descargar CSV",
                "descripcion": (
                    "Incluye documentos de venta emitidos y facturas de proveedores registradas. "
                    "Cada fila identifica sus datos faltantes."
                ),
            },
        )
    inicio = date(formulario.cleaned_data["ano"], formulario.cleaned_data["mes"], 1)
    fin = desplazar_mes(inicio, 1)
    respuesta = HttpResponse("\ufeff", content_type="text/csv; charset=utf-8")
    respuesta["Content-Disposition"] = f'attachment; filename="ventas-compras-{inicio:%Y-%m}.csv"'
    escritor = csv.writer(respuesta, delimiter=";")
    escritor.writerow(
        [
            "Libro",
            "Documento",
            "Folio",
            "Fecha",
            "RUT",
            "Contraparte",
            "Referencia",
            "Neto",
            "IVA",
            "Total",
            "Ambiente",
            "Datos faltantes",
        ]
    )
    ventas = (
        DocumentoTributario.objects.filter(
            fecha_emision__gte=inicio,
            fecha_emision__lt=fin,
            estado=EstadoDocumento.EMITIDO,
        )
        .exclude(tipo=TipoDocumento.GUIA)
        .select_related("despacho__pedido")
        .order_by("fecha_emision", "pk")
    )
    for doc in ventas.iterator():
        receptor = doc.detalle["dte"]["Encabezado"]["Receptor"]
        signo = -1 if doc.tipo == TipoDocumento.CREDITO else 1
        rut = receptor.get("RUTRecep", "")
        referencia = (
            doc.despacho.pedido.numero
            if doc.despacho is not None
            else f"Período {doc.periodo:%Y-%m}"
        )
        escritor.writerow(
            [
                "Venta",
                doc.get_tipo_display(),
                doc.folio,
                doc.fecha_emision.isoformat(),
                _texto(rut),
                _texto(receptor.get("RznSocRecep")),
                referencia,
                signo * doc.neto,
                signo * doc.iva,
                signo * doc.total,
                doc.ambiente,
                "RUT del receptor" if not rut or rut == "66666666-6" else "",
            ]
        )
    compras = (
        FacturaProveedor.objects.filter(fecha__gte=inicio, fecha__lt=fin)
        .select_related("proveedor")
        .order_by("fecha", "pk")
    )
    for factura in compras.iterator():
        bruto = con_iva(factura.neto)
        iva = (bruto - factura.neto).quantize(Decimal("0.01"))
        escritor.writerow(
            [
                "Compra",
                "Factura",
                factura.folio,
                factura.fecha.isoformat(),
                _texto(factura.proveedor.rut),
                _texto(factura.proveedor.nombre),
                factura.orden_id,
                factura.neto,
                iva,
                bruto,
                "Registrado",
                "RUT del proveedor" if not factura.proveedor.rut else "",
            ]
        )
    return respuesta
