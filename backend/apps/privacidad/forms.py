import uuid

from django import forms

from .models import Solicitud
from .services import token_politica, validar_politica, vigente


class AceptarForm(forms.Form):
    politica_token = forms.CharField(widget=forms.HiddenInput)
    acepta = forms.BooleanField(label="Leí y acepto esta versión de la política de privacidad")

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        politica = vigente()
        if politica:
            self.fields["politica_token"].initial = token_politica(politica)

    def clean_politica_token(self):
        token = self.cleaned_data["politica_token"]
        validar_politica(token)
        return token


class SolicitudForm(forms.Form):
    referencia = forms.UUIDField(widget=forms.HiddenInput, initial=uuid.uuid4)
    tipo = forms.ChoiceField(label="Derecho que deseas ejercer", choices=Solicitud.Tipo.choices)
    detalle = forms.CharField(
        label="Explica tu solicitud sin adjuntar contraseñas ni documentos de identidad",
        max_length=2000,
        widget=forms.Textarea,
    )


class AtenderForm(forms.Form):
    version = forms.IntegerField(widget=forms.HiddenInput)
    estado = forms.ChoiceField(choices=Solicitud.Estado.choices)
    verificar = forms.BooleanField(
        required=False, label="Verifiqué identidad y legitimación por un medio proporcional"
    )
    vence_en = forms.DateField(
        label="Vencimiento según normativa aplicable",
        widget=forms.DateInput(attrs={"type": "date"}),
    )
    respuesta = forms.CharField(
        required=False,
        max_length=4000,
        label="Respuesta al titular o fundamento de la excepción",
        widget=forms.Textarea,
    )


class ExternaForm(SolicitudForm):
    contacto_externo = forms.EmailField(label="Contacto del solicitante externo")


class PublicarForm(forms.Form):
    version = forms.CharField(max_length=60, label="Versión")
    resumen = forms.CharField(max_length=200, label="Resumen del cambio")
    texto = forms.CharField(widget=forms.Textarea, label="Texto definitivo de la política")
    aprobada = forms.BooleanField(
        label=(
            "La empresa aprobó este texto y realizó su revisión jurídica; "
            "autorizo su publicación en este entorno"
        )
    )


class ConfirmarForm(forms.Form):
    confirmar = forms.BooleanField(label="Confirmo que deseo realizar esta acción")
