"""Configuración común. Los valores sensibles vienen de variables de entorno (django-environ)."""

import os
from datetime import timedelta
from pathlib import Path
from typing import Any

import environ
from csp.constants import NONCE, SELF

BASE_DIR = Path(__file__).resolve().parent.parent.parent
DIRECTORIO_REPO = BASE_DIR.parent

env = environ.Env()
_ARCHIVO_ENV = DIRECTORIO_REPO / ".env"
# Las pruebas son herméticas: no leen el .env local.
if _ARCHIVO_ENV.exists() and not os.environ.get("DJANGO_SETTINGS_MODULE", "").endswith(
    (".test", ".demo", ".google_local", ".gmail_local")
):
    environ.Env.read_env(str(_ARCHIVO_ENV))

SECRET_KEY = env("SECRET_KEY")
DEBUG = env.bool("DEBUG", default=False)
ALLOWED_HOSTS = env.list("ALLOWED_HOSTS", default=["localhost", "127.0.0.1"])

# Marca del sitio (D-46): el nombre visible y el dominio pueden cambiar sin tocar la razón
# social, que es la empresa que emite boletas y facturas ante el SII.
NOMBRE_SITIO = env("NOMBRE_SITIO", default="Talabartería Chillán")
RAZON_SOCIAL = env("RAZON_SOCIAL", default="Correas del Itata SpA")
DOMINIO_SITIO = env("DOMINIO_SITIO", default="talabarteriachillan.cl")
CUENTA_GOOGLE_EMPRESA = env("CUENTA_GOOGLE_EMPRESA", default="talabarteria.chillan87@gmail.com")
CORREO_CONTACTO = env("CORREO_CONTACTO", default=CUENTA_GOOGLE_EMPRESA)

INSTALLED_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "django.contrib.humanize",
    # Terceros
    "rest_framework",
    "drf_spectacular",
    "django_filters",
    "allauth",
    "allauth.account",
    "allauth.mfa",
    "allauth.socialaccount",
    "allauth.socialaccount.providers.google",
    "rules.apps.AutodiscoverRulesConfig",
    "csp",
    "django_vite",
    "django_celery_beat",
    "django_ratelimit",
    # Dominio
    "apps.cuentas",
    "apps.catalogo",
    "apps.ventas",
    "apps.inventario",
    "apps.compras",
    "apps.planificacion",
    "apps.produccion",
    "apps.taller",
    "apps.facturacion",
    "apps.flujo",
    "apps.tienda",
    "apps.portal",
    "apps.indicadores",
    "apps.bi",
    "apps.integraciones",
    "apps.sitio",
    "apps.privacidad",
    "apps.notificaciones",
]

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "csp.middleware.CSPMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
    "allauth.account.middleware.AccountMiddleware",
    "apps.cuentas.middleware.ExpirarSesionInactivaMiddleware",
    "apps.cuentas.middleware.ExigirSegundoFactorMiddleware",
    "apps.cuentas.middleware.ElegirRolMiddleware",
]

ROOT_URLCONF = "config.urls"
WSGI_APPLICATION = "config.wsgi.application"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [BASE_DIR / "templates"],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
                "apps.notificaciones.context_processors.centro",
                "apps.cuentas.context_processors.marca",
                "apps.sitio.context_processors.sitio",
                "apps.privacidad.context_processors.aviso",
            ],
        },
    },
]

# Base de datos: PostgreSQL 17 en todos los ambientes con Docker. Sin DATABASE_URL se usa
# SQLite solo como respaldo local (decisión D-09): select_for_update no bloquea en SQLite.
DATABASES = {
    "default": env.db("DATABASE_URL", default=f"sqlite:///{BASE_DIR / 'db.sqlite3'}"),
}
DATABASES["default"]["ATOMIC_REQUESTS"] = False
DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

# HU-80: no inventar plazos legales; los fija la empresa con revisión jurídica.
PRIVACIDAD_PLAZO_DIAS = env.int("PRIVACIDAD_PLAZO_DIAS", default=0)
PRIVACIDAD_EXIGIR_POLITICA = True

