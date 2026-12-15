"""Pantalla de carga inicial (HU-13): validar, ver errores por fila, confirmar y plantillas."""

import io
import uuid
from datetime import datetime, timedelta
from typing import Any, cast

from django import forms
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied, ValidationError
from django.http import Http404, HttpRequest, HttpResponse
from django.shortcuts import redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST
from openpyxl import Workbook
from openpyxl.styles import Font

from apps.cuentas.models import Bitacora, Usuario
from apps.ventas.rut import formatear_rut

from .cargas import MAX_BYTES, MAX_FILAS, TIPOS, ArchivoInvalidoError
from .services import (
    ACCIONES_LEGIBLES,
    ResultadoValidacion,
    codificar,
    decodificar,
    importar_carga,
    validar_carga,
)

ERRORES_VISIBLES = 200  # la tabla muestra los primeros; el resto se cuenta
CLAVE_SESION = "carga_pendiente"
VIGENCIA_VALIDACION = timedelta(minutes=30)  # después hay que volver a validar
CARGAS_RECIENTES = 10

# Fila de ejemplo de cada plantilla, con datos del caso (05_DATOS_SEMILLA.md).
EJEMPLOS: dict[str, list[Any]] = {
    "clientes": [
        "CL-11",
        "Tienda de ejemplo Chillán",
        "empresa",
        30,
        500000,
        formatear_rut(76_100_011),
        "Venta de artículos de cuero",
        "Av. Libertad 100",
        "Chillán",
        "C",
    ],
    "demanda": ["2024-01", 405],
    "stock": ["CUE-NEG", 8],
}


class CargaForm(forms.Form):
    """Tipo de carga y planilla a validar."""

    tipo = forms.ChoiceField(
        label="Qué vas a cargar", choices=[(t.clave, t.nombre) for t in TIPOS.values()]
    )
    archivo = forms.FileField(
        label="Planilla",
        help_text=(
            f"Planilla Excel .xlsx de hasta {MAX_BYTES // (1024 * 1024)} MB y {MAX_FILAS:,} "
            "filas. La primera fila lleva los nombres de las columnas."
        ).replace(",", "."),
        widget=forms.ClearableFileInput(attrs={"accept": ".xlsx"}),
    )


def _exigir_permiso(request: HttpRequest) -> Usuario:
    if not request.user.has_perm("inventario.cargar_datos"):
        raise PermissionDenied
    return cast(Usuario, request.user)


def _cargas_recientes() -> list[Bitacora]:
    """Últimas cargas registradas en la bitácora, con su acción en palabras."""
    recientes = list(
        Bitacora.objects.filter(accion__in=ACCIONES_LEGIBLES)
        .select_related("usuario")
        .order_by("-creado_en", "-id")[:CARGAS_RECIENTES]
    )
    for registro in recientes:
        registro.accion_legible = ACCIONES_LEGIBLES[registro.accion]  # type: ignore[attr-defined]
    return recientes


def _pagina(
    request: HttpRequest,
    formulario: CargaForm,
    resultado: ResultadoValidacion | None = None,
    token: str | None = None,
    error_confirmacion: str | None = None,
) -> HttpResponse:
    contexto: dict[str, Any] = {
        "formulario": formulario,
        "tipos": list(TIPOS.values()),
        "resultado": None,
        "token": token,
        "error_confirmacion": error_confirmacion,
        "cargas_recientes": _cargas_recientes(),
    }
    if resultado is not None:
        # Solo los errores graves impiden importar; las advertencias se muestran igual.
        resultado.errores_omitidos = max(len(resultado.errores) - ERRORES_VISIBLES, 0)
        contexto["errores_visibles"] = resultado.errores[:ERRORES_VISIBLES]
        contexto["resultado"] = resultado
    return render(request, "inventario/cargas.html", contexto)


