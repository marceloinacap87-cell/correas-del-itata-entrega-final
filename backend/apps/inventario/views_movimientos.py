"""Inventario interno y registro de movimientos."""

from decimal import Decimal
from typing import cast
from uuid import uuid4

from django import forms
from django.contrib import messages
from django.contrib.auth.decorators import login_required, permission_required
from django.core.exceptions import ValidationError
from django.core.paginator import Paginator
from django.http import Http404, HttpRequest, HttpResponse
from django.shortcuts import redirect, render
from django.views.decorators.http import require_POST

from apps.catalogo.models import Material
from apps.cuentas.models import Usuario
from apps.ventas.models import Pedido

from .disponible import cortado_sin_existencia, para_mostrar
from .models import ConteoFisico, MovimientoInventario, ResultadoRevision, TipoMovimiento
from .movimientos import aprobar_ajuste, registrar_conteo, registrar_movimiento
from .reservas import reservas_con_faltante
from .revisiones import revisar_materiales


def _saldos() -> list[Material]:
    """Materiales con lo cortado sin existencia y su disponible real (nunca negativo)."""
    materiales = list(Material.objects.all())
    huecos = cortado_sin_existencia(m.pk for m in materiales)
    for material in materiales:
        hueco = huecos.get(material.pk, Decimal(0))
        material.cortado_sin_existencia = hueco  # type: ignore[attr-defined]
        material.disponible_real = para_mostrar(material.disponible - hueco)  # type: ignore[attr-defined]
    return materiales


class MovimientoForm(forms.Form):
    material = forms.ModelChoiceField(queryset=Material.objects.all())
    tipo = forms.ChoiceField(choices=TipoMovimiento.choices)
    cantidad = forms.DecimalField(
        max_digits=12,
        decimal_places=2,
        help_text="Usa un signo positivo para entradas y negativo para consumos y mermas. "
        "En un ajuste, indica cuánto sumar o restar al saldo.",
    )
    motivo = forms.CharField(required=False, max_length=200, help_text="Obligatorio para ajustes.")
    referencia = forms.CharField(required=False, max_length=60)
    clave = forms.UUIDField(widget=forms.HiddenInput, initial=uuid4)


@login_required
@permission_required("inventario.registrar_movimiento", raise_exception=True)
def inventario(request: HttpRequest) -> HttpResponse:
    formulario = MovimientoForm(request.POST if request.method == "POST" else None)
    if request.method == "POST" and formulario.is_valid():
        datos = formulario.cleaned_data
        try:
            movimiento = registrar_movimiento(
                usuario=cast(Usuario, request.user),
                material_id=datos["material"].pk,
                tipo=datos["tipo"],
                cantidad=datos["cantidad"],
                motivo=datos["motivo"],
                referencia=datos["referencia"],
                clave=datos["clave"],
            )
        except Material.DoesNotExist:
            formulario.add_error("material", "El material ya no existe.")
        except ValidationError as error:
            formulario.add_error(None, error)
        else:
            if movimiento.aplicado_en:
                messages.success(request, "El movimiento quedó registrado.")
            else:
                messages.success(request, "El ajuste quedó pendiente de aprobación del dueño.")
            return redirect("inventario")
    movimientos = MovimientoInventario.objects.select_related(
        "material", "usuario", "aprobado_por"
    ).order_by("-creado_en", "-id")
    return render(
        request,
        "inventario/movimientos.html",
        {
            "formulario": formulario,
            "materiales": _saldos(),
            "movimientos": Paginator(movimientos, 25).get_page(request.GET.get("pagina")),
            "ajustes_pendientes": movimientos.filter(aplicado_en__isnull=True),
            "faltantes_reserva": reservas_con_faltante(),
        },
    )


@login_required
@permission_required("inventario.aprobar_ajuste", raise_exception=True)
@require_POST
def aprobar(request: HttpRequest, movimiento_id: int) -> HttpResponse:
    try:
        aprobar_ajuste(usuario=cast(Usuario, request.user), movimiento_id=movimiento_id)
    except MovimientoInventario.DoesNotExist as error:
        raise Http404 from error
    except ValidationError as error:
        messages.error(request, " ".join(error.messages))
    else:
        messages.success(request, "El ajuste quedó aprobado.")
    return redirect("inventario")


class ConteoForm(forms.Form):
    material = forms.ModelChoiceField(queryset=Material.objects.all())
    contado = forms.DecimalField(
        label="Cantidad contada", min_value=Decimal(0), max_digits=12, decimal_places=2
    )
    motivo = forms.CharField(max_length=200)
    clave = forms.UUIDField(widget=forms.HiddenInput, initial=uuid4)


@login_required
@permission_required("inventario.aprobar_ajuste", raise_exception=True)
def conteos(request: HttpRequest) -> HttpResponse:
    formulario = ConteoForm(request.POST if request.method == "POST" else None)
    if request.method == "POST" and formulario.is_valid():
        datos = formulario.cleaned_data
        try:
            registrar_conteo(
                cast(Usuario, request.user),
                datos["material"].pk,
                datos["contado"],
                datos["motivo"],
                datos["clave"],
            )
        except ValidationError as error:
            formulario.add_error(None, error)
        else:
            return redirect("conteos")
    filas = ConteoFisico.objects.select_related("material", "movimiento").order_by("-pk")
    return render(
        request,
        "inventario/conteos.html",
        {
            "formulario": formulario,
            "filas": Paginator(filas, 30).get_page(request.GET.get("pagina")),
        },
    )


class RevisionMaterialesForm(forms.Form):
    resultado = forms.ChoiceField(choices=ResultadoRevision.choices)
    fecha_reposicion = forms.DateField(required=False)
    motivo = forms.CharField(required=False, max_length=200)
    clave = forms.UUIDField(widget=forms.HiddenInput, initial=uuid4)


@login_required
@permission_required("inventario.revisar_materiales", raise_exception=True)
@require_POST
def revisar_pedido(request: HttpRequest, numero: int) -> HttpResponse:
    formulario = RevisionMaterialesForm(request.POST)
    usuario = cast(Usuario, request.user)
    destino_por_defecto = (
        "ventas:detalle" if usuario.has_perm("ventas.ver_bandeja") else "disponibilidad_materiales"
    )
    if not formulario.is_valid():
        messages.error(request, "Revisa el resultado, la fecha de reposición y la observación.")
        if destino_por_defecto == "ventas:detalle":
            return redirect("ventas:detalle", numero=numero)
        return redirect("disponibilidad_materiales")
    datos = formulario.cleaned_data
    try:
        revision = revisar_materiales(
            usuario=usuario,
            numero=numero,
            resultado=datos["resultado"],
            fecha_reposicion=datos.get("fecha_reposicion"),
            motivo=datos.get("motivo") or "",
            clave=datos["clave"],
        )
    except Pedido.DoesNotExist as error:
        raise Http404 from error
    except ValidationError as error:
        messages.error(request, " ".join(error.messages))
    else:
        if revision.resultado == ResultadoRevision.VISTO_BUENO:
            messages.success(
                request, f"Visto bueno de materiales registrado para el pedido N° {numero}."
            )
        else:
            messages.success(
                request,
                f"Faltante de materiales informado para el pedido N° {numero} "
                "y propuesta de compra actualizada.",
            )
    if destino_por_defecto == "ventas:detalle" and request.POST.get("volver_a"):
        return redirect("ventas:detalle", numero=numero)
    return redirect("disponibilidad_materiales")
