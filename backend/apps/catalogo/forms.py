"""Formularios de la gestión de precios (HU-06)."""

import uuid

from django import forms
from django.utils import timezone

from apps.ventas.models import Cliente

from .models import CanalPrecio, Producto
from .services import TipoMonto


class FiltroPreciosForm(forms.Form):
    """Filtro del historial de precios por producto."""

    producto = forms.ModelChoiceField(
        label="Producto",
        queryset=Producto.objects.order_by("codigo"),
        required=False,
        empty_label="Todos",
    )


class PrecioForm(forms.Form):
    """Registro de un precio nuevo; el servicio valida las reglas y convierte a neto."""

    producto = forms.ModelChoiceField(
        label="Producto",
        queryset=Producto.objects.filter(activo=True).order_by("codigo"),
        empty_label="Elige el producto",
    )
    canal = forms.ChoiceField(label="Canal", choices=[("", "Elige el canal"), *CanalPrecio.choices])
    cliente = forms.ModelChoiceField(
        label="Cliente",
        queryset=Cliente.objects.order_by("codigo", "razon_social"),
        required=False,
        empty_label="Precio general del canal",
        help_text="Elige un cliente solo si tiene un precio especial.",
    )
    monto = forms.IntegerField(label="Monto en pesos", min_value=1, max_value=99_999_999)
    tipo_monto = forms.ChoiceField(
        label="El monto es",
        choices=[(TipoMonto.NETO, "Neto, sin IVA"), (TipoMonto.CON_IVA, "Con IVA incluido")],
        initial=TipoMonto.NETO,
        widget=forms.RadioSelect,
    )
    vigente_desde = forms.DateField(
        label="Vigente desde",
        help_text="Desde hoy o una fecha futura.",
        widget=forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d"),
        initial=timezone.localdate,
    )
    motivo = forms.CharField(
        label="Motivo",
        max_length=120,
        help_text="Por ejemplo: alza del cuero o acuerdo con el cliente. Queda en la bitácora.",
    )
    # Clave de idempotencia (RN-06): se genera al abrir el formulario y evita registrar dos
    # veces el mismo precio si se envía de nuevo.
    clave_operacion = forms.UUIDField(widget=forms.HiddenInput, initial=uuid.uuid4)

    def __init__(self, *args: object, **kwargs: object) -> None:
        super().__init__(*args, **kwargs)  # type: ignore[arg-type]
        self.fields["vigente_desde"].widget.attrs["min"] = timezone.localdate().isoformat()


class AnularPrecioForm(forms.Form):
    """Motivo de la anulación de un precio que aún no se aplica."""

    motivo = forms.CharField(
        label="Motivo de la anulación",
        max_length=120,
        help_text="Queda en la bitácora.",
    )
