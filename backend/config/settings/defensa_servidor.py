"""Sitio de evaluación HTTPS con PostgreSQL y confirmación por enlace."""

from django.core.exceptions import ImproperlyConfigured

from .prod import *  # noqa: F403
from .prod import (
    DATABASES,
    EMAIL_HOST_PASSWORD,
    FLOW_API_KEY,
    FLOW_MODO,
    FLOW_SECRET_KEY,
    WEBPAY_API_KEY,
    WEBPAY_CODIGO_COMERCIO,
    WEBPAY_MODO,
    env,
)

base_defensa = DATABASES["default"]
if (
    base_defensa["ENGINE"] != "django.db.backends.postgresql"
    or base_defensa["NAME"] != "correas_defensa"
):
    raise ImproperlyConfigured("El sitio de evaluación requiere PostgreSQL correas_defensa.")

DEFENSA_ORIGEN = "https://talabarteriachillan.cl"
DEFENSA_ORIGENES = (DEFENSA_ORIGEN, "https://www.talabarteriachillan.cl")
DEFENSA_CLAVE_SMTP = EMAIL_HOST_PASSWORD
DEFENSA_DESTINATARIOS_CORREO = tuple(env.list("DEFENSA_DESTINATARIOS_CORREO", default=[]))
# false: las cuentas @defensa.correas-itata.test ingresan sin el enlace por correo.
DEFENSA_ENLACE_CORREO = env.bool("DEFENSA_ENLACE_CORREO", default=True)
if not DEFENSA_DESTINATARIOS_CORREO or not DEFENSA_CLAVE_SMTP:
    raise ImproperlyConfigured("Configura el correo del segundo factor de evaluación.")

ACCOUNT_LOGIN_BY_CODE_TIMEOUT = 300
ACCOUNT_LOGIN_BY_CODE_MAX_ATTEMPTS = 3
ACCOUNT_LOGIN_BY_CODE_FORMAT = {"length": 32, "numeric": False, "dashed": False}
SESSION_COOKIE_NAME = "__Host-defensa-sessionid"
CSRF_COOKIE_NAME = "__Host-defensa-csrftoken"
OPENFACTURA_MODO = "falso"
OPENFACTURA_SIMULACION_HABILITADA = True
# Pasarelas de prueba: "real" en el entorno y con credenciales usa el sandbox oficial; en otro
# caso, el simulador local. El ambiente queda fijo: este sitio nunca cobra en producción.
WEBPAY_AMBIENTE = "integracion"
WEBPAY_SIMULACION_HABILITADA = not (
    WEBPAY_MODO == "real" and WEBPAY_CODIGO_COMERCIO and WEBPAY_API_KEY
)
WEBPAY_MODO = "falso" if WEBPAY_SIMULACION_HABILITADA else "real"
FLOW_AMBIENTE = "sandbox"
FLOW_SIMULACION_HABILITADA = not (FLOW_MODO == "real" and FLOW_API_KEY and FLOW_SECRET_KEY)
FLOW_MODO = "falso" if FLOW_SIMULACION_HABILITADA else "real"
TRANSFERENCIA_SIMULACION_HABILITADA = True
VERIFICADOR_TRIBUTARIO = "simulado"
VERIFICADOR_TRIBUTARIO_SIMULACION_HABILITADA = True
# Las propuestas del portal se entregan por el transporte de correo configurado.
EMAIL_BACKEND_PROPUESTAS = EMAIL_BACKEND  # noqa: F405
EMAIL_BACKEND = "django.core.mail.backends.locmem.EmailBackend"
