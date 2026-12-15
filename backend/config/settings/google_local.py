"""Ingreso Google real sobre la base demo separada; correo y pagos siguen simulados."""

from pathlib import Path

from django.core.exceptions import ImproperlyConfigured

from .demo import *  # noqa: F403
from .demo import DIRECTORIO_REPO, SOCIALACCOUNT_PROVIDERS, env

_CREDENCIALES = Path(
    env("GOOGLE_CREDENCIALES_LOCAL", default=str(DIRECTORIO_REPO / ".env.google.local"))
)
if not _CREDENCIALES.is_file():
    raise ImproperlyConfigured("Falta la configuración privada local de Google OAuth.")
env.read_env(str(_CREDENCIALES), overwrite=True)
GOOGLE_CLIENT_ID = env("GOOGLE_CLIENT_ID", default="")
GOOGLE_CLIENT_SECRET = env("GOOGLE_CLIENT_SECRET", default="")
if not GOOGLE_CLIENT_ID or not GOOGLE_CLIENT_SECRET:
    raise ImproperlyConfigured("La configuración privada local de Google OAuth está incompleta.")
SOCIALACCOUNT_PROVIDERS = {
    "google": {
        **SOCIALACCOUNT_PROVIDERS["google"],
        "APPS": [{"client_id": GOOGLE_CLIENT_ID, "secret": GOOGLE_CLIENT_SECRET, "key": ""}],
    }
}
CORREO_PROVEEDOR = ""
SESSION_COOKIE_NAME = "google_local_sessionid"
CSRF_COOKIE_NAME = "google_local_csrftoken"
