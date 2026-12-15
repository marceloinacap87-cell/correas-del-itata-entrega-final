"""Adaptadores de allauth: accesos separados, registro de clientes y Google (HU-69, HU-72).

Reglas de seguridad (D-47):

- Cada acceso admite solo sus roles: `/ingresar/` a consumidores y clientes empresa, y
  `/equipo/ingresar/` a dueño, administración y operario. Una cuenta del otro grupo recibe el
  mismo error que una clave incorrecta y el intento cuenta para el límite de ingresos fallidos.
- El registro (con correo o con Google) solo crea consumidores: nunca asigna un rol interno,
  un cliente ni permisos, aunque el envío los traiga.
- Google nunca entra a una cuenta existente por coincidencia de correo ni la vincula sola, y
  nunca entra a una cuenta con rol interno.
"""

import time
from smtplib import SMTPException
from typing import Any
from urllib.parse import quote

from allauth.account import app_settings as allauth_settings
from allauth.account.adapter import DefaultAccountAdapter
from allauth.account.authentication import get_authentication_records
from allauth.account.models import EmailAddress
from allauth.account.utils import user_email
from allauth.core.exceptions import ImmediateHttpResponse
from allauth.socialaccount.adapter import DefaultSocialAccountAdapter
from allauth.socialaccount.providers.base.constants import AuthProcess
from django.conf import settings
from django.contrib import messages
from django.contrib.auth import authenticate
from django.core.exceptions import ValidationError
from django.core.mail import get_connection
from django.db import transaction
from django.forms import BaseForm
from django.http import HttpRequest
from django.shortcuts import redirect
from django.urls import reverse
from django.utils import timezone

from .models import ROLES_CLIENTES, ROLES_TRABAJADORES, Rol, Usuario
from .signals import CLAVE_ELEGIR_ROL, registrar_evento

ACCESO_CLIENTES = "clientes"
ACCESO_TRABAJADORES = "trabajadores"
_ATRIBUTO_ACCESO = "_correas_acceso"
_ATRIBUTO_REGISTRO = "_correas_registro"

MENSAJE_GOOGLE_RECHAZADO = (
    "No pudimos ingresar con esa cuenta de Google. Si ya tienes una cuenta, ingresa con tu "
    "correo y clave."
)


def marcar_acceso(request: HttpRequest, acceso: str) -> None:
    """La vista de ingreso indica qué acceso atiende; sin marca, el adaptador no admite a nadie."""
    setattr(request, _ATRIBUTO_ACCESO, acceso)


def marcar_registro(request: HttpRequest, tipo: str) -> None:
    """La vista de registro de clientes abre el registro (`por_menor` o `mayorista`)."""
    setattr(request, _ATRIBUTO_REGISTRO, tipo)


def tipo_registro(request: HttpRequest | None) -> str:
    return str(getattr(request, _ATRIBUTO_REGISTRO, "") or "")


def rol_admitido(acceso: str | None, usuario: Any) -> bool:
    """El rol del usuario corresponde al acceso por el que intenta entrar."""
    rol = getattr(usuario, "rol", None)
    if acceso == ACCESO_CLIENTES:
        return rol in ROLES_CLIENTES
    if acceso == ACCESO_TRABAJADORES:
        return rol in ROLES_TRABAJADORES
    return False


def destino_por_rol(usuario: Any) -> str:
    """Primera pantalla de cada rol: el consumidor, su cuenta; la empresa, el portal."""
    rol = getattr(usuario, "rol", None)
    if rol == Rol.OPERARIO:
        return reverse("produccion:escanear")
    if rol == Rol.FINANZAS:
        return reverse("finanzas")
    if rol == Rol.CONSUMIDOR:
        return reverse("mi_cuenta")
    if rol == Rol.CLIENTE_EMPRESA:
        return reverse("portal:solicitar")
    return reverse("inicio")


