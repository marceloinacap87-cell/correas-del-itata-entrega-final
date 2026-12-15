"""Demo HTTPS aislada en el servidor; conserva las protecciones de producción."""

import os

os.environ["OPENFACTURA_MODO"] = "falso"

from .prod import *  # noqa: E402, F403
from .prod import BASE_DIR  # noqa: E402

ES_DEMO_LOCAL = True
ES_DEMO_SERVIDOR = True
# Destinatarios privados definidos en el entorno, exclusivos de esta demostración.
DEMO_SEGUNDO_FACTOR_CORREO = os.environ.get("DEMO_SEGUNDO_FACTOR_CORREO") == "true"
DEMO_DESTINATARIOS_ACCESO = tuple(
    correo.strip()
    for correo in os.environ.get("DEMO_DESTINATARIOS_ACCESO", "").split(",")
    if correo.strip()
)
ACCOUNT_LOGIN_BY_CODE_TIMEOUT = 300
ACCOUNT_LOGIN_BY_CODE_MAX_ATTEMPTS = 3
ACCOUNT_LOGIN_BY_CODE_FORMAT = {"length": 6, "numeric": True, "dashed": False}
DATABASES = {
    "default": {
        "ENGINE": "django.db.backends.sqlite3",
        "NAME": BASE_DIR / "datos_demo" / "catalogo.sqlite3",
        "OPTIONS": {"timeout": 30},
    }
}
WEBPAY_CODIGO_COMERCIO = os.environ.get("WEBPAY_CODIGO_COMERCIO", "").strip()
WEBPAY_API_KEY = os.environ.get("WEBPAY_API_KEY", "").strip()
if WEBPAY_CODIGO_COMERCIO and WEBPAY_API_KEY:
    WEBPAY_MODO = "real"
    WEBPAY_AMBIENTE = "integracion"
    WEBPAY_SIMULACION_HABILITADA = False
else:
    WEBPAY_MODO = "falso"
    WEBPAY_SIMULACION_HABILITADA = True
FLOW_API_KEY = os.environ.get("FLOW_API_KEY", "").strip()
FLOW_SECRET_KEY = os.environ.get("FLOW_SECRET_KEY", "").strip()
if FLOW_API_KEY and FLOW_SECRET_KEY:
    FLOW_MODO = "real"
    FLOW_AMBIENTE = "sandbox"
    FLOW_SIMULACION_HABILITADA = False
else:
    FLOW_MODO = "falso"
    FLOW_SIMULACION_HABILITADA = True
TRANSFERENCIA_SIMULACION_HABILITADA = True
OPENFACTURA_SIMULACION_HABILITADA = True
SESSION_COOKIE_NAME = "__Host-demo-sessionid"
CSRF_COOKIE_NAME = "__Host-demo-csrftoken"

# Excepción de presentación; conserva HTTPS, roles y permisos.
DEMO_ACCESO_DIRECTO = True
DEMO_SEGUNDO_FACTOR_CORREO = False
ACCOUNT_EMAIL_VERIFICATION = "none"
ACCOUNT_EMAIL_VERIFICATION_BY_CODE_ENABLED = False
