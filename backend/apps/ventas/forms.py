"""Formularios de ventas: filtro de la bandeja, pedido interno y solicitud del portal."""

import uuid
from decimal import Decimal
from itertools import groupby
from typing import Any, cast

from django import forms
from django.core.validators import MinValueValidator
from django.utils import timezone

from apps.catalogo.models import Variante
from apps.catalogo.services import precios_vigentes

from .models import Canal, Cliente, EstadoPedido
from .services import MAX_LINEAS, PLAZO_MAXIMO_PREFERIDO, LineaSolicitada

# Filas vacías que se muestran de entrada en el formulario de líneas.
LINEAS_EXTRA = 4


class FiltroBandejaForm(forms.Form):
    """Filtros de la bandeja: texto (número o cliente), canal y estado."""

    buscar = forms.CharField(label="Buscar", required=False, max_length=60)
    canal = forms.ChoiceField(
        label="Canal", required=False, choices=[("", "Todos"), *Canal.choices]
    )
    estado = forms.ChoiceField(
        label="Estado", required=False, choices=[("", "Todos"), *EstadoPedido.choices]
    )


class PedidoForm(forms.Form):
    """Cabecera del pedido interno (HU-01); las líneas van en un conjunto aparte."""

    cliente = forms.ModelChoiceField(
        label="Cliente",
        queryset=Cliente.objects.order_by("codigo", "razon_social"),
        empty_label="Elige el cliente",
    )
    canal = forms.ChoiceField(label="Canal", choices=[("", "Elige el canal"), *Canal.choices])
    fecha_solicitada = forms.DateField(
        label="Fecha solicitada por el cliente",
        required=False,
        widget=forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d"),
    )
    monto_abono = forms.IntegerField(
        label="Abono recibido por transferencia (CLP)",
        required=False,
        min_value=1,
        max_value=9_999_999_999,
        help_text="Solo para consumidores. Ingresa el monto recibido hoy, desde el 50 % del total.",
    )
    motivo_precio = forms.CharField(
        label="Motivo del precio manual",
        required=False,
        max_length=120,
        help_text="Obligatorio si cambias el precio vigente de alguna línea; queda en la bitácora.",
    )
    # Clave de idempotencia (RN-06): un doble envío del mismo formulario no duplica el pedido.
    clave_operacion = forms.UUIDField(widget=forms.HiddenInput, initial=uuid.uuid4)


def _opciones_variantes(cliente: Cliente | None = None) -> list[tuple[str, Any]]:
    """Variantes activas agrupadas por producto; con cliente, solo las que tienen precio."""
    variantes = (
        Variante.objects.filter(activa=True, producto__activo=True)
        .select_related("producto")
        .order_by("producto__codigo", "color", "largo_cm")
    )
    if cliente is not None:
        productos = set(variantes.values_list("producto_id", flat=True))
        con_precio = precios_vigentes(productos, cliente, timezone.localdate())
        variantes = variantes.filter(producto_id__in=con_precio)
    opciones: list[tuple[str, Any]] = [("", "Elige producto, color y largo")]
    for producto, grupo in groupby(variantes, key=lambda variante: variante.producto):
        opciones.append(
            (
                str(producto),
                [
                    (str(variante.pk), f"{variante.get_color_display()} {variante.largo_cm} cm")
                    for variante in grupo
                ],
            )
        )
    return opciones


class LineaForm(forms.Form):
    """Una línea del pedido; una fila completamente vacía se ignora."""

    variante = forms.ChoiceField(
        label="Producto",
        required=False,  # el error propio de clean() explica qué falta
        error_messages={"invalid_choice": "Ese producto ya no está disponible. Elige otro."},
    )
    cantidad = forms.IntegerField(label="Cantidad", min_value=1, required=False)
    precio_neto = forms.DecimalField(
        label="Precio neto",
        required=False,
        max_digits=12,
        decimal_places=2,
        validators=[MinValueValidator(Decimal("1"))],
        help_text="Déjalo vacío para usar el precio vigente del cliente o canal.",
    )

    def __init__(self, *args: Any, opciones: list[tuple[str, Any]] | None = None, **kwargs: Any):
        super().__init__(*args, **kwargs)
        cast(forms.ChoiceField, self.fields["variante"]).choices = opciones or _opciones_variantes()

    def clean(self) -> dict[str, Any]:
        """Exige producto y cantidad juntos: una fila a medias es un error, no se descarta."""
        datos = super().clean() or {}
        if datos.get("variante") and not datos.get("cantidad"):
            self.add_error("cantidad", "Indica la cantidad de correas.")
        if datos.get("cantidad") and not datos.get("variante") and "variante" not in self.errors:
            self.add_error("variante", "Elige el producto de esta línea.")
        return datos


class BaseLineasFormSet(forms.BaseFormSet):  # type: ignore[type-arg]
    """Conjunto de líneas que comparte una sola lista de opciones.

    Las opciones se calculan una vez para todas las filas (evita una consulta por fila) y, si
    hay cliente, solo incluyen productos con precio vigente para él.
    """

    def __init__(self, *args: Any, cliente: Cliente | None = None, **kwargs: Any) -> None:
        self._opciones = _opciones_variantes(cliente)
        super().__init__(*args, **kwargs)
        self.error_messages = {  # type: ignore[has-type]
            **self.error_messages,  # type: ignore[has-type]
            "too_many_forms": "Puedes indicar como máximo %(num)d líneas por pedido.",
        }

    def get_form_kwargs(self, index: int | None) -> dict[str, Any]:
        return {**super().get_form_kwargs(index), "opciones": self._opciones}

    def lineas(self) -> list[LineaSolicitada]:
        """Líneas con datos, en orden. Llamar después de is_valid()."""
        con_datos = [
            formulario.cleaned_data
            for formulario in self.forms
            if formulario.cleaned_data.get("variante")
        ]
        variantes = Variante.objects.select_related("producto").in_bulk(
            [int(datos["variante"]) for datos in con_datos]
        )
        return [
            LineaSolicitada(
                variante=variantes[int(datos["variante"])],
                cantidad=datos["cantidad"],
                precio_neto=datos.get("precio_neto"),
            )
            for datos in con_datos
        ]


LineasFormSet = forms.formset_factory(
    LineaForm,
    formset=BaseLineasFormSet,
    extra=LINEAS_EXTRA,
    max_num=MAX_LINEAS,
    validate_max=True,
)


class SolicitudPortalForm(forms.Form):
    """Fecha preferida y clave de idempotencia de la solicitud del portal (HU-02)."""

    fecha_solicitada = forms.DateField(
        label="Fecha preferida de entrega",
        required=False,
        help_text="La fecha en que te gustaría recibirlo. La empresa te confirmará la fecha real.",
        widget=forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d"),
    )
    clave_operacion = forms.UUIDField(widget=forms.HiddenInput, initial=uuid.uuid4)

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        # Límites del selector de fecha; el servicio vuelve a validarlos (D-17).
        hoy = timezone.localdate()
        self.fields["fecha_solicitada"].widget.attrs.update(
            {"min": hoy.isoformat(), "max": (hoy + PLAZO_MAXIMO_PREFERIDO).isoformat()}
        )


class LineaPortalForm(LineaForm):
    """En el portal el cliente no indica precios: se aplica el vigente."""

    precio_neto = None  # type: ignore[assignment]


PortalLineasFormSet = forms.formset_factory(
    LineaPortalForm,
    formset=BaseLineasFormSet,
    extra=LINEAS_EXTRA,
    max_num=MAX_LINEAS,
    validate_max=True,
)
