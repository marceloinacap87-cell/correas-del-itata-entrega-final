"""Prueba de carga (RNF-02 y RNF-03): parecido a producción, sobre una base aparte.

Se sirve con Gunicorn y DEBUG=False, sin debug_toolbar y sin redirección HTTPS (la prueba
corre por HTTP en el equipo, sin Nginx). Usa la base `correas_carga` del mismo PostgreSQL,
para no tocar la base `correas` de desarrollo, y un prefijo de caché propio en Redis.
Las tareas de Celery no salen del proceso (broker en memoria): así el worker de desarrollo,
que lee la base `correas`, nunca recibe una tarea con identificadores de la base de carga.

Uso (desde la raíz del repositorio, ver backend/tests/carga/locustfile.py):
    docker compose -f infra/docker-compose.yml run -d --name correas-carga \
        -p 127.0.0.1:8001:8000 -e DJANGO_SETTINGS_MODULE=config.settings.carga \
        web gunicorn config.wsgi:application -w 3 --bind 0.0.0.0:8000
"""

from .base import *  # noqa: F403
from .base import DATABASES, DJANGO_VITE, REDIS_URL, env

DEBUG = False
ALLOWED_HOSTS = ["127.0.0.1", "localhost", "testserver"]
SECURE_SSL_REDIRECT = False
SESSION_COOKIE_SECURE = False
CSRF_COOKIE_SECURE = False

DATABASES["default"]["NAME"] = env("CARGA_DB_NAME", default="correas_carga")
# Conexiones persistentes, como haría un despliegue con Gunicorn.
DATABASES["default"]["CONN_MAX_AGE"] = 60

# Siempre el build de Vite (manifest en static/dist), nunca el servidor de desarrollo.
DJANGO_VITE["default"]["dev_mode"] = False

CELERY_BROKER_URL = "memory://"
CELERY_TASK_ALWAYS_EAGER = False

if REDIS_URL:
    CACHES = {
        "default": {
            "BACKEND": "django.core.cache.backends.redis.RedisCache",
            "LOCATION": REDIS_URL,
            "KEY_PREFIX": "correas-carga",
        }
    }

OPENFACTURA_MODO = "falso"
OPENFACTURA_SIMULACION_HABILITADA = env.bool("CARGA_DTE_SIMULADOS", default=False)
WEBPAY_MODO = "falso"
EMAIL_BACKEND = "django.core.mail.backends.locmem.EmailBackend"

# Sin el registro de cada petición de la consola: la prueba mide la aplicación, no el log.
LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "handlers": {"consola": {"class": "logging.StreamHandler"}},
    "root": {"handlers": ["consola"], "level": "WARNING"},
}
