"""Producción (DigitalOcean): detrás de Nginx con TLS."""

from pathlib import Path
from urllib.parse import urlsplit

from django.core.exceptions import ImproperlyConfigured

from .base import *  # noqa: F403
from .base import (
    CONTENT_SECURITY_POLICY,
    CORREO_PROVEEDOR,
    EMAIL_BACKEND,
    EMAIL_HOST_PASSWORD,
    EMAIL_HOST_USER,
    SILENCED_SYSTEM_CHECKS,
    env,
)

DEBUG = False
SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")
SECURE_SSL_REDIRECT = True
SECURE_REDIRECT_EXEMPT = [r"^salud/$"]
SESSION_COOKIE_SECURE = True
CSRF_COOKIE_SECURE = True
# Prefijo __Host-: el navegador solo acepta la cookie con Secure, Path=/ y sin Domain, así
# que un subdominio no puede fijarla ni pisarla. Solo aquí: por HTTP (desarrollo) se rechaza.
# El token CSRF lo entrega el servidor (get_token) y el frontend no lee la cookie por nombre.
SESSION_COOKIE_NAME = "__Host-sessionid"
CSRF_COOKIE_NAME = "__Host-csrftoken"
SECURE_HSTS_SECONDS = 31_536_000
SECURE_HSTS_INCLUDE_SUBDOMAINS = True
SECURE_HSTS_PRELOAD = False  # D-12: no se inscribe el dominio en la lista de precarga.
SILENCED_SYSTEM_CHECKS = [
    *(c for c in SILENCED_SYSTEM_CHECKS if c != "django_ratelimit.E003"),
    "security.W021",
]
# Nginx es el único borde público (web solo expone 8000 en la red interna) y fija
# X-Real-IP = $remote_addr, que el cliente no puede falsear. X-Forwarded-For no sirve: Nginx
# agrega la IP al final de lo que mande el cliente.
RATELIMIT_IP_META_KEY = env("RATELIMIT_IP_META_KEY", default="") or "HTTP_X_REAL_IP"
# Lo mismo para los límites de allauth (5 ingresos fallidos por IP): sin esto, allauth usa
# REMOTE_ADDR, que detrás de Nginx es la IP del proxy, y 5 fallos bloquearían a todo el
# personal. Nombre del ajuste verificado en allauth 65.21 (allauth/app_settings.py).
ALLAUTH_TRUSTED_CLIENT_IP_HEADER = "X-Real-IP"
CSRF_TRUSTED_ORIGINS = env.list("CSRF_TRUSTED_ORIGINS", default=[])

# Misma ruta persistente que los alias de Nginx y el volumen de Compose.
MEDIA_ROOT = Path(env("MEDIA_ROOT", default="/var/www/correas-itata-media"))

# En producción nunca escribir códigos de verificación en los logs ni descartarlos.
if EMAIL_BACKEND in {
    "django.core.mail.backends.console.EmailBackend",
    "django.core.mail.backends.locmem.EmailBackend",
    "django.core.mail.backends.dummy.EmailBackend",
    "django.core.mail.backends.filebased.EmailBackend",
}:
    raise ImproperlyConfigured("Configura CORREO_BACKEND con un proveedor de envío en producción.")
if CORREO_PROVEEDOR == "gmail" and (not EMAIL_HOST_USER or not EMAIL_HOST_PASSWORD):
    raise ImproperlyConfigured(
        "Gmail requiere EMAIL_HOST_USER y una contraseña de aplicación en EMAIL_HOST_PASSWORD."
    )

# Archivos en DigitalOcean Spaces cuando hay bucket configurado. OPTIONS evita depender de
# variables AWS que django-storages no transforma automáticamente en ajustes Django.
bucket = env("AWS_STORAGE_BUCKET_NAME", default="")
if bucket:
    endpoint = env("AWS_S3_ENDPOINT_URL", default="")
    direccion = urlsplit(endpoint)
    if (
        direccion.scheme != "https"
        or not direccion.hostname
        or direccion.username
        or direccion.password
    ):
        raise ImproperlyConfigured("AWS_S3_ENDPOINT_URL debe ser una URL HTTPS sin credenciales.")
    STORAGES = {
        "default": {
            "BACKEND": "storages.backends.s3.S3Storage",
            "OPTIONS": {
                "bucket_name": bucket,
                "endpoint_url": endpoint,
                "region_name": env("AWS_S3_REGION_NAME", default="") or None,
                "access_key": env("AWS_ACCESS_KEY_ID", default="") or None,
                "secret_key": env("AWS_SECRET_ACCESS_KEY", default="") or None,
                "addressing_style": "path",
                "file_overwrite": False,
            },
        },
        "staticfiles": {"BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage"},
    }
    # Las URL de medios usan el endpoint exacto (estilo path), sin comodines de CSP.
    origen = f"https://{direccion.netloc}"
    CONTENT_SECURITY_POLICY = {
        "DIRECTIVES": {
            **CONTENT_SECURITY_POLICY["DIRECTIVES"],
            "img-src": [*CONTENT_SECURITY_POLICY["DIRECTIVES"]["img-src"], origen],
            "media-src": ["'self'", origen],
        }
    }
