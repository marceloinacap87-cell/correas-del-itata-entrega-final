"""Demo con base aislada y pagos simulados; correo real solo con configuración privada."""

import os
from pathlib import Path

# Se fijan antes de importar base para ignorar conexiones heredadas de la consola.
os.environ.update(
    {
        "SECRET_KEY": "demo-local-sin-validez-en-produccion-talabarteria-chillan",
        "DATABASE_URL": "sqlite://:memory:",
        "REDIS_URL": "",
        "GOOGLE_CLIENT_ID": "",
        "GOOGLE_CLIENT_SECRET": "",
        "OPENFACTURA_MODO": "falso",
        "DJANGO_VITE_DEV_MODE": "false",
    }
)
os.environ.pop("CLAVE_DEMO", None)

from .base import *  # noqa: E402, F403
from .base import BASE_DIR  # noqa: E402

ES_DEMO_LOCAL = True
DIRECTORIO_DEMO = Path(BASE_DIR) / "datos_demo"
DEBUG = True
ALLOWED_HOSTS = ["127.0.0.1", "localhost", "testserver"]
DATABASES = {
    "default": {
        "ENGINE": "django.db.backends.sqlite3",
        "NAME": DIRECTORIO_DEMO / "catalogo.sqlite3",
    }
}
MEDIA_ROOT = DIRECTORIO_DEMO / "media"
STORAGES = {
    "default": {"BACKEND": "django.core.files.storage.FileSystemStorage"},
    "staticfiles": {"BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage"},
}
EMAIL_BACKEND = "django.core.mail.backends.console.EmailBackend"
CELERY_TASK_ALWAYS_EAGER = True
CELERY_BROKER_URL = "memory://"
# Si hay credenciales de prueba en el entorno o en .env, la demo abre Webpay Integración y
# Flow Sandbox.
# Nunca permite ambientes "produccion" en la demo para evitar cobros reales.
_pasarela_env = environ.Env()  # noqa: F405
_archivo_env = Path(BASE_DIR).parent / ".env"
_claves_demo_pasarela = (
    "FLOW_API_KEY",
    "FLOW_SECRET_KEY",
    "WEBPAY_CODIGO_COMERCIO",
    "WEBPAY_API_KEY",
)
if _archivo_env.exists():
    for _linea in _archivo_env.read_text(encoding="utf-8").splitlines():
        _linea = _linea.strip()
        if not _linea or _linea.startswith("#") or "=" not in _linea:
            continue
        _clave, _valor = _linea.split("=", 1)
        _clave = _clave.strip()
        if _clave in _claves_demo_pasarela and not os.environ.get(_clave):
            os.environ[_clave] = _valor.strip()
WEBPAY_CODIGO_COMERCIO = _pasarela_env("WEBPAY_CODIGO_COMERCIO", default="")
WEBPAY_API_KEY = _pasarela_env("WEBPAY_API_KEY", default="")
if WEBPAY_CODIGO_COMERCIO and WEBPAY_API_KEY:
    WEBPAY_MODO = "real"
    WEBPAY_AMBIENTE = "integracion"
    WEBPAY_SIMULACION_HABILITADA = False
else:
    WEBPAY_MODO = "falso"
    WEBPAY_SIMULACION_HABILITADA = True
FLOW_API_KEY = _pasarela_env("FLOW_API_KEY", default="")
FLOW_SECRET_KEY = _pasarela_env("FLOW_SECRET_KEY", default="")
if FLOW_API_KEY and FLOW_SECRET_KEY:
    FLOW_MODO = "real"
    FLOW_AMBIENTE = "sandbox"
    FLOW_SIMULACION_HABILITADA = False
else:
    FLOW_MODO = "falso"
    FLOW_SIMULACION_HABILITADA = True
TRANSFERENCIA_SIMULACION_HABILITADA = True
OPENFACTURA_SIMULACION_HABILITADA = True
VERIFICADOR_TRIBUTARIO = "simulado"
VERIFICADOR_TRIBUTARIO_SIMULACION_HABILITADA = True
SESSION_COOKIE_NAME = "demo_sessionid"
CSRF_COOKIE_NAME = "demo_csrftoken"

from .acceso_local import configurar_acceso_local  # noqa: E402
from .base import CUENTA_GOOGLE_EMPRESA, DIRECTORIO_REPO, NOMBRE_SITIO  # noqa: E402

globals().update(configurar_acceso_local(DIRECTORIO_REPO, CUENTA_GOOGLE_EMPRESA, NOMBRE_SITIO))

# Excepción de presentación autorizada el 13-11-2026.
DEMO_ACCESO_DIRECTO = True
DEMO_SEGUNDO_FACTOR_CORREO = False
ACCOUNT_EMAIL_VERIFICATION = "none"
ACCOUNT_EMAIL_VERIFICATION_BY_CODE_ENABLED = False
