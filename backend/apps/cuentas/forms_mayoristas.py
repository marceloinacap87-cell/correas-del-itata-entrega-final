"""Formularios de la solicitud mayorista (HU-70) y de la decisión del dueño (HU-71)."""

from decimal import Decimal
from typing import Any
from uuid import uuid4

from django import forms
from django.core.validators import URLValidator

from apps.ventas.models import Categoria
from apps.ventas.rut import normalizar_rut, validar_rut

from .models import MAX_MOTIVO, ActividadPermitida, Region, TipoNegocio


class SolicitudMayoristaForm(forms.Form):
    declara_mayoria_edad = forms.BooleanField(label="Declaro que tengo 18 años o más")
    rut = forms.CharField(
        label="RUT de la empresa",
        max_length=12,
        validators=[validar_rut],
        help_text="Con guion y dígito verificador, por ejemplo 76.100.001-2.",
        widget=forms.TextInput(attrs={"autocomplete": "off", "inputmode": "text"}),
    )
    razon_social = forms.CharField(label="Razón social", max_length=150)
    giro = forms.CharField(label="Giro", max_length=150)
    tipo_negocio = forms.ChoiceField(
        label="Tipo de negocio", choices=[("", "Elige el tipo de negocio"), *TipoNegocio.choices]
    )
    tipo_negocio_otro = forms.CharField(
        label="Describe el negocio si elegiste «Otro»", max_length=120, required=False
    )
    sitio_web = forms.URLField(
        label="Sitio web (opcional)",
        max_length=200,
        required=False,
        assume_scheme="https",
        validators=[URLValidator(schemes=["http", "https"])],
    )
    redes = forms.CharField(
        label="Redes sociales (opcional)",
        max_length=200,
        required=False,
        help_text="Indica el nombre de la cuenta o su enlace.",
    )
    direccion = forms.CharField(
        label="Dirección comercial",
        max_length=200,
        widget=forms.TextInput(attrs={"autocomplete": "street-address"}),
    )
    comuna = forms.CharField(label="Comuna", max_length=80)
    region = forms.ChoiceField(label="Región", choices=[("", "Elige la región"), *Region.choices])
    telefono = forms.CharField(
        label="Teléfono",
        max_length=30,
        widget=forms.TextInput(attrs={"type": "tel", "autocomplete": "tel"}),
    )
    correo_facturacion = forms.EmailField(label="Correo de facturación", max_length=150)
    contacto_nombre = forms.CharField(
        label="Nombre del representante o propietario", max_length=120
    )
    contacto_cargo = forms.CharField(label="Cargo del contacto", max_length=80)
    volumen_mensual = forms.IntegerField(
        label="Volumen estimado mensual (correas)",
        min_value=1,
        max_value=1_000_000,
        widget=forms.NumberInput(attrs={"inputmode": "numeric"}),
    )
    acepta_terminos = forms.BooleanField(
        label="Acepto los términos de venta y la política de privacidad",
        error_messages={
            "required": "Debes aceptar los términos de venta y la política de privacidad."
        },
    )

    def clean_rut(self) -> str:
        return normalizar_rut(self.cleaned_data["rut"])

    def clean(self) -> dict[str, Any]:
        datos: dict[str, Any] = super().clean() or {}
        for campo, valor in list(datos.items()):
            if isinstance(valor, str):
                datos[campo] = " ".join(valor.split())
        if datos.get("tipo_negocio") == TipoNegocio.OTRO and not datos.get("tipo_negocio_otro"):
            self.add_error("tipo_negocio_otro", "Describe el tipo de negocio.")
        return datos


class AprobarSolicitudForm(forms.Form):
    categoria = forms.ChoiceField(
        label="Categoría",
        choices=Categoria.choices,
        widget=forms.Select(attrs={"aria-describedby": "ayuda-categoria"}),
    )
    plazo_pago_dias = forms.IntegerField(
        label="Plazo de pago (días)", min_value=0, max_value=365, initial=30
    )
    cupo_credito = forms.DecimalField(
        label="Cupo de crédito ($)",
        min_value=Decimal("0"),
        max_digits=12,
        decimal_places=0,
        initial=0,
    )
    vincular = forms.BooleanField(
        label="Vincular la cuenta a este cliente existente", required=False
    )
    motivo = forms.CharField(
        label="Comentario (opcional, queda en la bitácora)", max_length=MAX_MOTIVO, required=False
    )


class RechazarSolicitudForm(forms.Form):
    motivo = forms.CharField(
        label="Motivo del rechazo (se le informa al solicitante)",
        max_length=MAX_MOTIVO,
        widget=forms.Textarea(attrs={"rows": 3}),
    )


class ActividadPermitidaForm(forms.ModelForm):
    class Meta:
        model = ActividadPermitida
        fields = ("codigo", "glosa", "activa")


class ComentarioMayoristaForm(forms.Form):
    texto = forms.CharField(
        label="Comentario de revisión",
        max_length=MAX_MOTIVO,
        widget=forms.Textarea(attrs={"rows": 3}),
    )
    clave = forms.UUIDField(widget=forms.HiddenInput, initial=uuid4)
