"""Vistas de la gestión de precios (HU-06): resumen, historial, registro y anulación."""

from decimal import Decimal

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import ValidationError
from django.core.paginator import Paginator
from django.http import HttpRequest, HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone

from apps.cuentas.permisos import exigir_permiso

from .forms import AnularPrecioForm, FiltroPreciosForm, PrecioForm
from .models import PrecioCliente
from .services import anular_precio, puede_anularse, registrar_precio, resumen_precios

POR_PAGINA = 30


@login_required
def precios(request: HttpRequest) -> HttpResponse:
    """Precios vigentes por canal y, debajo, el historial paginado y filtrable por producto."""
    exigir_permiso(request, "catalogo.ver_precios")
    hoy = timezone.localdate()
    filtros = FiltroPreciosForm(request.GET or None)
    historial = PrecioCliente.objects.select_related("producto", "cliente", "creado_por").order_by(
        "-creado_en", "-id"
    )
    if filtros.is_valid() and filtros.cleaned_data["producto"]:
        historial = historial.filter(producto=filtros.cleaned_data["producto"])
    pagina = Paginator(historial, POR_PAGINA).get_page(request.GET.get("pagina"))
    for precio in pagina:
        precio.puede_anularse = puede_anularse(precio, hoy)  # type: ignore[attr-defined]
    return render(
        request,
        "catalogo/precios.html",
        {
            "filas": resumen_precios(hoy),
            "historial": pagina,
            "page_obj": pagina,
            "filtros": filtros if filtros.is_bound else FiltroPreciosForm(),
            "puede_gestionar": request.user.has_perm("catalogo.gestionar_precios"),
        },
    )


@login_required
def nuevo(request: HttpRequest) -> HttpResponse:
    """Registra un precio nuevo; los errores del servicio vuelven al formulario."""
    exigir_permiso(request, "catalogo.gestionar_precios")
    formulario = PrecioForm(request.POST or None)
    if request.method == "POST" and formulario.is_valid():
        datos = formulario.cleaned_data
        try:
            precio = registrar_precio(
                usuario=request.user,
                producto=datos["producto"],
                canal=datos["canal"],
                cliente=datos["cliente"],
                monto=Decimal(datos["monto"]),
                tipo_monto=datos["tipo_monto"],
                vigente_desde=datos["vigente_desde"],
                motivo=datos["motivo"],
                clave_operacion=datos["clave_operacion"],
            )
        except ValidationError as error:
            if hasattr(error, "error_dict"):
                for campo, errores in error.message_dict.items():
                    formulario.add_error(campo if campo in formulario.fields else None, errores)
            else:
                for mensaje in error.messages:
                    formulario.add_error(None, mensaje)
        else:
            messages.success(
                request,
                f"Precio de {precio.producto.codigo} registrado desde "
                f"{precio.vigente_desde:%d-%m-%Y}.",
            )
            return redirect("catalogo:precios")
    return render(request, "catalogo/nuevo_precio.html", {"formulario": formulario})


@login_required
def anular(request: HttpRequest, pk: int) -> HttpResponse:
    """Pide el motivo y anula un precio que aún no se aplica a ningún pedido (D-16)."""
    exigir_permiso(request, "catalogo.gestionar_precios")
    precio = get_object_or_404(
        PrecioCliente.objects.select_related("producto", "cliente", "creado_por"), pk=pk
    )
    if precio.anulado:
        messages.info(request, f"El precio de {precio.producto.codigo} ya estaba anulado.")
        return redirect("catalogo:precios")
    anulable = puede_anularse(precio, timezone.localdate())
    precio.puede_anularse = anulable  # type: ignore[attr-defined]
    formulario = AnularPrecioForm(request.POST or None)
    if request.method == "POST" and anulable and formulario.is_valid():
        try:
            anular_precio(
                usuario=request.user, precio=precio, motivo=formulario.cleaned_data["motivo"]
            )
        except ValidationError as error:
            for mensaje in error.messages:
                formulario.add_error(None, mensaje)
        else:
            messages.success(request, f"Precio de {precio.producto.codigo} anulado.")
            return redirect("catalogo:precios")
    return render(
        request, "catalogo/anular_precio.html", {"precio": precio, "formulario": formulario}
    )
