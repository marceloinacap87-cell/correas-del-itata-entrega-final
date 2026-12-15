"""Formularios del catálogo web (HU-61 a HU-64)."""

from typing import Any, ClassVar

from django import forms

from apps.sitio.archivos import MAX_BYTES_IMAGEN, MB

from .models import Categoria, ColorCuero, FotoProducto, Producto

MOTIVO_AYUDA = "Queda en la bitácora."


def _motivo(ayuda: str = MOTIVO_AYUDA) -> forms.CharField:
    return forms.CharField(label="Motivo", max_length=120, help_text=ayuda)


class ProductoWebForm(forms.ModelForm):  # type: ignore[type-arg]
    """Ficha web de un producto: datos, categoría, modo de venta y publicación."""

    motivo = _motivo("Por ejemplo: producto nuevo de temporada. Queda en la bitácora.")

    class Meta:
        model = Producto
        fields: ClassVar = [
            "codigo",
            "nombre",
            "categoria",
            "descripcion",
            "ancho_cm",
            "orden",
            "modo_venta",
            "precio_desde",
            "precio_hasta",
            "publicado_web",
            "activo",
        ]
        widgets: ClassVar = {
            "descripcion": forms.Textarea(attrs={"rows": 4}),
            "modo_venta": forms.RadioSelect,
        }
        help_texts: ClassVar = {
            "modo_venta": "En línea exige variantes activas, precio vigente para consumidores, "
            "lista de materiales y tiempos estándar. Si no, el producto se cotiza.",
            "precio_desde": "Solo para cotizar. Sin precios, el sitio dice «Cotización "
            "personalizada».",
            "precio_hasta": "Solo para cotizar.",
            "activo": "Un producto inactivo no se vende ni se muestra.",
        }

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        self.fields["categoria"].queryset = Categoria.objects.order_by("orden", "nombre")  # type: ignore[attr-defined]
        self.fields["categoria"].empty_label = "Sin categoría"  # type: ignore[attr-defined]
        self.fields["ancho_cm"].initial = 0
        if self.instance.pk:
            # El código identifica al producto en pedidos, precios y tiempos: no se cambia.
            self.fields["codigo"].disabled = True

    def clean(self) -> dict[str, Any]:
        datos = super().clean() or {}
        desde, hasta = datos.get("precio_desde"), datos.get("precio_hasta")
        if desde is not None and hasta is not None and hasta < desde:
            self.add_error("precio_hasta", "Debe ser mayor o igual que el precio desde.")
        return datos


class PublicarForm(forms.Form):
    publicar = forms.TypedChoiceField(
        choices=[("1", "Publicar"), ("0", "Ocultar")], coerce=lambda v: v == "1"
    )
    motivo = _motivo()


class FotoForm(forms.Form):
    imagen = forms.FileField(
        label="Foto",
        help_text=f"JPEG, PNG o WebP de hasta {MAX_BYTES_IMAGEN // MB} MB. Se quitan los "
        "metadatos y se genera una miniatura.",
        widget=forms.ClearableFileInput(attrs={"accept": "image/jpeg,image/png,image/webp"}),
    )
    texto_alternativo = forms.CharField(
        label="Texto alternativo",
        max_length=200,
        help_text="Describe la foto para quien no puede verla, por ejemplo: cinturón café.",
    )
    motivo = _motivo()


class EditarFotoForm(forms.ModelForm):  # type: ignore[type-arg]
    motivo = _motivo()

    class Meta:
        model = FotoProducto
        fields: ClassVar = ["texto_alternativo", "orden"]


class QuitarFotoForm(forms.Form):
    motivo = _motivo()


class VarianteForm(forms.Form):
    color = forms.ChoiceField(label="Color")
    largo_cm = forms.IntegerField(label="Largo (cm)", min_value=1, max_value=300)
    motivo = _motivo()

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        self.fields["color"].choices = [  # type: ignore[attr-defined]
            ("", "Elige un color"),
            *ColorCuero.objects.filter(activo=True).values_list("codigo", "nombre"),
        ]


class CambiarVarianteForm(forms.Form):
    activa = forms.TypedChoiceField(
        choices=[("1", "Activar"), ("0", "Desactivar")], coerce=lambda v: v == "1"
    )
    motivo = _motivo()


class CategoriaForm(forms.ModelForm):  # type: ignore[type-arg]
    motivo = _motivo()

    class Meta:
        model = Categoria
        fields: ClassVar = ["nombre", "slug", "orden", "activa"]


class ColorForm(forms.ModelForm):  # type: ignore[type-arg]
    motivo = _motivo()

    class Meta:
        model = ColorCuero
        fields: ClassVar = ["codigo", "nombre", "orden", "activo"]

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        if self.instance.pk:
            self.fields["codigo"].disabled = True
            self.fields["codigo"].help_text = "El código no cambia: lo usan las variantes."
