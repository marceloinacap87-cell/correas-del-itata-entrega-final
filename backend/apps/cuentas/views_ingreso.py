"""Accesos separados de clientes y trabajadores (HU-72) y registro de clientes (HU-69).

- `/ingresar/` (`ingreso_clientes`): consumidores y clientes empresa, con Google y registro.
- `/equipo/ingresar/` (`ingreso_trabajadores`): dueño, administración y operario, sin Google ni
  registro, con el segundo factor de siempre.
- `/cuentas/login/` (`account_login`, la que usan `login_required` y allauth) redirige al acceso
  que corresponde según `next`; un POST directo se atiende como el acceso de trabajadores.
- `/crear-cuenta/` (`crear_cuenta`): elige al por menor o mayorista.
"""

from typing import Any
from urllib.parse import urlencode

from allauth.account.views import ConfirmLoginCodeView, LoginView, SignupView
from allauth.mfa.totp.views import ActivateTOTPView
from allauth.socialaccount.providers.google.views import oauth2_login
from csp.decorators import csp_update
from django.conf import settings
from django.http import HttpRequest, HttpResponse, HttpResponseBase
from django.shortcuts import redirect, render
from django.urls import reverse, reverse_lazy
from django.utils.decorators import method_decorator
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_GET
from django_ratelimit.core import is_ratelimited

from .adapters import ACCESO_CLIENTES, ACCESO_TRABAJADORES, marcar_acceso, marcar_registro
from .signals import registrar_evento

# Las páginas con el botón de Google envían un formulario que termina en accounts.google.com.
csp_google = csp_update({"form-action": [settings.CSP_GOOGLE_FORM_ACTION]})

MENSAJE_LIMITE_INGRESO = (
    "Hubo demasiados intentos desde tu conexión. Espera unos minutos e inténtalo de nuevo."
)
MENSAJE_LIMITE_REGISTRO = (
    "Se crearon demasiadas cuentas desde tu conexión. Espera un rato e inténtalo de nuevo."
)

# Rutas de clientes: un `next` que empieza así lleva al acceso de clientes. El resto de las
# pantallas protegidas son internas y llevan al de trabajadores.
PREFIJOS_CLIENTES = (
    "/tienda/",
    "/portal/",
    "/mi-cuenta/",
    "/solicitud-mayorista/",
    "/crear-cuenta/",
    "/cuentas/3rdparty/",
)


def google_disponible() -> bool:
    """Sin credenciales (GOOGLE_CLIENT_ID y GOOGLE_CLIENT_SECRET) no se muestra el botón."""
    return bool(settings.GOOGLE_CLIENT_ID and settings.GOOGLE_CLIENT_SECRET)


def url_google(siguiente: str = "") -> str:
    url = reverse("google_login")
    return f"{url}?{urlencode({'next': siguiente})}" if siguiente else url


def _formulario_vacio(vista: Any) -> Any:
    """El formulario de la vista sin los datos enviados (para mostrarlo tras el límite)."""
    argumentos = {
        clave: valor
        for clave, valor in vista.get_form_kwargs().items()
        if clave not in ("data", "files")
    }
    return vista.get_form_class()(**argumentos)


def _limitado(request: HttpRequest, grupo: str, tasa: str) -> bool:
    """Límite por IP de los POST de una vista (django-ratelimit); cada envío cuenta."""
    return bool(
        is_ratelimited(request, group=grupo, key="ip", rate=tasa, method="POST", increment=True)
    )


class _IngresoBase(LoginView):  # type: ignore[misc]
    acceso = ""
    grupo_limite = ""
    tasa_limite = ""

    def dispatch(self, request: HttpRequest, *args: Any, **kwargs: Any) -> HttpResponseBase:
        marcar_acceso(request, self.acceso)
        return super().dispatch(request, *args, **kwargs)

    def post(self, request: HttpRequest, *args: Any, **kwargs: Any) -> HttpResponse:
        if _limitado(request, self.grupo_limite, getattr(settings, self.tasa_limite)):
            registrar_evento("ingreso_limitado", request, acceso=self.acceso)
            formulario = _formulario_vacio(self)
            contexto = self.get_context_data(form=formulario, error_limite=MENSAJE_LIMITE_INGRESO)
            respuesta: HttpResponse = self.render_to_response(contexto, status=429)
            return respuesta
        respuesta = super().post(request, *args, **kwargs)
        return respuesta


@method_decorator(csp_google, name="dispatch")
class IngresoClientes(_IngresoBase):
    """Ingreso de consumidores y clientes empresa (correo y clave, o Google)."""

    template_name = "account/ingreso_clientes.html"
    acceso = ACCESO_CLIENTES
    grupo_limite = "cuentas.ingreso_clientes"
    tasa_limite = "INGRESO_CLIENTES_TASA"

    def get_context_data(self, **kwargs: Any) -> dict[str, Any]:
        contexto: dict[str, Any] = super().get_context_data(**kwargs)
        siguiente = contexto.get("redirect_field_value") or ""
        contexto["google_disponible"] = google_disponible()
        contexto["url_google"] = url_google(siguiente)
        registro = reverse("crear_cuenta")
        contexto["url_crear_cuenta"] = (
            f"{registro}?{urlencode({'next': siguiente})}" if siguiente else registro
        )
        return contexto


