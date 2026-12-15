"""Configuración privada del segundo paso por correo para desarrollo y demo local."""

import environ
from django.core.exceptions import ImproperlyConfigured
from django.core.validators import validate_email


def configurar_acceso_local(directorio, cuenta, nombre):
    env_local = environ.Env()
    archivo = directorio / ".env.acceso.local"
    if not archivo.is_file():
        return {}
    env_local.read_env(str(archivo), overwrite=True)
    if not env_local.bool("DEMO_SEGUNDO_FACTOR_CORREO", default=False):
        return {}
    destinatarios = tuple(env_local.list("DEMO_DESTINATARIOS_ACCESO", default=[]))
    if not destinatarios:
        raise ImproperlyConfigured("Faltan los destinatarios de acceso en .env.acceso.local.")
    for correo in destinatarios:
        validate_email(correo)
    gmail = directorio / ".env.gmail.local"
    if not gmail.is_file():
        raise ImproperlyConfigured("Falta .env.gmail.local para enviar códigos de acceso reales.")
    env_local.read_env(str(gmail), overwrite=True)
    clave = env_local("EMAIL_HOST_PASSWORD", default="")
    if not clave:
        raise ImproperlyConfigured("Falta la contraseña de aplicación del correo local.")
    return {
        "DEMO_SEGUNDO_FACTOR_CORREO": True,
        "DEMO_DESTINATARIOS_ACCESO": destinatarios,
        "ACCOUNT_LOGIN_BY_CODE_TIMEOUT": 300,
        "ACCOUNT_LOGIN_BY_CODE_MAX_ATTEMPTS": 3,
        "ACCOUNT_LOGIN_BY_CODE_FORMAT": {"length": 6, "numeric": True, "dashed": False},
        "EMAIL_BACKEND": "django.core.mail.backends.smtp.EmailBackend",
        "EMAIL_HOST": "smtp.gmail.com",
        "EMAIL_PORT": 587,
        "EMAIL_HOST_USER": cuenta,
        "EMAIL_HOST_PASSWORD": clave,
        "EMAIL_USE_TLS": True,
        "EMAIL_USE_SSL": False,
        "EMAIL_TIMEOUT": 10,
        "DEFAULT_FROM_EMAIL": f"{nombre} <{cuenta}>",
        "CORREO_PROVEEDOR": "gmail",
    }
