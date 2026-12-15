"""Vistas de materiales: stock y listas por variante (HU-08) con su historial de versiones."""

from dataclasses import dataclass, field
from typing import Any, cast

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import ValidationError
from django.db.models import Prefetch
from django.http import HttpRequest, HttpResponse
from django.shortcuts import get_object_or_404, redirect, render

from apps.cuentas.permisos import exigir_permiso
from apps.inventario.disponible import disponibles_reales, para_mostrar

from .forms_materiales import BaseLineasListaFormSet, LineasListaFormSet, VersionListaForm
from .models import LineaLista, ListaMateriales, Material, Producto, Variante
from .services import crear_version_lista


def _con_disponible_real() -> list[Material]:
    """Materiales con su disponible real para mostrar (nunca negativo), en una consulta."""
    materiales = list(Material.objects.all())
    reales = disponibles_reales(materiales)
    for material in materiales:
        material.disponible_real = para_mostrar(reales[material.pk])  # type: ignore[attr-defined]
    return materiales


@dataclass
class VarianteConLista:
    """Una variante y su lista activa (None si no tiene)."""

    variante: Variante
    lista: ListaMateriales | None


@dataclass
class ProductoConVariantes:
    """Un producto con sus variantes ordenadas por color y largo."""

    producto: Producto
    variantes: list[VarianteConLista] = field(default_factory=list)


@login_required
def lista(request: HttpRequest) -> HttpResponse:
    """Stock de materiales y, por producto, la versión vigente de cada variante."""
    exigir_permiso(request, "catalogo.ver_materiales")
    activas = ListaMateriales.objects.filter(activa=True)
    variantes = (
        Variante.objects.filter(activa=True, producto__activo=True)
        .select_related("producto")
        .prefetch_related(Prefetch("listas", queryset=activas, to_attr="listas_activas"))
        .order_by("producto__codigo", "color", "largo_cm")
    )
    productos: dict[int, ProductoConVariantes] = {}
    for variante in variantes:
        grupo = productos.setdefault(
            variante.producto_id, ProductoConVariantes(producto=variante.producto)
        )
        listas_activas = cast(list[ListaMateriales], variante.listas_activas)  # type: ignore[attr-defined]
        grupo.variantes.append(
            VarianteConLista(variante, listas_activas[0] if listas_activas else None)
        )
    return render(
        request,
        "catalogo/materiales.html",
        {
            "materiales": _con_disponible_real(),
            "productos": list(productos.values()),
            "puede_gestionar": request.user.has_perm("catalogo.gestionar_listas"),
        },
    )


@login_required
def variante(request: HttpRequest, pk: int) -> HttpResponse:
    """Lista vigente de una variante y su historial de versiones."""
    exigir_permiso(request, "catalogo.ver_materiales")
    elegida = get_object_or_404(Variante.objects.select_related("producto"), pk=pk)
    lineas = LineaLista.objects.select_related("material")
    historial = list(
        elegida.listas.select_related("creado_por")
        .prefetch_related(Prefetch("lineas", queryset=lineas))
        .order_by("-version")
    )
    activa = next((lista for lista in historial if lista.activa), None)
    return render(
        request,
        "catalogo/lista_variante.html",
        {
            "variante": elegida,
            "lista_activa": activa,
            "historial": historial,
            "puede_gestionar": request.user.has_perm("catalogo.gestionar_listas"),
        },
    )


def _filas_iniciales(variante: Variante) -> list[dict[str, Any]]:
    """Precarga el formulario con la versión vigente, para cambiar solo lo necesario."""
    activa = variante.listas.filter(activa=True).first()
    if activa is None:
        return []
    return [
        {"material": linea.material, "cantidad": linea.cantidad, "holgura_pct": linea.holgura_pct}
        for linea in activa.lineas.select_related("material")
    ]


@login_required
def nueva_version(request: HttpRequest, pk: int) -> HttpResponse:
    """Formulario de versión nueva de la lista de una variante (solo el dueño)."""
    exigir_permiso(request, "catalogo.gestionar_listas")
    elegida = get_object_or_404(Variante.objects.select_related("producto"), pk=pk)
    formulario = VersionListaForm(request.POST or None)
    lineas = cast(
        BaseLineasListaFormSet,
        LineasListaFormSet(
            request.POST or None,
            prefix="lineas",
            initial=None if request.method == "POST" else _filas_iniciales(elegida),
        ),
    )
    if request.method == "POST" and formulario.is_valid() and lineas.is_valid():
        try:
            creadas = crear_version_lista(
                usuario=request.user,
                variante=elegida,
                componentes=lineas.componentes(),
                motivo=formulario.cleaned_data["motivo"],
                clave_operacion=formulario.cleaned_data["clave_operacion"],
                aplicar_a_color=formulario.cleaned_data["aplicar_a_color"],
            )
        except ValidationError as error:
            for mensaje in error.messages:
                formulario.add_error(None, mensaje)
        else:
            cuantas = len(creadas)
            texto = "1 lista actualizada" if cuantas == 1 else f"{cuantas} listas actualizadas"
            messages.success(request, f"Versión nueva guardada: {texto}.")
            return redirect("materiales:variante", pk=elegida.pk)
    return render(
        request,
        "catalogo/nueva_version_lista.html",
        {"variante": elegida, "formulario": formulario, "lineas": lineas},
    )
