"""Registro con Google (HU-69): el correo viene verificado por Google y no se puede cambiar."""

from typing import Any

from allauth.socialaccount.forms import SignupForm


class FormularioRegistroGoogle(SignupForm):  # type: ignore[misc]
    """Pide el nombre y la aceptación de la política de privacidad antes de crear la cuenta.

    El correo queda fijo en el de Google: cambiarlo permitiría probar si otro correo ya tiene
    cuenta (el formulario de allauth lo avisa) o crear una cuenta con un correo no verificado.
    """

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        correo = self.fields.get("email")
        if correo is not None:
            correo.disabled = True
            correo.label = "Correo de tu cuenta de Google"
