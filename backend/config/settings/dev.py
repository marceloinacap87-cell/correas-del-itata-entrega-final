"""Desarrollo local."""

from .base import *  # noqa: F403
from .base import CONTENT_SECURITY_POLICY, DJANGO_VITE, INSTALLED_APPS, MIDDLEWARE, env

DEBUG = True
ES_DESARROLLO_LOCAL = True
WEBPAY_SIMULACION_HABILITADA = True
FLOW_SIMULACION_HABILITADA = True
TRANSFERENCIA_SIMULACION_HABILITADA = True
OPENFACTURA_SIMULACION_HABILITADA = True
INSTALLED_APPS = [*INSTALLED_APPS, "debug_toolbar"]
MIDDLEWARE = ["debug_toolbar.middleware.DebugToolbarMiddleware", *MIDDLEWARE]
INTERNAL_IPS = ["127.0.0.1"]

# Vite en modo dev sirve los módulos desde otro puerto y usa WebSocket para HMR.
_VITE = f"http://localhost:{DJANGO_VITE['default']['dev_server_port']}"
_directivas = CONTENT_SECURITY_POLICY["DIRECTIVES"]
_directivas["script-src"] = [*_directivas["script-src"], _VITE]
# Vite inyecta los estilos con <style> en modo dev; en producción se sirven como archivo.
_directivas["style-src"] = [*_directivas["style-src"], _VITE, "'unsafe-inline'"]
_directivas["connect-src"] = [
    *_directivas["connect-src"],
    _VITE,
    f"ws://localhost:{DJANGO_VITE['default']['dev_server_port']}",
]
DJANGO_VITE["default"]["dev_mode"] = env.bool("DJANGO_VITE_DEV_MODE", default=True)

from .acceso_local import configurar_acceso_local  # noqa: E402
from .base import CUENTA_GOOGLE_EMPRESA, DIRECTORIO_REPO, NOMBRE_SITIO  # noqa: E402

globals().update(configurar_acceso_local(DIRECTORIO_REPO, CUENTA_GOOGLE_EMPRESA, NOMBRE_SITIO))

DEMO_ACCESO_DIRECTO = True
DEMO_SEGUNDO_FACTOR_CORREO = False
ACCOUNT_EMAIL_VERIFICATION = "none"
ACCOUNT_EMAIL_VERIFICATION_BY_CODE_ENABLED = False
