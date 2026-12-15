"""Pantallas del dueño para el catálogo web, bajo /catalogo-web/ (HU-61 a HU-64).

Todas exigen `catalogo.gestionar_catalogo_web` (solo el dueño). Los cambios pasan por los
servicios de `catalogo_web`, que validan las reglas y escriben la bitácora.
"""

from typing import Any, cast

from django.contrib import messages
from django.contrib.auth.decorators import login_required, permission_required
from django.core.exceptions import ValidationError
from django.db.models import Count, Prefetch
from django.http import HttpRequest, HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_http_methods, require_POST

from apps.cuentas.models import Usuario

from . import catalogo_web as servicio
from .forms_web import (
    CambiarVarianteForm,
    CategoriaForm,
    ColorForm,
    EditarFotoForm,
    FotoForm,
    ProductoWebForm,
    PublicarForm,
    QuitarFotoForm,
    VarianteForm,
)
from .models import Categoria, ColorCuero, FotoProducto, ModoVenta, Producto, Variante
from .services import precios_vigentes

PERMISO = servicio.PERMISO


def _usuario(request: HttpRequest) -> Usuario:
    return cast(Usuario, request.user)


def _errores(error: ValidationError) -> str:
    return " ".join(error.messages)


@login_required
@permission_required(PERMISO, raise_exception=True)
@require_http_methods(["GET", "HEAD"])
def lista(request: HttpRequest) -> HttpResponse:
    hoy = timezone.localdate()
    productos = list(
        Producto.objects.select_related("categoria")
        .annotate(num_fotos=Count("fotos"))
        .order_by("categoria__orden", "categoria__nombre", "orden", "nombre")
    )
    faltan = servicio.faltantes_en_linea(productos, hoy)
    netos = precios_vigentes([p.pk for p in productos], None, hoy)
    filas = []
    for producto in productos:
        en_linea = producto.modo_venta == ModoVenta.EN_LINEA and not faltan[producto.pk]
        filas.append(
            {
                "producto": producto,
                "faltan": faltan[producto.pk] if producto.modo_venta == ModoVenta.EN_LINEA else [],
                "en_linea": en_linea,
                "precio": servicio.precio_a_mostrar(producto, en_linea, netos),
            }
        )
    return render(
        request,
        "catalogo_web/lista.html",
        {"filas": filas, "categorias": Categoria.objects.annotate(num=Count("productos"))},
    )


@login_required
@permission_required(PERMISO, raise_exception=True)
@require_http_methods(["GET", "HEAD", "POST"])
def producto(request: HttpRequest, pk: int | None = None) -> HttpResponse:
    hoy = timezone.localdate()
    instancia = (
        get_object_or_404(
            Producto.objects.prefetch_related(
                Prefetch("fotos", queryset=FotoProducto.objects.order_by("orden", "pk")),
                Prefetch("variantes", queryset=Variante.objects.order_by("color", "largo_cm")),
            ),
            pk=pk,
        )
        if pk is not None
        else Producto(ancho_cm=0)
    )
    formulario = ProductoWebForm(
        request.POST if request.method == "POST" else None, instance=instancia
    )
    if request.method == "POST" and formulario.is_valid():
        try:
            guardado = servicio.guardar_producto(
                usuario=_usuario(request),
                producto=formulario.save(commit=False),
                motivo=formulario.cleaned_data["motivo"],
                hoy=hoy,
            )
        except ValidationError as error:
            formulario.add_error(None, error)
        else:
            messages.success(request, f"Producto {guardado.codigo} guardado.")
            return redirect("catalogo_web:producto", pk=guardado.pk)
    contexto: dict[str, Any] = {"formulario": formulario, "producto": instancia if pk else None}
    if pk is not None:
        instancia.refresh_from_db()
        contexto.update(
            faltan=servicio.faltantes_en_linea([instancia], hoy)[instancia.pk],
            fotos=[
                (f, EditarFotoForm(instance=f, prefix=f"foto{f.pk}")) for f in instancia.fotos.all()
            ],
            foto_form=FotoForm(),
            variantes=list(instancia.variantes.all()),
            variante_form=VarianteForm(),
            publicar_form=PublicarForm(
                initial={"publicar": "0" if instancia.publicado_web else "1"}
            ),
            max_fotos=servicio.MAX_FOTOS,
        )
    return render(
        request,
        "catalogo_web/producto.html",
        contexto,
        status=400 if formulario.errors else 200,
    )


