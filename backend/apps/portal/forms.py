"""Formularios del carro del portal (HU-03)."""

from typing import Any

from django import forms

from apps.ventas.forms import _opciones_variantes
from apps.ventas.models import Cliente

from .carro import MAX_CANTIDAD


class AgregarCarroForm(forms.Form):
    """Agrega una variante al carro; solo ofrece las que tienen precio vigente para el cliente."""

    variante = forms.TypedChoiceField(
        label="Producto, color y largo",
        coerce=int,
        error_messages={
            "required": "Elige el producto que quieres agregar.",
            "invalid_choice": "Ese producto ya no está disponible. Elige otro.",
        },
    )
    cantidad = forms.IntegerField(
        label="Cantidad",
        min_value=1,
        max_value=MAX_CANTIDAD,
        help_text="Si el producto ya está en el carro, se suma a lo que tenías.",
        error_messages={"required": "Indica cuántas correas quieres."},
    )

    def __init__(self, *args: Any, cliente: Cliente, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        self.fields["variante"].choices = _opciones_variantes(cliente)  # type: ignore[attr-defined]


class ActualizarCarroForm(forms.Form):
    """Fija la cantidad de una variante del carro; 0 la quita."""

    variante = forms.IntegerField(min_value=1)
    cantidad = forms.IntegerField(min_value=0, max_value=MAX_CANTIDAD)