AUTH_USER_MODEL = "cuentas.Usuario"
AUTHENTICATION_BACKENDS = [
    "rules.permissions.ObjectPermissionBackend",
    "django.contrib.auth.backends.ModelBackend",
    "allauth.account.auth_backends.AuthenticationBackend",
]

PASSWORD_HASHERS = [
    "django.contrib.auth.hashers.Argon2PasswordHasher",
    "django.contrib.auth.hashers.PBKDF2PasswordHasher",
]
AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"},
    {
        "NAME": "django.contrib.auth.password_validation.MinimumLengthValidator",
        "OPTIONS": {"min_length": 10},
    },
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]

# allauth: ingreso por correo con dos accesos separados (HU-72, D-47). Los trabajadores entran
# por /equipo/ingresar/ y no se registran (las cuentas las crea el dueño); los clientes entran
# por /ingresar/ y pueden crear su cuenta en /crear-cuenta/ con correo y clave o con Google.
ACCOUNT_USER_MODEL_USERNAME_FIELD = None
ACCOUNT_USER_MODEL_EMAIL_FIELD = "correo"
ACCOUNT_LOGIN_METHODS = {"email"}
ACCOUNT_SIGNUP_FIELDS = ["email*", "password1*", "password2*"]
# Verificación obligatoria con un código por correo (HU-69). El ingreso de los trabajadores la
# omite (apps.cuentas.forms.FormularioIngreso): sus cuentas las crea el dueño y siguen como antes.
# Con código, quien se registra no sale de la sesión y conserva su carro (HU-73).
ACCOUNT_EMAIL_VERIFICATION = "mandatory"
ACCOUNT_EMAIL_VERIFICATION_BY_CODE_ENABLED = True
ACCOUNT_PREVENT_ENUMERATION = True
ACCOUNT_ADAPTER = "apps.cuentas.adapters.AdaptadorCuentas"
ACCOUNT_FORMS = {"login": "apps.cuentas.forms.FormularioIngreso"}
# Campos propios del registro de clientes (nombre y privacidad), también en el de Google.
ACCOUNT_SIGNUP_FORM_CLASS = "apps.cuentas.forms_registro.CamposRegistroCliente"
ACCOUNT_LOGOUT_ON_PASSWORD_CHANGE = True
ACCOUNT_RATE_LIMITS = {"login_failed": "5/5m/ip,5/5m/key"}
# Restablecer la clave de un correo sin cuenta no envía nada y responde igual que con una
# cuenta existente: no revela qué correos están registrados.
ACCOUNT_EMAIL_UNKNOWN_ACCOUNTS = False
# /cuentas/login/ redirige al acceso que corresponde según `next` (apps.cuentas.views_ingreso).
LOGIN_URL = "account_login"
LOGIN_REDIRECT_URL = "inicio"  # El adaptador lo cambia según el rol.
ACCOUNT_LOGOUT_REDIRECT_URL = "account_login"
# Límites de django-ratelimit por acceso (POST por IP) y del registro de clientes. Se suman al
# de ingresos fallidos de allauth (5 cada 5 minutos por IP y por correo) y a los de Nginx.
INGRESO_CLIENTES_TASA = env("INGRESO_CLIENTES_TASA", default="20/5m")
INGRESO_TRABAJADORES_TASA = env("INGRESO_TRABAJADORES_TASA", default="10/5m")
REGISTRO_CLIENTES_TASA = env("REGISTRO_CLIENTES_TASA", default="5/h")
PREGUNTAS_TASA = env("PREGUNTAS_TASA", default="30/m")

