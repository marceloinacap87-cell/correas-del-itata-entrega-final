"""Aplicación local de defensa con PostgreSQL y documentos simulados."""

from .carga import *  # noqa: F403
from .carga import BASE_DIR, DATABASES, env

DATABASES["default"]["NAME"] = env("CARGA_DB_NAME", default="correas_defensa")
ROOT_URLCONF = "config.urls_defensa_local"
CELERY_TASK_ALWAYS_EAGER = True
OPENFACTURA_SIMULACION_HABILITADA = True

archivo_correo = BASE_DIR / ".env.defensa.local"
if archivo_correo.is_file():
    env.read_env(str(archivo_correo))
DEFENSA_CLAVE_SMTP = env("DEFENSA_CLAVE_SMTP", default="")
DEFENSA_DESTINATARIOS_CORREO = tuple(env.list("DEFENSA_DESTINATARIOS_CORREO", default=[]))
DEFENSA_ORIGEN = "http://127.0.0.1:8000"
ACCOUNT_LOGIN_BY_CODE_TIMEOUT = 300
ACCOUNT_LOGIN_BY_CODE_MAX_ATTEMPTS = 3
ACCOUNT_LOGIN_BY_CODE_FORMAT = {"length": 32, "numeric": False, "dashed": False}
