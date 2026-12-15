"""Panel BI integrado por área con filtros en URL, tablas, CSV y carga manual (HU-102)."""

import csv
from datetime import date
from typing import Any, cast
from urllib.parse import urlencode
from uuid import uuid4

from django import forms
from django.contrib import messages
from django.contrib.auth.decorators import login_required, permission_required
from django.core.exceptions import PermissionDenied
from django.http import HttpRequest, HttpResponse, HttpResponsePermanentRedirect
from django.shortcuts import redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_GET, require_POST

from apps.catalogo.models import Producto
from apps.cuentas.models import Usuario
from apps.facturacion.exportaciones import _texto
from apps.ventas.models import Cliente
from motores.proyeccion import desplazar_mes

from .carga import cargar
from .conciliacion import conciliar
from .consultas import FiltroBI, datos_panel
from .models import CodigoAreaBI, DimArea
from .rules import AREAS_POR_ROL


class FiltrosBIForm(forms.Form):
    desde = forms.DateField(
        input_formats=["%Y-%m-%d", "%Y-%m"],
        widget=forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d"),
        required=False,
        label="Desde",
    )
    hasta = forms.DateField(
        input_formats=["%Y-%m-%d", "%Y-%m"],
        widget=forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d"),
        required=False,
        label="Hasta",
    )
    cliente = forms.ModelChoiceField(
        queryset=Cliente.objects.order_by("razon_social"),
        required=False,
        empty_label="Todos los clientes",
    )
    producto = forms.ModelChoiceField(
        queryset=Producto.objects.order_by("codigo"),
        required=False,
        empty_label="Todos los productos",
    )


def _exportar_csv(tabla: str, datos: dict[str, Any], filtro: FiltroBI) -> HttpResponse:
    respuesta = HttpResponse("\ufeff", content_type="text/csv; charset=utf-8")
    respuesta["Content-Disposition"] = (
        f'attachment; filename="bi-{filtro.area}-{tabla}-{filtro.desde:%Y%m%d}.csv"'
    )
    escritor = csv.writer(respuesta, delimiter=";")
    if tabla == "ventas":
        escritor.writerow(["Período", "Unidades", "Neto (CLP)"])
        for f in datos["ventas_mes"]:
            escritor.writerow([f["periodo"], f["unidades"], f["neto"]])
    elif tabla == "documentos":
        escritor.writerow(["Período", "Neto", "IVA", "Total"])
        for f in datos["docs_mes"]:
            escritor.writerow([f["periodo"], f["neto"], f["iva"], f["total"]])
    elif tabla == "despachos":
        escritor.writerow(
            ["Período", "Despachos", "OTIF %", "Enviadas", "Recibidas bodega", "Horas flujo"]
        )
        for f in datos["desp_mes"]:
            escritor.writerow(
                [
                    f["periodo"],
                    f["despachos"],
                    f["otif_pct"],
                    f["enviadas"],
                    f["recibidas_bodega"],
                    f["horas_flujo"],
                ]
            )
    elif tabla == "produccion":
        escritor.writerow(
            ["Período", "Plan", "Terminadas", "Recibidas bodega", "Diferencia", "Eficiencia %"]
        )
        for f in datos["prod_mes"]:
            escritor.writerow(
                [
                    f["periodo"],
                    f["plan"],
                    f["terminadas"],
                    f["recibidas_bodega"],
                    f["diferencias_bodega"],
                    f["eficiencia"],
                ]
            )
    elif tabla == "pagos":
        escritor.writerow(["Período", "Cobrado (CLP)", "Días promedio de cobro"])
        for f in datos["pagos_mes"]:
            escritor.writerow([f["periodo"], f["monto"], f["dias_cobro"]])
    elif tabla == "inventario":
        escritor.writerow(["Código", "Material", "Unidad", "Físico", "Reservado", "Disponible"])
        for f in datos["inventario"]:
            escritor.writerow(
                [
                    _texto(f["codigo"]),
                    _texto(f["nombre"]),
                    _texto(f["unidad"]),
                    f["fisico"],
                    f["reservado"],
                    f["disponible"],
                ]
            )
    else:
        escritor.writerow(["Cliente", "Unidades", "Neto (CLP)"])
        for f in datos["top_clientes"]:
            escritor.writerow([_texto(f["cliente"]), f["unidades"], f["neto"]])
    return respuesta