class AdaptadorCuentas(DefaultAccountAdapter):
    """Ingreso por acceso, registro solo de consumidores y destinos según el rol."""

    def is_reauthentication_required(self, *, app: str, **kwargs: Any) -> bool:
        request = self.request
        match = request.resolver_match if request else None
        if (
            app == "allauth.mfa"
            and match is not None
            and match.url_name == "mfa_activate_totp"
            and request.user.is_authenticated
        ):
            ahora = time.time()
            if any(
                registro["method"] == "password"
                and 0 <= ahora - registro["at"] < allauth_settings.REAUTHENTICATION_TIMEOUT
                for registro in get_authentication_records(request, request.user)
            ):
                return False
        return super().is_reauthentication_required(app=app, **kwargs)

    def get_login_stages(self):
        from .segundo_factor_correo import acceso_directo_demo, habilitado

        etapas = super().get_login_stages()
        if getattr(settings, "DEFENSA_DESTINATARIOS_CORREO", ()):
            etapas = [
                "apps.cuentas.segundo_factor_correo.AutenticarConEnlaceDefensa"
                if etapa == "allauth.mfa.stages.AuthenticateStage"
                else etapa
                for etapa in etapas
            ]
        if habilitado() or acceso_directo_demo():
            etapas = [etapa for etapa in etapas if not etapa.startswith("allauth.mfa.")]
        return etapas

    def is_login_by_code_required(self, login):
        from .segundo_factor_correo import (
            acceso_directo_demo,
            defensa_sin_enlace,
            enlace_defensa,
            habilitado,
        )

        if enlace_defensa(login.user):
            return True
        if defensa_sin_enlace(login.user):
            return False
        if acceso_directo_demo():
            return False
        if habilitado() and login.user and login.user.exige_segundo_factor:
            return True
        return super().is_login_by_code_required(login)

    def send_mail(self, template_prefix, email, context):
        from .models import Usuario
        from .segundo_factor_correo import enlace_defensa, habilitado

        if template_prefix == "account/email/login_code" and (
            habilitado() or getattr(settings, "DEFENSA_DESTINATARIOS_CORREO", ())
        ):
            usuario = Usuario.objects.filter(correo=email).first()
            if enlace_defensa(usuario):
                request = context["request"]
                origen = request.build_absolute_uri("/").rstrip("/")
                if origen not in getattr(settings, "DEFENSA_ORIGENES", ()):
                    origen = settings.DEFENSA_ORIGEN
                enlace = origen + reverse("account_confirm_login_code")
                mensaje = self.render_mail(
                    "account/email/enlace_defensa",
                    list(settings.DEFENSA_DESTINATARIOS_CORREO),
                    {"enlace": f"{enlace}#{quote(context['code'], safe='')}", "usuario": usuario},
                )
                mensaje.from_email = settings.CUENTA_GOOGLE_EMPRESA
                mensaje.connection = get_connection(
                    "django.core.mail.backends.smtp.EmailBackend",
                    host="smtp.gmail.com",
                    port=587,
                    use_tls=True,
                    username=settings.CUENTA_GOOGLE_EMPRESA,
                    password=settings.DEFENSA_CLAVE_SMTP,
                    timeout=10,
                )
                try:
                    mensaje.send()
                except (OSError, SMTPException):
                    messages.error(
                        request, "El correo de confirmación no se pudo enviar. Inténtalo de nuevo."
                    )
                    acceso = "ingreso_trabajadores" if usuario.es_trabajador else "ingreso_clientes"
                    raise ImmediateHttpResponse(redirect(acceso)) from None
                registrar_evento("enlace_acceso_enviado", request, usuario.pk)
                return
            if habilitado() and usuario and usuario.exige_segundo_factor:
                contexto = {
                    **context,
                    "nombre_sitio": settings.NOMBRE_SITIO,
                    "usuario_acceso": usuario,
                }
                mensaje = self.render_mail(
                    "account/email/codigo_demo",
                    list(settings.DEMO_DESTINATARIOS_ACCESO),
                    contexto,
                )
                mensaje.send()
                registrar_evento("codigo_acceso_enviado", context["request"], usuario.pk)
                return
        transporte = getattr(settings, "EMAIL_BACKEND_PROPUESTAS", None)
        if transporte and template_prefix.startswith("account/email/"):
            # Sitio de evaluación: el resto del correo queda en memoria, pero los correos de
            # la cuenta (código de verificación, recuperación) deben llegar. Las direcciones
            # .test no existen: su código va a las casillas del equipo.
            destino = (
                list(settings.DEFENSA_DESTINATARIOS_CORREO)
                if email.lower().endswith(".test")
                else [email]
            )
            from allauth.core import context as contexto_allauth
            from django.contrib.sites.shortcuts import get_current_site

            request = contexto_allauth.request
            datos = {
                "request": request,
                "email": email,
                "current_site": get_current_site(request),
                **context,
            }
            mensaje = self.render_mail(template_prefix, destino, datos)
            mensaje.connection = get_connection(transporte)
            try:
                mensaje.send()
            except (OSError, SMTPException):
                if request is not None:
                    messages.error(
                        request,
                        "El correo con el código no se pudo enviar. Inténtalo de nuevo o "
                        "continúa con Google.",
                    )
            return
        return super().send_mail(template_prefix, email, context)

    def reauthenticate(self, user: Any, password: str) -> bool:
        """Confirma la cuenta de la sesión desde las pantallas protegidas de allauth."""
        from allauth.core import context

        request = context.request
        if not request.user.is_authenticated or request.user.pk != user.pk:
            return False
        anterior = getattr(request, _ATRIBUTO_ACCESO, None)
        marcar_acceso(request, ACCESO_TRABAJADORES if user.es_trabajador else ACCESO_CLIENTES)
        try:
            return super().reauthenticate(user, password)
        finally:
            if anterior is None:
                delattr(request, _ATRIBUTO_ACCESO)
            else:
                marcar_acceso(request, anterior)

    def is_open_for_signup(self, request: HttpRequest) -> bool:
        """Solo las vistas de registro de clientes abren el registro (`marcar_registro`).

        /cuentas/signup/ de allauth redirige a /crear-cuenta/; el registro con Google lo abre
        su propio adaptador.
        """
        return bool(tipo_registro(request))

    def pre_authenticate(self, request: HttpRequest, **credentials: Any) -> None:
        """Registra el bloqueo por límite de intentos fallidos (allauth no emite señal).

        allauth consume aquí el límite `login_failed` (por IP y por correo) y, si se agotó,
        lanza `too_many_login_attempts` sin llegar a `authenticate`.
        """
        try:
            super().pre_authenticate(request, **credentials)
        except ValidationError:
            registrar_evento("ingreso_bloqueado_por_limite", request)
            raise

    def authenticate(self, request: HttpRequest, **credentials: Any) -> Any:
        """Como el de allauth, pero una cuenta de otro acceso cuenta como clave incorrecta.

        Si el rol no corresponde al acceso, no se devuelve el usuario: el formulario muestra el
        mismo error que con una clave incorrecta y el consumo del límite `login_failed` no se
        devuelve, así que el intento cuenta igual que un fallo.
        """
        from allauth.account.auth_backends import AuthenticationBackend

        self.pre_authenticate(request, **credentials)
        AuthenticationBackend.unstash_authenticated_user()
        usuario = authenticate(request, **credentials)
        usuario = usuario or AuthenticationBackend.unstash_authenticated_user()
        acceso = getattr(request, _ATRIBUTO_ACCESO, None)
        if usuario is not None and not rol_admitido(acceso, usuario):
            registrar_evento(
                "ingreso_fallido",
                request,
                usuario.pk,
                motivo="acceso_no_corresponde",
                acceso=acceso or "-",
            )
            usuario = None
        if usuario is not None:
            self._rollback_login_failed_rl_usage()
        else:
            self.authentication_failed(request, **credentials)
        return usuario

    def save_user(
        self, request: HttpRequest, user: Any, form: BaseForm, commit: bool = True
    ) -> Any:
        """Crea siempre un consumidor sin cliente ni permisos (HU-69).

        Los datos de rol y acceso no se leen del formulario: un envío que intente inyectar
        `rol`, `is_staff` o `cliente` no tiene efecto.
        """
        user = super().save_user(request, user, form, commit=False)
        datos = form.cleaned_data
        nombre = datos.get("nombre") or getattr(user, "nombre", "") or ""
        user.nombre = " ".join(str(nombre).split())[:120] or user_email(user).split("@")[0]
        user.rol = Rol.CONSUMIDOR
        user.cliente = None
        user.cliente_tienda = None
        user.is_staff = user.is_superuser = False
        user.is_active = True
        if not datos.get("declara_mayoria_edad"):
            raise ValidationError("Debes declarar que tienes 18 años o más.")
        user.mayoria_edad_declarada_en = timezone.now()
        user.privacidad_aceptada_en = timezone.now() if datos.get("acepta_privacidad") else None
        if user.privacidad_aceptada_en is None:
            raise ValidationError("Para crear la cuenta debes aceptar la política de privacidad.")
        if commit:
            from apps.privacidad.services import aceptar, correo_cerrado

            from .services import registrar

            with transaction.atomic():
                if correo_cerrado(user.correo):
                    raise ValidationError(
                        "No es posible registrar esta cuenta. Contacta a la empresa."
                    )
                user.full_clean(exclude=["password"])
                user.save()
                metodo = "Google" if hasattr(form, "sociallogin") else "correo"
                if settings.PRIVACIDAD_EXIGIR_POLITICA or datos.get("politica_token"):
                    aceptar(usuario=user, token=datos["politica_token"], metodo=metodo.lower())
                registrar(user, "registro_cliente", user, f"Cuenta de cliente creada con {metodo}")
        return user

    def get_login_redirect_url(self, request: HttpRequest) -> str:
        if request.session.get(CLAVE_ELEGIR_ROL):
            return reverse("elegir_rol")
        if getattr(request.user, "es_cliente", False):
            return reverse("inicio")
        return destino_por_rol(request.user)

    def get_signup_redirect_url(self, request: HttpRequest) -> str:
        if tipo_registro(request) == "mayorista":
            return reverse("solicitud_mayorista")
        return destino_por_rol(request.user)

    def get_logout_redirect_url(self, request: HttpRequest) -> str:
        """Se llama antes de cerrar la sesión: cada uno vuelve a su acceso."""
        usuario = getattr(request, "user", None)
        if getattr(usuario, "is_authenticated", False) and getattr(usuario, "es_trabajador", False):
            return reverse("ingreso_trabajadores")
        return reverse("ingreso_clientes")