@login_required
@permission_required(PERMISO, raise_exception=True)
@require_POST
def publicar(request: HttpRequest, pk: int) -> HttpResponse:
    instancia = get_object_or_404(Producto, pk=pk)
    formulario = PublicarForm(request.POST)
    if not formulario.is_valid():
        messages.error(request, "Indica el motivo para publicar u ocultar el producto.")
    else:
        try:
            servicio.publicar_producto(
                usuario=_usuario(request),
                producto=instancia,
                publicar=formulario.cleaned_data["publicar"],
                motivo=formulario.cleaned_data["motivo"],
                hoy=timezone.localdate(),
            )
        except ValidationError as error:
            messages.error(request, _errores(error))
        else:
            accion = "publicado" if formulario.cleaned_data["publicar"] else "oculto"
            messages.success(request, f"Producto {instancia.codigo} {accion}.")
    destino = request.POST.get("volver")
    if destino == "lista":
        return redirect("catalogo_web:lista")
    return redirect("catalogo_web:producto", pk=pk)


@login_required
@permission_required(PERMISO, raise_exception=True)
@require_POST
def subir_foto(request: HttpRequest, pk: int) -> HttpResponse:
    instancia = get_object_or_404(Producto, pk=pk)
    formulario = FotoForm(request.POST, request.FILES)
    if not formulario.is_valid():
        messages.error(request, "Elige una foto y escribe su texto alternativo y el motivo.")
    else:
        try:
            servicio.subir_foto(
                usuario=_usuario(request),
                producto=instancia,
                archivo=formulario.cleaned_data["imagen"],
                texto_alternativo=formulario.cleaned_data["texto_alternativo"],
                motivo=formulario.cleaned_data["motivo"],
            )
        except ValidationError as error:
            messages.error(request, _errores(error))
        else:
            messages.success(request, "Foto agregada.")
    return redirect("catalogo_web:producto", pk=pk)


@login_required
@permission_required(PERMISO, raise_exception=True)
@require_POST
def foto(request: HttpRequest, pk: int) -> HttpResponse:
    instancia = get_object_or_404(FotoProducto, pk=pk)
    producto_id = instancia.producto_id
    try:
        if request.POST.get("accion") == "quitar":
            quitar = QuitarFotoForm(request.POST)
            if not quitar.is_valid():
                raise ValidationError("Indica el motivo para quitar la foto.")
            servicio.quitar_foto(
                usuario=_usuario(request), foto=instancia, motivo=quitar.cleaned_data["motivo"]
            )
            messages.success(request, "Foto quitada.")
        else:
            editar = EditarFotoForm(request.POST, instance=instancia, prefix=f"foto{pk}")
            if not editar.is_valid():
                raise ValidationError("Revisa el texto alternativo, el orden y el motivo.")
            servicio.editar_foto(
                usuario=_usuario(request),
                foto=instancia,
                texto_alternativo=editar.cleaned_data["texto_alternativo"],
                orden=editar.cleaned_data["orden"],
                motivo=editar.cleaned_data["motivo"],
            )
            messages.success(request, "Foto actualizada.")
    except ValidationError as error:
        messages.error(request, _errores(error))
    return redirect("catalogo_web:producto", pk=producto_id)