# Google (allauth socialaccount, HU-69): solo crea o vincula cuentas de cliente. Nunca entra a
# una cuenta existente por coincidencia de correo ni la vincula sola: el adaptador
# apps.cuentas.adapters.AdaptadorGoogle lo impide además de estos ajustes. Sin credenciales, el
# botón no se muestra.
GOOGLE_CLIENT_ID = env("GOOGLE_CLIENT_ID", default="")
GOOGLE_CLIENT_SECRET = env("GOOGLE_CLIENT_SECRET", default="")
SOCIALACCOUNT_ADAPTER = "apps.cuentas.adapters.AdaptadorGoogle"
SOCIALACCOUNT_FORMS = {"signup": "apps.cuentas.forms_google.FormularioRegistroGoogle"}
# Siempre muestra el formulario de registro: ahí se acepta la política de privacidad.
SOCIALACCOUNT_AUTO_SIGNUP = False
SOCIALACCOUNT_EMAIL_AUTHENTICATION = False
SOCIALACCOUNT_EMAIL_AUTHENTICATION_AUTO_CONNECT = False
SOCIALACCOUNT_LOGIN_ON_GET = False
SOCIALACCOUNT_STORE_TOKENS = False
SOCIALACCOUNT_PROVIDERS: dict[str, dict[str, Any]] = {
    "google": {
        "APPS": (
            [{"client_id": GOOGLE_CLIENT_ID, "secret": GOOGLE_CLIENT_SECRET, "key": ""}]
            if GOOGLE_CLIENT_ID and GOOGLE_CLIENT_SECRET
            else []
        ),
        "SCOPE": ["openid", "profile", "email"],
        "AUTH_PARAMS": {"access_type": "online", "prompt": "select_account"},
        "OAUTH_PKCE_ENABLED": True,
        "EMAIL_AUTHENTICATION": False,
    }
}
# Formulario de Google en las páginas que muestran el botón (form-action): el POST a
# /cuentas/google/login/ responde con una redirección a Google, y form-action también se aplica
# a las redirecciones que siguen al envío de un formulario.
CSP_GOOGLE_FORM_ACTION = "https://accounts.google.com"
MFA_SUPPORTED_TYPES = ["totp", "recovery_codes"]
MFA_TOTP_ISSUER = NOMBRE_SITIO
MFA_FORMS = {"activate_totp": "apps.cuentas.forms_mfa.FormularioActivarTOTP"}

# Sesiones (01_DISENO.md §10): 8 h en general, 12 h para operarios (ver cuentas.signals
# y cuentas.forms.FormularioIngreso: allauth fija la expiración después de la señal).
SESSION_COOKIE_AGE = int(timedelta(hours=8).total_seconds())
SESSION_COOKIE_HTTPONLY = True
SESSION_COOKIE_SAMESITE = "Lax"
CSRF_COOKIE_SAMESITE = "Lax"
CSRF_FAILURE_VIEW = "apps.cuentas.csrf.rechazo_csrf"
SESION_HORAS_OPERARIO = 12
# Inactividad máxima (apps.cuentas.middleware.ExpirarSesionInactivaMiddleware): dueño y
# administración, y operario. La duración de arriba sigue siendo el máximo absoluto.
SESION_INACTIVIDAD_MINUTOS = env.int("SESION_INACTIVIDAD_MINUTOS", default=30)
SESION_INACTIVIDAD_MINUTOS_OPERARIO = env.int("SESION_INACTIVIDAD_MINUTOS_OPERARIO", default=120)
X_FRAME_OPTIONS = "DENY"
SECURE_REFERRER_POLICY = "same-origin"
SECURE_CONTENT_TYPE_NOSNIFF = True

LANGUAGE_CODE = "es-cl"
TIME_ZONE = env("TIME_ZONE", default="America/Santiago")
USE_I18N = True
USE_TZ = True
USE_THOUSAND_SEPARATOR = True
FORMAT_MODULE_PATH = ["config.formatos"]

STATIC_URL = "/static/"
STATIC_ROOT = BASE_DIR / "staticfiles"
STATICFILES_DIRS = [BASE_DIR / "static"]
MEDIA_URL = "/media/"
MEDIA_ROOT = Path(env("MEDIA_ROOT", default=str(BASE_DIR / "media")))

# django-vite: el build de Vite deja los archivos en static/dist (frontend/vite.config.ts).
DJANGO_VITE = {
    "default": {
        "dev_mode": env.bool("DJANGO_VITE_DEV_MODE", default=False),
        "dev_server_port": env.int("DJANGO_VITE_DEV_SERVER_PORT", default=5173),
        "static_url_prefix": "dist",
        "manifest_path": BASE_DIR / "static" / "dist" / ".vite" / "manifest.json",
    }
}

