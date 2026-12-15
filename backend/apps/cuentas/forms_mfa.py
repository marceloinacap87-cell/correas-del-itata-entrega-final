"""Activación TOTP con un QR estable durante la sesión de configuración."""

import logging
import time

from allauth.core import context
from allauth.mfa.totp.forms import ActivateTOTPForm
from allauth.mfa.totp.internal.auth import SECRET_SESSION_KEY, format_hotp_value, hotp_value
from django.core.exceptions import ValidationError

logger = logging.getLogger("correas.seguridad")


class FormularioActivarTOTP(ActivateTOTPForm):
    def __init__(self, *args, **kwargs):
        anterior = context.request.session.get(SECRET_SESSION_KEY)
        super().__init__(*args, **kwargs)
        # allauth regenera en cada GET. Mantener la clave evita invalidar la cuenta
        # recién escaneada al actualizar la página o abrir otra pestaña.
        if anterior:
            self.secret = anterior
            context.request.session[SECRET_SESSION_KEY] = anterior
        self.fields["code"].widget.attrs.update(
            {"inputmode": "numeric", "maxlength": "6", "pattern": "[0-9]{6}"}
        )

    def clean_code(self):
        try:
            codigo = super().clean_code()
        except ValidationError as error:
            motivo = "limite_o_validacion"
            if error.code == "incorrect_code":
                codigo = self.cleaned_data.get("code", "").strip()
                contador = int(time.time()) // 30
                motivo = "no_coincide_con_qr_de_sesion"
                for diferencia in range(-10, 11):
                    if codigo == format_hotp_value(hotp_value(self.secret, contador + diferencia)):
                        motivo = "codigo_fuera_de_intervalo"
                        break
            logger.info(
                "evento=activacion_totp_rechazada usuario=%s motivo=%s", self.user.pk, motivo
            )
            raise
        logger.info("evento=activacion_totp_codigo_validado usuario=%s", self.user.pk)
        return codigo