@login_required
@permission_required("bi.ver_panel", raise_exception=True)
@never_cache
@require_GET
def panel_bi(request: HttpRequest) -> HttpResponse:
    """Panel unificado /bi/ con pestañas por área, filtros en URL, tablas y CSV (CA-102.1 a 4)."""
    usuario = cast(Usuario, request.user)
    permitidas = AREAS_POR_ROL.get(usuario.rol, ())
    if not permitidas:
        raise PermissionDenied

    area_solicitada = request.GET.get("area") or permitidas[0]
    area_obj = DimArea.objects.filter(codigo=area_solicitada).first()
    if (
        area_solicitada not in CodigoAreaBI.values
        or area_obj is None
        or not usuario.has_perm("bi.ver_area", area_obj)
    ):
        raise PermissionDenied("No tienes permiso para ver esta área del BI.")

    hoy = timezone.localdate()
    desde_defecto = desplazar_mes(hoy.replace(day=1), -11)
    formulario = FiltrosBIForm(
        request.GET or None,
        initial={"desde": desde_defecto, "hasta": hoy},
    )
    if formulario.is_valid():
        desde: date = formulario.cleaned_data["desde"] or desde_defecto
        hasta: date = formulario.cleaned_data["hasta"] or hoy
        cliente = formulario.cleaned_data["cliente"]
        producto = formulario.cleaned_data["producto"]
    else:
        desde, hasta, cliente, producto = desde_defecto, hoy, None, None

    if desde > hasta:
        desde, hasta = hasta, desde

    filtro = FiltroBI(
        desde=desde,
        hasta=hasta,
        area=area_solicitada,
        cliente_id=cliente.pk if cliente else None,
        producto_id=producto.pk if producto else None,
    )
    datos = datos_panel(filtro)

    if request.GET.get("formato") == "csv":
        tabla = request.GET.get("tabla", "ventas")
        return _exportar_csv(tabla, datos, filtro)

    parametros_base = {
        "desde": desde.isoformat(),
        "hasta": hasta.isoformat(),
    }
    if filtro.cliente_id:
        parametros_base["cliente"] = str(filtro.cliente_id)
    if filtro.producto_id:
        parametros_base["producto"] = str(filtro.producto_id)

    pestanas = [
        {
            "codigo": codigo,
            "nombre": CodigoAreaBI(codigo).label,
            "activa": codigo == area_solicitada,
            "url": f"{reverse('bi:panel')}?{urlencode({'area': codigo, **parametros_base})}",
        }
        for codigo in permitidas
    ]

    conciliacion = (
        conciliar(desde=desde, hasta=hasta)
        if area_solicitada == CodigoAreaBI.GENERAL and usuario.has_perm("bi.ejecutar_carga")
        else None
    )

    return render(
        request,
        "bi/panel.html",
        {
            "formulario": formulario,
            "filtro": filtro,
            "area_actual": CodigoAreaBI(area_solicitada),
            "pestanas": pestanas,
            "datos": datos,
            "conciliacion": conciliacion,
            "puede_actualizar": usuario.has_perm("bi.ejecutar_carga"),
            "clave_carga": uuid4(),
            "query_filtros": urlencode({"area": area_solicitada, **parametros_base}),
        },
    )


@login_required
@permission_required("bi.ejecutar_carga", raise_exception=True)
@require_POST
def actualizar_bi(request: HttpRequest) -> HttpResponse:
    """Ejecuta bajo demanda la carga incremental del BI (botón «Actualizar ahora», T15.4)."""
    hoy = timezone.localdate()
    desde = desplazar_mes(hoy.replace(day=1), -24)
    clave_txt = request.POST.get("clave") or ""
    try:
        clave = forms.UUIDField().clean(clave_txt)
    except forms.ValidationError:
        clave = uuid4()
    carga = cargar(desde=desde, hasta=hoy, clave=clave, usuario=cast(Usuario, request.user))
    total_filas = sum(carga.filas_por_hecho.values())
    messages.success(
        request,
        f"BI actualizado (versión {carga.version}, {total_filas} registros procesados).",
    )
    return redirect("bi:panel")


@login_required
@permission_required("bi.ver_panel", raise_exception=True)
@require_GET
def redirigir_a_bi(request: HttpRequest, area: str = CodigoAreaBI.GENERAL) -> HttpResponse:
    """Redirección permanente 301 desde rutas anteriores de análisis al panel /bi/ (CA-102.5)."""
    usuario = cast(Usuario, request.user)
    area_obj = DimArea.objects.filter(codigo=area).first()
    if area_obj is None or not usuario.has_perm("bi.ver_area", area_obj):
        raise PermissionDenied
    params = request.GET.copy()
    params["area"] = area
    return HttpResponsePermanentRedirect(f"{reverse('bi:panel')}?{params.urlencode()}")
