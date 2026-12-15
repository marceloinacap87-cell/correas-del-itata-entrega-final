"""Configuración de producción en procesos aislados, sin .env ni servicios reales."""

import json
import os
import subprocess
import sys
from pathlib import Path

BASE = Path(__file__).resolve().parents[2]
SCRIPT = r"""
import json
import os
from pathlib import Path
from unittest.mock import patch
import environ
leer_env = environ.Env.read_env
permitidos = {Path(os.environ[k]).resolve() for k in
              ("GOOGLE_CREDENCIALES_LOCAL", "GMAIL_CREDENCIALES_LOCAL") if k in os.environ}
def leer_sintetico(ruta=None, **kwargs):
    if ruta and Path(ruta).resolve() in permitidos:
        return leer_env(ruta, **kwargs)
with patch.object(environ.Env, "read_env", side_effect=leer_sintetico):
    try:
        import django
        django.setup()
        from django.conf import settings
        from django.core.files.storage import default_storage
        from django.core.mail import get_connection
        correo = get_connection()
        salida = {
            "media_root": str(settings.MEDIA_ROOT),
            "base": str(settings.DATABASES["default"]["NAME"]),
            "correo": [
                getattr(correo, campo, None) for campo in ("host", "port", "use_tls", "timeout")
            ],
            "usuario_correo": getattr(correo, "username", None),
            "pagos": [
                settings.WEBPAY_MODO, settings.WEBPAY_AMBIENTE,
                settings.WEBPAY_SIMULACION_HABILITADA,
                settings.FLOW_MODO, settings.FLOW_AMBIENTE, settings.FLOW_SIMULACION_HABILITADA,
            ],
            "remitente": settings.DEFAULT_FROM_EMAIL,
            "contacto": settings.CORREO_CONTACTO,
            "google_activo": bool(settings.GOOGLE_CLIENT_ID and settings.GOOGLE_CLIENT_SECRET),
            "scopes": settings.SOCIALACCOUNT_PROVIDERS["google"]["SCOPE"],
            "vincular_por_correo": settings.SOCIALACCOUNT_EMAIL_AUTHENTICATION_AUTO_CONNECT,
            "backend": settings.STORAGES["default"]["BACKEND"],
            "img_src": settings.CONTENT_SECURITY_POLICY["DIRECTIVES"]["img-src"],
            "media_src": settings.CONTENT_SECURITY_POLICY["DIRECTIVES"].get("media-src"),
        }
        if "s3" in salida["backend"]:
            salida.update(bucket=default_storage.bucket_name,
                          endpoint=default_storage.endpoint_url,
                          url=default_storage.url("catalogo/fotos/prueba.webp"))
        print(json.dumps(salida))
    except Exception as error:
        print(json.dumps({"error": type(error).__name__, "detalle": str(error)}))
"""


def entorno(**variables):
    # Ninguna variable de credenciales o de conexiones del equipo pasa al proceso de prueba.
    env = {
        k: os.environ[k] for k in ("SYSTEMROOT", "WINDIR", "PATH", "TEMP", "TMP") if k in os.environ
    }
    env.update(
        {
            "DJANGO_SETTINGS_MODULE": "config.settings.prod",
            "SECRET_KEY": "configuracion-sintetica-de-prueba-que-no-es-un-secreto-real",
            "DATABASE_URL": "sqlite://:memory:",
            "REDIS_URL": "redis://127.0.0.1:6379/15",
            "ALLOWED_HOSTS": "example.test",
            "CORREO_BACKEND": "django.core.mail.backends.smtp.EmailBackend",
            "EMAIL_HOST": "smtp.example.invalid",
            "EMAIL_PORT": "587",
            "EMAIL_USE_TLS": "true",
            "EMAIL_TIMEOUT": "7",
            "AWS_EC2_METADATA_DISABLED": "true",
            **variables,
        }
    )
    env = {k: v for k, v in env.items() if v is not None}
    resultado = subprocess.run(  # noqa: S603 - intérprete y código fijos, entorno sintético
        [sys.executable, "-c", SCRIPT],
        cwd=BASE,
        env=env,
        capture_output=True,
        text=True,
        check=True,
        timeout=20,
    )
    return json.loads(resultado.stdout)


def test_smtp_y_media_local_configurados():
    datos = entorno(MEDIA_ROOT="/var/www/correas-itata-media")
    assert "error" not in datos
    assert datos["correo"] == ["smtp.example.invalid", 587, True, 7]
    assert Path(datos["media_root"]) == Path("/var/www/correas-itata-media")
    assert datos["backend"] == "django.core.files.storage.FileSystemStorage"
    assert datos["img_src"] == ["'self'", "data:"]


def test_produccion_rechaza_correo_de_consola():
    datos = entorno(CORREO_BACKEND="django.core.mail.backends.console.EmailBackend")
    assert datos["error"] == "ImproperlyConfigured"
    assert "CORREO_BACKEND" in datos["detalle"]