# CSP sin unsafe-inline; los scripts en línea llevan nonce.
CONTENT_SECURITY_POLICY: dict[str, dict[str, list[Any]]] = {
    "DIRECTIVES": {
        "default-src": [SELF],
        "script-src": [SELF, NONCE],
        "style-src": [SELF],
        "img-src": [SELF, "data:"],
        "font-src": [SELF],
        "connect-src": [SELF],
        "frame-ancestors": ["'none'"],
        "form-action": [SELF],
        "base-uri": [SELF],
        "object-src": ["'none'"],
    }
}

REST_FRAMEWORK = {
    "DEFAULT_AUTHENTICATION_CLASSES": [
        "rest_framework.authentication.SessionAuthentication",
    ],
    "DEFAULT_PERMISSION_CLASSES": ["rest_framework.permissions.IsAuthenticated"],
    "DEFAULT_SCHEMA_CLASS": "drf_spectacular.openapi.AutoSchema",
    "DEFAULT_FILTER_BACKENDS": ["django_filters.rest_framework.DjangoFilterBackend"],
}
SPECTACULAR_SETTINGS = {
    "TITLE": f"API {NOMBRE_SITIO}",
    "VERSION": "1.0.0",
    "SERVE_INCLUDE_SCHEMA": False,
    "SERVE_PERMISSIONS": ["rest_framework.permissions.IsAdminUser"],
}

# Celery: Redis solo como cola.
REDIS_URL = env("REDIS_URL", default="")
CELERY_BROKER_URL = REDIS_URL or "memory://"
CELERY_TIMEZONE = TIME_ZONE
CELERY_TASK_ACKS_LATE = True
CELERY_BEAT_SCHEDULER = "django_celery_beat.schedulers:DatabaseScheduler"

# Caché compartido para los límites de frecuencia (django-ratelimit y allauth). Con Redis
# se usa el backend de Django, cuyo incr es atómico (INCR de Redis); django-ratelimit solo
# reconoce oficialmente django-redis, por eso su aviso W001 se silencia. Sin Redis (solo
# desarrollo local sin Docker, D-09, un proceso) se usa memoria local y se silencian E003
# y W001. Producción siempre define REDIS_URL (infra/compose.prod.yml) y conserva E003.
SILENCED_SYSTEM_CHECKS: list[str] = []
if REDIS_URL:
    CACHES = {
        "default": {
            "BACKEND": "django.core.cache.backends.redis.RedisCache",
            "LOCATION": REDIS_URL,
            "KEY_PREFIX": "correas",
        }
    }
    SILENCED_SYSTEM_CHECKS.append("django_ratelimit.W001")
else:
    CACHES = {"default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache"}}
    SILENCED_SYSTEM_CHECKS += ["django_ratelimit.E003", "django_ratelimit.W001"]

# Tienda pública: límites contra abuso del checkout.
# Encargos nuevos por IP (formato de django-ratelimit: "5/h", "20/d").
TIENDA_CHECKOUT_TASA = env("TIENDA_CHECKOUT_TASA", default="5/h")
# Encargos con pago pendiente y vigentes permitidos por cuenta de cliente (D-44, D-47).
TIENDA_MAX_PENDIENTES_CUENTA = env.int(
    "TIENDA_MAX_PENDIENTES_CUENTA", default=env.int("TIENDA_MAX_PENDIENTES_CONTACTO", default=2)
)
# Espera tras el vencimiento antes de conciliar un encargo, para no competir con un retorno
# que llamó a commit justo antes de vencer. Debe superar 2 veces el timeout de Webpay (6 s).
TIENDA_MARGEN_CONCILIACION_SEGUNDOS = env.int("TIENDA_MARGEN_CONCILIACION_SEGUNDOS", default=120)
# Sin valor, la IP es REMOTE_ADDR (desarrollo). Producción la toma de X-Real-IP (prod.py).
RATELIMIT_IP_META_KEY = env("RATELIMIT_IP_META_KEY", default="") or None

