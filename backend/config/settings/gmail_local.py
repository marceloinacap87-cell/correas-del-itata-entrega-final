"""Google y envío Gmail reales sobre la base de prueba; pagos y documentos simulados."""

from pathlib import Path

from django.core.exceptions import ImproperlyConfigured

from .google_local import *  # noqa: F403
from .google_local import CUENTA_GOOGLE_EMPRESA, DIRECTORIO_REPO, NOMBRE_SITIO, env

_GMAIL_PRIVADO = Path(
    env("GMAIL_CREDENCIALES_LOCAL", default=str(DIRECTORIO_REPO / ".env.gmail.local"))
)
if not _GMAIL_PRIVADO.is_file():
    raise ImproperlyConfigured(
        "Ejecuta configurar-gmail.ps1 para guardar la contraseña de aplicación."
    )
env.read_env(str(_GMAIL_PRIVADO), overwrite=True)
EMAIL_HOST_PASSWORD = env("EMAIL_HOST_PASSWORD", default="")
if not EMAIL_HOST_PASSWORD:
    raise ImproperlyConfigured("Falta la contraseña de aplicación de Gmail.")
CORREO_PROVEEDOR = "gmail"
EMAIL_BACKEND = "django.core.mail.backends.smtp.EmailBackend"
EMAIL_HOST = "smtp.gmail.com"
EMAIL_PORT = 587
EMAIL_HOST_USER = CUENTA_GOOGLE_EMPRESA
EMAIL_USE_TLS = True
EMAIL_USE_SSL = False
EMAIL_TIMEOUT = 10
DEFAULT_FROM_EMAIL = f"{NOMBRE_SITIO} <{EMAIL_HOST_USER}>"
