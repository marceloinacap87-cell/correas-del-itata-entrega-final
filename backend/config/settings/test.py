"""Pruebas: sin servicios externos y con hash rápido."""

import os

os.environ.setdefault("SECRET_KEY", "solo-para-pruebas")  # noqa: S105

from .base import *  # noqa: E402, F403
from .base import DJANGO_VITE  # noqa: E402

DEBUG = False
# Pruebas anteriores al versionado conservan su escenario; HU-80 lo activa expresamente.
PRIVACIDAD_EXIGIR_POLITICA = False
PASSWORD_HASHERS = ["django.contrib.auth.hashers.MD5PasswordHasher"]
EMAIL_BACKEND = "django.core.mail.backends.locmem.EmailBackend"
CELERY_TASK_ALWAYS_EAGER = True
CELERY_BROKER_URL = "memory://"
OPENFACTURA_MODO = "falso"
OPENFACTURA_SIMULACION_HABILITADA = True
VERIFICADOR_TRIBUTARIO = "simulado"
VERIFICADOR_TRIBUTARIO_SIMULACION_HABILITADA = True
WEBPAY_MODO = "falso"
WEBPAY_SIMULACION_HABILITADA = True
FLOW_MODO = "falso"
FLOW_SIMULACION_HABILITADA = True
TRANSFERENCIA_SIMULACION_HABILITADA = True
# Las plantillas no dependen del build de Vite en las pruebas.
DJANGO_VITE["default"]["dev_mode"] = True
ACCOUNT_RATE_LIMITS = False
# Herméticas: memoria local aunque el equipo tenga REDIS_URL. Las pruebas corren en un solo
# proceso, así que basta un caché no compartido: se silencian E003 y W001 de django-ratelimit.
CACHES = {"default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache"}}
SILENCED_SYSTEM_CHECKS = ["django_ratelimit.E003", "django_ratelimit.W001"]
RATELIMIT_IP_META_KEY = None
# Como ACCOUNT_RATE_LIMITS: apagado salvo en las pruebas que lo activan con `settings`.
RATELIMIT_ENABLE = False