# Integraciones: "falso" en desarrollo y pruebas.
OPENFACTURA_MODO = env("OPENFACTURA_MODO", default="falso")
VERIFICADOR_TRIBUTARIO = env("VERIFICADOR_TRIBUTARIO", default="")
VERIFICADOR_TRIBUTARIO_URL = env("VERIFICADOR_TRIBUTARIO_URL", default="")
VERIFICADOR_TRIBUTARIO_TOKEN = env("VERIFICADOR_TRIBUTARIO_TOKEN", default="")
VERIFICADOR_TRIBUTARIO_SIMULACION_HABILITADA = False
OPENFACTURA_API_KEY = env("OPENFACTURA_API_KEY", default="")
OPENFACTURA_EMISOR = env.json("OPENFACTURA_EMISOR", default={})
OPENFACTURA_SIMULACION_HABILITADA = False
COURIER_NOMBRE = env("COURIER_NOMBRE", default="")
COURIER_API_SECRETO = env("COURIER_API_SECRETO", default="")
# Secreto anterior, solo mientras dura una rotación; vacío el resto del tiempo.
COURIER_API_SECRETO_ANTERIOR = env("COURIER_API_SECRETO_ANTERIOR", default="")
WEBPAY_MODO = env("WEBPAY_MODO", default="falso")
WEBPAY_AMBIENTE = env("WEBPAY_AMBIENTE", default="integracion")
WEBPAY_CODIGO_COMERCIO = env("WEBPAY_CODIGO_COMERCIO", default="")
WEBPAY_API_KEY = env("WEBPAY_API_KEY", default="")
WEBPAY_SIMULACION_HABILITADA = False
FLOW_MODO = env("FLOW_MODO", default="falso")
FLOW_AMBIENTE = env("FLOW_AMBIENTE", default="sandbox")
FLOW_API_KEY = env("FLOW_API_KEY", default="")
FLOW_SECRET_KEY = env("FLOW_SECRET_KEY", default="")
FLOW_SIMULACION_HABILITADA = False
TRANSFERENCIA_SIMULACION_HABILITADA = False

CORREO_PROVEEDOR = env("CORREO_PROVEEDOR", default="")
_GMAIL = CORREO_PROVEEDOR == "gmail"
EMAIL_BACKEND = env(
    "CORREO_BACKEND",
    default=(
        "django.core.mail.backends.smtp.EmailBackend"
        if _GMAIL
        else "django.core.mail.backends.console.EmailBackend"
    ),
)
EMAIL_HOST = env("EMAIL_HOST", default="smtp.gmail.com" if _GMAIL else "localhost")
EMAIL_PORT = env.int("EMAIL_PORT", default=587 if _GMAIL else 25)
EMAIL_HOST_USER = env("EMAIL_HOST_USER", default=CUENTA_GOOGLE_EMPRESA if _GMAIL else "")
EMAIL_HOST_PASSWORD = env("EMAIL_HOST_PASSWORD", default="")
EMAIL_USE_TLS = env.bool("EMAIL_USE_TLS", default=_GMAIL)
EMAIL_USE_SSL = env.bool("EMAIL_USE_SSL", default=False)
EMAIL_TIMEOUT = env.int("EMAIL_TIMEOUT", default=10)
DEFAULT_FROM_EMAIL = env(
    "DEFAULT_FROM_EMAIL",
    default=f"{NOMBRE_SITIO} <{EMAIL_HOST_USER if _GMAIL else f'no-responder@{DOMINIO_SITIO}'}>",
)

# `correas.seguridad`: eventos de autenticación y sesión (apps.cuentas.signals), una línea
# por evento, sin correo, clave ni códigos. No se propaga a la raíz para no duplicarse.
LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "formatters": {
        "una_linea": {"format": "%(asctime)s %(levelname)s %(name)s %(message)s"},
    },
    "handlers": {
        "consola": {"class": "logging.StreamHandler"},
        "consola_seguridad": {"class": "logging.StreamHandler", "formatter": "una_linea"},
    },
    "root": {"handlers": ["consola"], "level": "INFO"},
    "loggers": {
        "correas.seguridad": {
            "handlers": ["consola_seguridad"],
            "level": "INFO",
            "propagate": False,
        },
    },
}