class AdaptadorGoogle(DefaultSocialAccountAdapter):
    """Google solo crea o vincula cuentas de cliente (HU-69, D-47)."""

    def is_open_for_signup(self, request: HttpRequest, sociallogin: Any) -> bool:
        return True

    def can_authenticate_by_email(self, login: Any, email: str) -> bool:
        """Nunca se entra a una cuenta existente porque Google trae el mismo correo."""
        return False

    def authenticate_by_email(self, sociallogin: Any) -> None:
        return None

    def _rechazar(self, request: HttpRequest, motivo: str, usuario_id: Any = None) -> None:
        registrar_evento("ingreso_google_rechazado", request, usuario_id, motivo=motivo)
        messages.error(request, MENSAJE_GOOGLE_RECHAZADO)
        raise ImmediateHttpResponse(redirect("ingreso_clientes"))

    def pre_social_login(self, request: HttpRequest, sociallogin: Any) -> None:
        """Decide antes de que allauth entre, registre o vincule.

        - Vincular (desde una sesión abierta): solo una cuenta de cliente activa.
        - Cuenta de Google ya vinculada: solo si la cuenta es de un cliente activo.
        - Cuenta nueva: si el correo de Google ya pertenece a alguna cuenta (de un trabajador o
          de un cliente), no se vincula ni se entra; la persona debe ingresar con su clave.
        """
        from apps.privacidad.signals import minimizar

        minimizar(sociallogin.account)
        if sociallogin.state.get("process") == AuthProcess.CONNECT:
            usuario = request.user
            if not (
                usuario.is_authenticated
                and usuario.is_active
                and getattr(usuario, "es_cliente", False)
            ):
                self._rechazar(request, "vincular_sin_cuenta_de_cliente", usuario.pk)
            return
        if sociallogin.is_existing:
            usuario = sociallogin.user
            if not (usuario.is_active and getattr(usuario, "es_cliente", False)):
                self._rechazar(request, "cuenta_no_es_de_cliente", usuario.pk)
            return
        correos = {
            direccion.email.strip().lower()
            for direccion in sociallogin.email_addresses
            if direccion.email
        }
        principal = user_email(sociallogin.user)
        if principal:
            correos.add(principal.strip().lower())
        if not correos:
            self._rechazar(request, "google_sin_correo")
        from apps.privacidad.services import correo_cerrado, google_cerrado

        if any(correo_cerrado(correo) for correo in correos) or google_cerrado(
            sociallogin.account.uid
        ):
            self._rechazar(request, "cuenta_cerrada")
        existe = (
            Usuario.objects.filter(correo__in=correos).exists()
            or EmailAddress.objects.filter(email__in=correos).exists()
        )
        if existe:
            self._rechazar(request, "correo_con_cuenta")

    def populate_user(self, request: HttpRequest, sociallogin: Any, data: dict[str, Any]) -> Any:
        usuario = super().populate_user(request, sociallogin, data)
        nombre = data.get("name") or " ".join(
            parte for parte in (data.get("first_name"), data.get("last_name")) if parte
        )
        usuario.nombre = " ".join(str(nombre or "").split())[:120]
        usuario.rol = Rol.CONSUMIDOR
        usuario.cliente = None
        usuario.is_staff = usuario.is_superuser = False
        return usuario

    def get_signup_form_initial_data(self, sociallogin: Any) -> dict[str, Any]:
        inicial = super().get_signup_form_initial_data(sociallogin)
        inicial["nombre"] = getattr(sociallogin.user, "nombre", "") or ""
        return inicial

    def get_connect_redirect_url(self, request: HttpRequest, socialaccount: Any) -> str:
        return reverse("mi_cuenta")