@login_required
def inicio(request: HttpRequest) -> HttpResponse:
    """GET: formulario. POST: valida la planilla y muestra el resultado, sin guardar nada."""
    _exigir_permiso(request)
    if request.method != "POST":
        pendiente = request.session.get(CLAVE_SESION)
        if pendiente and _vencida(pendiente):
            request.session.pop(CLAVE_SESION)
        return _pagina(request, CargaForm())
    request.session.pop(CLAVE_SESION, None)
    formulario = CargaForm(request.POST, request.FILES)
    if not formulario.is_valid():
        return _pagina(request, formulario)
    tipo = formulario.cleaned_data["tipo"]
    try:
        resultado = validar_carga(
            tipo, formulario.cleaned_data["archivo"], hoy=timezone.localdate()
        )
    except ArchivoInvalidoError as error:
        formulario.add_error("archivo", str(error))
        return _pagina(request, formulario)
    token = None
    if resultado.puede_importar:
        # Una sola carga pendiente por sesión: validar otra planilla reemplaza la anterior.
        token = uuid.uuid4().hex
        request.session[CLAVE_SESION] = {
            "token": token,
            "tipo": tipo,
            "nombre_archivo": resultado.nombre_archivo,
            "registros": codificar(resultado.registros),
            "total_filas": resultado.total_filas,
            "nuevas": resultado.nuevas,
            "actualizadas": resultado.actualizadas,
            "validada_en": timezone.now().isoformat(),
        }
    return _pagina(request, CargaForm(initial={"tipo": tipo}), resultado, token)


def _vencida(pendiente: dict[str, Any]) -> bool:
    return timezone.now() - datetime.fromisoformat(pendiente["validada_en"]) > VIGENCIA_VALIDACION


@login_required
@require_POST
def confirmar(request: HttpRequest) -> HttpResponse:
    """Importa la carga validada en esta sesión, si el token coincide y no venció."""
    usuario = _exigir_permiso(request)
    pendiente = request.session.get(CLAVE_SESION)
    token = request.POST.get("token", "")
    vencida = pendiente is not None and _vencida(pendiente)
    if vencida:
        request.session.pop(CLAVE_SESION)
    if not pendiente or pendiente.get("token") != token or vencida:
        return _pagina(
            request,
            CargaForm(),
            error_confirmacion="La validación ya no está vigente: vuelve a validar la planilla.",
        )
    tipo = pendiente["tipo"]
    registros = decodificar(tipo, pendiente["registros"])
    try:
        cantidad = importar_carga(
            usuario=usuario,
            tipo=tipo,
            registros=registros,
            motivo=request.POST.get("motivo", ""),
            clave=uuid.UUID(token),
        )
    except ValidationError as error:
        return _pagina(
            request,
            CargaForm(initial={"tipo": tipo}),
            resultado=ResultadoValidacion(
                tipo=tipo,
                nombre_archivo=pendiente["nombre_archivo"],
                total_filas=pendiente.get("total_filas", len(registros)),
                registros=registros,
                nuevas=pendiente.get("nuevas", 0),
                actualizadas=pendiente.get("actualizadas", 0),
            ),
            token=token,
            error_confirmacion=" ".join(error.messages),
        )
    request.session.pop(CLAVE_SESION, None)  # un token se usa una sola vez (RN-06)
    importadas = "1 fila importada" if cantidad == 1 else f"{cantidad} filas importadas"
    messages.success(request, f"{TIPOS[tipo].nombre}: {importadas}.")
    return redirect("cargas:inicio")


@login_required
def plantilla(request: HttpRequest, tipo: str) -> HttpResponse:
    """Planilla .xlsx de ejemplo: los títulos esperados y una fila con datos del caso."""
    _exigir_permiso(request)
    definicion = TIPOS.get(tipo)
    if definicion is None:
        raise Http404
    libro = Workbook()
    hoja = libro.active
    hoja.title = definicion.nombre[:31]  # Excel limita el nombre de la hoja a 31 caracteres
    hoja.append([columna.nombre for columna in definicion.columnas])
    for celda in hoja[1]:
        celda.font = Font(bold=True)
    hoja.append(EJEMPLOS[tipo])
    salida = io.BytesIO()
    libro.save(salida)
    respuesta = HttpResponse(
        salida.getvalue(),
        content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    )
    respuesta["Content-Disposition"] = f'attachment; filename="plantilla_{tipo}.xlsx"'
    return respuesta