def test_spaces_usa_bucket_endpoint_y_csp_sin_conexion():
    datos = entorno(
        AWS_STORAGE_BUCKET_NAME="catalogo-sintetico",
        AWS_S3_ENDPOINT_URL="https://nyc3.example.invalid",
        AWS_S3_REGION_NAME="nyc3",
        AWS_ACCESS_KEY_ID="sintetica",
        AWS_SECRET_ACCESS_KEY="sintetica",
    )
    assert "error" not in datos
    assert datos["bucket"] == "catalogo-sintetico"
    assert datos["endpoint"] == "https://nyc3.example.invalid"
    assert datos["url"].startswith(
        "https://nyc3.example.invalid/catalogo-sintetico/catalogo/fotos/"
    )
    assert datos["img_src"] == ["'self'", "data:", "https://nyc3.example.invalid"]
    assert datos["media_src"] == ["'self'", "https://nyc3.example.invalid"]


def test_spaces_rechaza_endpoint_http():
    datos = entorno(
        AWS_STORAGE_BUCKET_NAME="sintetico", AWS_S3_ENDPOINT_URL="http://example.invalid"
    )
    assert datos["error"] == "ImproperlyConfigured"
    assert "HTTPS" in datos["detalle"]


def test_gmail_prepara_envio_y_google_con_permisos_de_identidad():
    datos = entorno(
        CORREO_PROVEEDOR="gmail",
        CORREO_BACKEND=None,
        EMAIL_HOST=None,
        EMAIL_PORT=None,
        EMAIL_USE_TLS=None,
        EMAIL_HOST_PASSWORD="clave-de-aplicacion-sintetica",
        GOOGLE_CLIENT_ID="prueba.apps.googleusercontent.com",
        GOOGLE_CLIENT_SECRET="prueba",
    )
    assert "error" not in datos
    assert datos["correo"] == ["smtp.gmail.com", 587, True, 7]
    assert datos["usuario_correo"] == "talabarteria.chillan87@gmail.com"
    assert datos["contacto"] == "talabarteria.chillan87@gmail.com"
    assert datos["remitente"] == "Talabartería Chillán <talabarteria.chillan87@gmail.com>"
    assert datos["google_activo"] is True
    assert datos["scopes"] == ["openid", "profile", "email"]
    assert datos["vincular_por_correo"] is False


def test_gmail_productivo_sin_clave_no_arranca():
    datos = entorno(CORREO_PROVEEDOR="gmail")
    assert datos["error"] == "ImproperlyConfigured"
    assert "EMAIL_HOST_PASSWORD" in datos["detalle"]


def test_integracion_local_google_gmail_no_usa_la_base_habitual(tmp_path):
    oauth = tmp_path / "google.env"
    oauth.write_text(
        "GOOGLE_CLIENT_ID=cliente-sintetico\nGOOGLE_CLIENT_SECRET=secreto-sintetico\n",
        encoding="utf-8",
    )
    gmail = tmp_path / "gmail.env"
    gmail.write_text("EMAIL_HOST_PASSWORD=clave-sintetica\n", encoding="utf-8")
    datos = entorno(
        DJANGO_SETTINGS_MODULE="config.settings.gmail_local",
        GOOGLE_CREDENCIALES_LOCAL=str(oauth),
        GMAIL_CREDENCIALES_LOCAL=str(gmail),
    )
    assert "error" not in datos
    assert datos["base"].replace("\\", "/").endswith("/datos_demo/catalogo.sqlite3")
    assert datos["correo"] == ["smtp.gmail.com", 587, True, 10]
    assert datos["google_activo"] is True
    assert datos["vincular_por_correo"] is False


CLAVES_PAGO = {
    "WEBPAY_CODIGO_COMERCIO": "comercio-sintetico",
    "WEBPAY_API_KEY": "sintetica",
    "FLOW_API_KEY": "sintetica",
    "FLOW_SECRET_KEY": "sintetica",
}


def entorno_defensa(**variables):
    datos = entorno(
        DJANGO_SETTINGS_MODULE="config.settings.defensa_servidor",
        DATABASE_URL="postgres://u:c@127.0.0.1:5432/correas_defensa",
        EMAIL_HOST_PASSWORD="sintetica",
        DEFENSA_DESTINATARIOS_CORREO="evaluacion@example.test",
        **variables,
    )
    assert "error" not in datos, datos
    return datos["pagos"]


def test_defensa_usa_los_sandbox_y_nunca_produccion():
    pagos = entorno_defensa(
        WEBPAY_MODO="real",
        WEBPAY_AMBIENTE="produccion",
        FLOW_MODO="real",
        FLOW_AMBIENTE="produccion",
        **CLAVES_PAGO,
    )
    assert pagos == ["real", "integracion", False, "real", "sandbox", False]


def test_defensa_vuelve_al_simulador_con_modo_falso_o_sin_credenciales():
    simulados = ["falso", "integracion", True, "falso", "sandbox", True]
    assert entorno_defensa(WEBPAY_MODO="falso", FLOW_MODO="falso", **CLAVES_PAGO) == simulados
    assert entorno_defensa(WEBPAY_MODO="real", FLOW_MODO="real") == simulados
