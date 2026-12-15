"""Campos propios del registro de clientes (HU-69), comunes al correo y a Google.

allauth los agrega a su formulario de registro (ACCOUNT_SIGNUP_FORM_CLASS). Este módulo no
importa allauth: allauth lo importa mientras carga sus propios formularios.
"""

from typing import Any

from django import forms
from django.conf import settings
from django.http import HttpRequest


class CamposRegistroCliente(forms.Form):
    """Nombre y aceptación de la política de privacidad.

    El formulario no tiene rol, cliente ni permisos: el adaptador crea siempre un consumidor
    (apps.cuentas.adapters.AdaptadorCuentas.save_user), aunque el envío traiga otros campos.
    """

    nombre = forms.CharField(
        label="Nombre completo",
        max_length=120,
        widget=forms.TextInput(attrs={"autocomplete": "name"}),
    )
    acepta_privacidad = forms.BooleanField(
        label="Leí y acepto la política de privacidad y el tratamiento de mis datos personales",
        error_messages={
            "required": "Para crear la cuenta debes aceptar la política de privacidad."
        },
    )

    declara_mayoria_edad = forms.BooleanField(
        label="Declaro que tengo 18 años o más",
        error_messages={"required": "Debes ser mayor de edad para crear una cuenta."},
    )

    field_order = [
        "nombre",
        "email",
        "password1",
        "password2",
        "acepta_privacidad",
        "declara_mayoria_edad",
    ]

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        if settings.PRIVACIDAD_EXIGIR_POLITICA:
            from apps.privacidad.services import token_politica, vigente

            politica = vigente()
            self.fields["politica_token"] = forms.CharField(
                widget=forms.HiddenInput, initial=token_politica(politica) if politica else ""
            )

    def clean(self):
        datos = super().clean()
        from apps.privacidad.services import correo_cerrado

        if (datos or {}).get("email") and correo_cerrado(datos["email"]):
            raise forms.ValidationError(
                "No es posible registrar esta cuenta. Contacta a la empresa."
            )
        if settings.PRIVACIDAD_EXIGIR_POLITICA:
            from apps.privacidad.services import validar_politica

            validar_politica((datos or {}).get("politica_token", ""))
        return datos

    def clean_nombre(self) -> str:
        nombre = " ".join(self.cleaned_data["nombre"].split())
        if not nombre:
            raise forms.ValidationError("Escribe tu nombre.")
        return nombre

    def signup(self, request: HttpRequest, user: Any) -> None:
        """allauth lo llama después de guardar; los datos ya los guardó el adaptador."""