class IngresoTrabajadores(_IngresoBase):
    """Ingreso del personal: sin Google ni registro; dueño y administración usan TOTP."""

    template_name = "account/ingreso_trabajadores.html"
    acceso = ACCESO_TRABAJADORES
    grupo_limite = "cuentas.ingreso_trabajadores"
    tasa_limite = "INGRESO_TRABAJADORES_TASA"


ingreso_clientes = IngresoClientes.as_view()
ingreso_trabajadores = IngresoTrabajadores.as_view()


class ActivarAutenticador(ActivateTOTPView):
    def get_success_url(self) -> str:
        return reverse("inicio")


class ConfirmarAcceso(ConfirmLoginCodeView):
    def get_template_names(self) -> list[str]:
        from .segundo_factor_correo import enlace_defensa

        if enlace_defensa(self.stage.login.user):
            return ["account/confirmar_enlace_defensa.html"]
        return super().get_template_names()


def acceso_para(siguiente: str) -> str:
    """URL name del acceso que corresponde a la pantalla pedida."""
    if not siguiente or siguiente == "/" or siguiente.startswith(PREFIJOS_CLIENTES):
        return "ingreso_clientes"
    return "ingreso_trabajadores"


@never_cache
def ingreso_allauth(request: HttpRequest) -> HttpResponseBase:
    """Reemplaza /cuentas/login/: redirige al acceso que corresponde.

    `login_required`, el admin y allauth siguen enviando aquí. Un POST (un formulario antiguo
    o un cliente que apunta a esta ruta) se atiende con las reglas del acceso de trabajadores.
    """
    if request.method == "POST":
        return ingreso_trabajadores(request)
    destino = reverse(acceso_para(request.GET.get("next", "")))
    if request.GET:
        destino = f"{destino}?{request.GET.urlencode()}"
    return redirect(destino)


@require_GET
def registro_allauth(request: HttpRequest) -> HttpResponse:
    """Reemplaza /cuentas/signup/ de allauth: el registro de clientes está en /crear-cuenta/."""
    destino = reverse("crear_cuenta")
    if request.GET:
        destino = f"{destino}?{request.GET.urlencode()}"
    return redirect(destino)


@never_cache
@require_GET
@csp_google
def crear_cuenta(request: HttpRequest) -> HttpResponse:
    """Elegir cuenta al por menor o mayorista (HU-69, HU-70)."""
    if request.user.is_authenticated:
        return redirect("inicio")
    siguiente = request.GET.get("next", "")
    consulta = f"?{urlencode({'next': siguiente})}" if siguiente else ""
    return render(
        request,
        "account/crear_cuenta.html",
        {
            "url_por_menor": reverse("crear_cuenta_por_menor") + consulta,
            "url_mayorista": reverse("crear_cuenta_mayorista"),
            "url_ingreso": reverse("ingreso_clientes") + consulta,
            "google_disponible": google_disponible(),
            "url_google_por_menor": url_google(siguiente),
            "url_google_mayorista": url_google(reverse("solicitud_mayorista")),
        },
    )


class _RegistroBase(SignupView):  # type: ignore[misc]
    template_name = "account/registro_cliente.html"
    tipo = "por_menor"

    def dispatch(self, request: HttpRequest, *args: Any, **kwargs: Any) -> HttpResponseBase:
        marcar_registro(request, self.tipo)
        return super().dispatch(request, *args, **kwargs)

    def post(self, request: HttpRequest, *args: Any, **kwargs: Any) -> HttpResponse:
        if _limitado(request, "cuentas.registro", settings.REGISTRO_CLIENTES_TASA):
            registrar_evento("registro_limitado", request)
            formulario = _formulario_vacio(self)
            contexto = self.get_context_data(form=formulario, error_limite=MENSAJE_LIMITE_REGISTRO)
            limitada: HttpResponse = self.render_to_response(contexto, status=429)
            return limitada
        respuesta: HttpResponse = super().post(request, *args, **kwargs)
        return respuesta

    def get_context_data(self, **kwargs: Any) -> dict[str, Any]:
        contexto: dict[str, Any] = super().get_context_data(**kwargs)
        siguiente = contexto.get("redirect_field_value") or ""
        contexto["tipo"] = self.tipo
        contexto["google_disponible"] = google_disponible()
        contexto["url_google"] = url_google(
            reverse("solicitud_mayorista") if self.tipo == "mayorista" else siguiente
        )
        return contexto


@method_decorator(csp_google, name="dispatch")
class RegistroPorMenor(_RegistroBase):
    """Cuenta para comprar al por menor, con verificación del correo por código."""


@method_decorator(csp_google, name="dispatch")
class RegistroMayorista(_RegistroBase):
    """Cuenta que luego completa los datos de la empresa (solicitud mayorista)."""

    tipo = "mayorista"
    success_url = reverse_lazy("solicitud_mayorista")


crear_cuenta_por_menor = RegistroPorMenor.as_view()
crear_cuenta_mayorista = RegistroMayorista.as_view()

# Inicio del flujo de Google con la CSP que admite el envío hacia accounts.google.com.
google_login = csp_google(oauth2_login)