@login_required
@permission_required(PERMISO, raise_exception=True)
@require_POST
def variante_nueva(request: HttpRequest, pk: int) -> HttpResponse:
    instancia = get_object_or_404(Producto, pk=pk)
    formulario = VarianteForm(request.POST)
    if not formulario.is_valid():
        messages.error(request, "Elige un color disponible, el largo y el motivo.")
    else:
        try:
            variante = servicio.crear_variante(
                usuario=_usuario(request),
                producto=instancia,
                color=formulario.cleaned_data["color"],
                largo_cm=formulario.cleaned_data["largo_cm"],
                motivo=formulario.cleaned_data["motivo"],
            )
        except ValidationError as error:
            messages.error(request, _errores(error))
        else:
            messages.success(
                request,
                f"Variante {variante} creada. Para venderla en línea, crea su lista de "
                "materiales en Materiales.",
            )
    return redirect("catalogo_web:producto", pk=pk)


@login_required
@permission_required(PERMISO, raise_exception=True)
@require_POST
def variante(request: HttpRequest, pk: int) -> HttpResponse:
    instancia = get_object_or_404(Variante, pk=pk)
    formulario = CambiarVarianteForm(request.POST)
    if not formulario.is_valid():
        messages.error(request, "Indica el motivo del cambio de la variante.")
    else:
        try:
            servicio.cambiar_variante(
                usuario=_usuario(request),
                variante=instancia,
                activa=formulario.cleaned_data["activa"],
                motivo=formulario.cleaned_data["motivo"],
            )
        except ValidationError as error:
            messages.error(request, _errores(error))
        else:
            messages.success(request, "Variante actualizada.")
    return redirect("catalogo_web:producto", pk=instancia.producto_id)


@login_required
@permission_required(PERMISO, raise_exception=True)
@require_http_methods(["GET", "HEAD", "POST"])
def categorias(request: HttpRequest, pk: int | None = None) -> HttpResponse:
    instancia = get_object_or_404(Categoria, pk=pk) if pk is not None else Categoria()
    formulario = CategoriaForm(
        request.POST if request.method == "POST" else None, instance=instancia
    )
    if request.method == "POST" and formulario.is_valid():
        try:
            servicio.guardar_categoria(
                usuario=_usuario(request),
                categoria=formulario.save(commit=False),
                motivo=formulario.cleaned_data["motivo"],
            )
        except ValidationError as error:
            formulario.add_error(None, error)
        else:
            messages.success(request, "Categoría guardada.")
            return redirect("catalogo_web:categorias")
    return render(
        request,
        "catalogo_web/categorias.html",
        {
            "formulario": formulario,
            "editada": instancia if pk is not None else None,
            "categorias": Categoria.objects.annotate(num=Count("productos")),
        },
        status=400 if formulario.errors else 200,
    )


@login_required
@permission_required(PERMISO, raise_exception=True)
@require_http_methods(["GET", "HEAD", "POST"])
def colores(request: HttpRequest, pk: int | None = None) -> HttpResponse:
    instancia = get_object_or_404(ColorCuero, pk=pk) if pk is not None else ColorCuero()
    formulario = ColorForm(request.POST if request.method == "POST" else None, instance=instancia)
    if request.method == "POST" and formulario.is_valid():
        try:
            servicio.guardar_color(
                usuario=_usuario(request),
                color=formulario.save(commit=False),
                motivo=formulario.cleaned_data["motivo"],
            )
        except ValidationError as error:
            formulario.add_error(None, error)
        else:
            messages.success(request, "Color guardado.")
            return redirect("catalogo_web:colores")
    en_uso = dict(
        Variante.objects.values_list("color").annotate(n=Count("pk")).values_list("color", "n")
    )
    return render(
        request,
        "catalogo_web/colores.html",
        {
            "formulario": formulario,
            "editado": instancia if pk is not None else None,
            "colores": [(c, en_uso.get(c.codigo, 0)) for c in ColorCuero.objects.all()],
        },
        status=400 if formulario.errors else 200,
    )
