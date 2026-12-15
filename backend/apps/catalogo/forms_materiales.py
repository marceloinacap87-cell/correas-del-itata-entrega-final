"""Formularios de las listas de materiales (HU-08)."""

import uuid
from decimal import Decimal
from typing import Any

from django import forms
from django.core.validators import MaxValueValidator, MinValueValidator

from .models import Material
from .services import ComponenteSolicitado

LINEAS_VACIAS = 2  # filas en blanco para agregar materiales a la versión nueva
MAX_MATERIALES = 20  # una correa usa unos 5 materiales; el tope evita formularios desbordados


class VersionListaForm(forms.Form):
    """Datos de la versión nueva: motivo, alcance y clave de idempotencia."""

    motivo = forms.CharField(
        label="Motivo del cambio",
        max_length=120,
        help_text="Por ejemplo: medición del rendimiento de la piel. Queda en la bitácora.",
    )
    aplicar_a_color = forms.BooleanField(
        label="Aplicar también a los otros largos de este producto en el mismo color",
        required=False,
    )
    # Clave de idempotencia (RN-06): un reenvío del formulario no crea otra versión.
    clave_operacion = forms.UUIDField(widget=forms.HiddenInput, initial=uuid.uuid4)


class LineaListaForm(forms.Form):
    """Un material de la lista; una fila vacía se ignora."""

    material = forms.ModelChoiceField(
        label="Material",
        queryset=Material.objects.order_by("tipo", "codigo"),
        required=False,
        empty_label="Elige el material",
    )
    cantidad = forms.DecimalField(
        label="Cantidad por correa",
        required=False,
        max_digits=12,
        decimal_places=6,
        validators=[MinValueValidator(Decimal("0.000001"))],
        help_text="Por correa. Una piel rinde 27,2 correas de 4 cm: se escribe 0,036765.",
    )
    holgura_pct = forms.DecimalField(
        label="Holgura (%)",
        required=False,
        max_digits=5,
        decimal_places=2,
        validators=[MinValueValidator(Decimal("0")), MaxValueValidator(Decimal("100"))],
        help_text="5 % para el cuero (RN-04); 0 para los demás materiales.",
    )

    def clean(self) -> dict[str, Any]:
        """Una fila con material exige cantidad, y una cantidad sin material es un error."""
        datos = super().clean() or {}
        if datos.get("material") and datos.get("cantidad") is None:
            self.add_error("cantidad", "Indica la cantidad por correa.")
        if datos.get("cantidad") is not None and not datos.get("material"):
            self.add_error("material", "Elige el material de esta fila.")
        return datos


class BaseLineasListaFormSet(forms.BaseFormSet):  # type: ignore[type-arg]
    """Conjunto de filas de la lista; entrega los componentes listos para el servicio."""

    def componentes(self) -> list[ComponenteSolicitado]:
        """Filas con material, en orden. Llamar después de is_valid()."""
        return [
            ComponenteSolicitado(
                material=f.cleaned_data["material"],
                cantidad=f.cleaned_data["cantidad"],
                holgura_pct=f.cleaned_data.get("holgura_pct") or Decimal(0),
            )
            for f in self.forms
            if f.cleaned_data.get("material")
        ]


LineasListaFormSet = forms.formset_factory(
    LineaListaForm,
    formset=BaseLineasListaFormSet,
    extra=LINEAS_VACIAS,
    max_num=MAX_MATERIALES,
    validate_max=True,
)
