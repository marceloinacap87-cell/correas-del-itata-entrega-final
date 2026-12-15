"""Señales de cuentas: duración de la sesión según el rol y registro de eventos de seguridad.

Los eventos de autenticación van al logger `correas.seguridad` en una línea `clave=valor`,
con el id del usuario si se conoce, la IP y la hora. Nunca se registran el correo, la clave
ni los códigos de segundo factor.
"""

import logging
import time
from typing import Any

from allauth.account.signals import password_reset, user_signed_up
from allauth.mfa.signals import authentication_failed
from django.conf import settings
from django.contrib.auth.signals import user_logged_in, user_login_failed
from django.dispatch import receiver
from django.http import HttpRequest
from django.utils import timezone

from .models import Rol

logger_seguridad = logging.getLogger("correas.seguridad")

# Claves de sesión del control de inactividad (apps.cuentas.middleware).
CLAVE_INICIO_SESION = "_correas_inicio"
CLAVE_ULTIMA_ACTIVIDAD = "_correas_actividad"
CLAVE_ELEGIR_ROL = "_correas_elegir_rol"


def ip_cliente(request: HttpRequest | None) -> str:
    """IP del cliente: la cabecera que fija Nginx en producción o REMOTE_ADDR en desarrollo.

    Se usa la misma clave que los límites de django-ratelimit (`RATELIMIT_IP_META_KEY`,
    `HTTP_X_REAL_IP` en prod.py). Sin esa clave no se confía en cabeceras del cliente.
    """
    if request is None:
        return "-"
    clave = getattr(settings, "RATELIMIT_IP_META_KEY", None) or "REMOTE_ADDR"
    valor = request.META.get(clave) or request.META.get("REMOTE_ADDR") or "-"
    # Sin espacios ni saltos de línea, para no romper el formato de una línea.
    return "".join(c for c in str(valor)[:64] if c.isprintable() and not c.isspace()) or "-"


def registrar_evento(
    evento: str, request: HttpRequest | None, usuario_id: Any = None, **datos: Any
) -> None:
    """Escribe un evento de seguridad en una línea. Los `datos` no deben llevar secretos."""
    partes = [
        f"evento={evento}",
        f"usuario={usuario_id if usuario_id is not None else '-'}",
        f"ip={ip_cliente(request)}",
        f"hora={timezone.now().isoformat(timespec='seconds')}",
        *(f"{clave}={valor}" for clave, valor in datos.items()),
    ]
    logger_seguridad.info(" ".join(partes))


@receiver(user_logged_in)
def fijar_duracion_sesion(sender: Any, request: HttpRequest, user: Any, **kwargs: Any) -> None:
    """Fija la sesión del operario en SESION_HORAS_OPERARIO; el resto usa SESSION_COOKIE_AGE.

    Cubre los ingresos que no pasan por el formulario de allauth (admin, pruebas). En el
    ingreso normal, allauth vuelve a fijar la expiración después de esta señal, y por eso
    cuentas.forms.FormularioIngreso.login la reaplica. También marca el inicio de la sesión
    para el máximo absoluto y la inactividad (ExpirarSesionInactivaMiddleware).
    """
    if getattr(user, "rol", None) == Rol.OPERARIO:
        request.session.set_expiry(settings.SESION_HORAS_OPERARIO * 3600)
    ahora = time.time()
    request.session[CLAVE_INICIO_SESION] = ahora
    request.session[CLAVE_ULTIMA_ACTIVIDAD] = ahora
    if getattr(user, "es_trabajador", False):
        from .roles import roles_de

        roles = roles_de(user)
        # El dueño cambia de vista desde su barra lateral: no se le pide elegir rol al entrar.
        if len(roles) > 1 and "dueno" not in roles:
            request.session[CLAVE_ELEGIR_ROL] = True


@receiver(user_logged_in)
def registrar_ingreso(sender: Any, request: HttpRequest, user: Any, **kwargs: Any) -> None:
    registrar_evento("ingreso_correcto", request, getattr(user, "pk", None))


@receiver(user_login_failed)
def registrar_ingreso_fallido(
    sender: Any, credentials: dict[str, Any], request: HttpRequest | None = None, **kwargs: Any
) -> None:
    """Ingreso con clave incorrecta o correo sin cuenta. El correo no se escribe en el log."""
    from .models import Usuario

    correo = credentials.get("email") or credentials.get("correo") or credentials.get("username")
    usuario_id = None
    if isinstance(correo, str) and correo:
        usuario_id = (
            Usuario.objects.filter(correo=correo.strip().lower())
            .values_list("pk", flat=True)
            .first()
        )
    registrar_evento("ingreso_fallido", request, usuario_id)


@receiver(authentication_failed)
def registrar_segundo_factor_fallido(
    sender: Any, request: HttpRequest | None = None, user: Any = None, **kwargs: Any
) -> None:
    registrar_evento(
        "segundo_factor_fallido",
        request,
        getattr(user, "pk", None),
        reautenticacion=bool(kwargs.get("reauthentication", False)),
    )


@receiver(password_reset)
def registrar_clave_restablecida(
    sender: Any, request: HttpRequest | None = None, user: Any = None, **kwargs: Any
) -> None:
    registrar_evento("clave_restablecida", request, getattr(user, "pk", None))


@receiver(user_signed_up)
def registrar_registro_cliente(
    sender: Any, request: HttpRequest | None = None, user: Any = None, **kwargs: Any
) -> None:
    """Cuenta de cliente nueva (HU-69): método y tipo, sin correo ni otros datos personales."""
    from django.urls import reverse

    from .adapters import tipo_registro

    social = kwargs.get("sociallogin")
    tipo = tipo_registro(request)
    if social is not None:
        siguiente = str(social.state.get("next") or "")
        tipo = "mayorista" if siguiente.startswith(reverse("solicitud_mayorista")) else ""
    registrar_evento(
        "registro_cliente",
        request,
        getattr(user, "pk", None),
        metodo="google" if social is not None else "correo",
        tipo=tipo or "por_menor",
    )
