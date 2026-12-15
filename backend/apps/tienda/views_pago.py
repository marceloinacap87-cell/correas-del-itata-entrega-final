"""Checkout con sesión y retorno de Webpay sin dependencia de cookies."""

from contextlib import suppress
from typing import cast
from urllib.parse import urlencode
from uuid import UUID, uuid4

from csp.decorators import csp_update
from django import forms
from django.conf import settings
from django.core.exceptions import PermissionDenied, ValidationError
from django.http import Http404, HttpRequest, HttpResponse
from django.shortcuts import redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_http_methods, require_POST
from django_ratelimit.core import get_usage

from apps.catalogo.services import pesos
from apps.cuentas.models import Usuario
from apps.facturacion.models import EstadoPago, MedioPago
from apps.portal import carro

from . import flow, webpay
from .checkout import (
    SESION_CHECKOUT,
    ambiente_para_medio,
    cotizar,
    encargo_por_clave,
    iniciar_pago,
    preparar_encargo,
    resolver_pago,
)
from .cuenta import datos_entrega
from .models import EncargoTienda
from .views import CLAVE_SESION, fotos_productos

GRUPO_LIMITE_CHECKOUT = "tienda.checkout"
MENSAJE_LIMITE = (
    "Recibimos muchos encargos desde tu conexión en poco tiempo. "
    "Espera un rato e inténtalo de nuevo, o escríbenos para ayudarte."
)


def _tasa_checkout(grupo: str, request: HttpRequest) -> str:
    """Tasa por IP leída en cada petición (TIENDA_CHECKOUT_TASA, por ejemplo "5/h")."""
    return str(settings.TIENDA_CHECKOUT_TASA)


def _uso_limite(request: HttpRequest, *, increment: bool) -> dict[str, int] | None:
    usage: dict[str, int] | None = get_usage(
        request,
        group=GRUPO_LIMITE_CHECKOUT,
        key="ip",
        rate=_tasa_checkout,
        method="POST",
        increment=increment,
    )
    return usage


def _limite_agotado(request: HttpRequest) -> bool:
    """Revisa el límite por IP sin descontarlo.

    Solo descuentan los encargos realmente creados (`_descontar_limite`): un doble clic con
    la misma clave, continuar un encargo existente o un envío rechazado por cupo, tope de
    contacto, HTTPS o cambio de precio no consumen el límite. Como el conteo se lee antes
    de crear y se suma después, dos envíos simultáneos desde la misma IP pueden pasar el
    tope por uno; el tope por contacto y el cupo siguen protegiendo las reservas.
    """
    uso = _uso_limite(request, increment=False)
    if uso is None:  # Límite apagado (RATELIMIT_ENABLE) o método distinto.
        return False
    # Sin incrementar, el conteo es de los ya creados: se agota al alcanzar el tope. Si la
    # caché falla, django-ratelimit entrega límite 0 y se bloquea, como con increment=True.
    return uso["count"] >= uso["limit"]


def _descontar_limite(request: HttpRequest) -> None:
    _uso_limite(request, increment=True)


def _medios_disponibles() -> list[tuple[str, str]]:
    opciones: list[tuple[str, str]] = []
    with suppress(webpay.WebpayError):
        webpay.ambiente_activo()
        opciones.append((MedioPago.WEBPAY, "Webpay Plus"))
    flow_real = False
    with suppress(flow.FlowError):
        ambiente_flow = flow.ambiente_activo()
        flow_real = ambiente_flow != "falso"
        opciones.append((MedioPago.FLOW, "Flow"))
    if flow_real:
        opciones.append((MedioPago.TRANSFERENCIA, "Transferencia bancaria (Khipu)"))
    elif settings.TRANSFERENCIA_SIMULACION_HABILITADA:
        opciones.append((MedioPago.TRANSFERENCIA, "Transferencia (sandbox)"))
    return opciones or [(MedioPago.WEBPAY, "Webpay Plus")]


class EntregaForm(forms.Form):
    """Datos de entrega; el correo es el de la cuenta (HU-73) y no se pide de nuevo."""

    clave = forms.UUIDField(widget=forms.HiddenInput)
    nombre = forms.CharField(
        label="Nombre completo",
        max_length=150,
        widget=forms.TextInput(attrs={"autocomplete": "name"}),
    )
    telefono = forms.CharField(
        label="Teléfono",
        max_length=30,
        widget=forms.TextInput(attrs={"type": "tel", "autocomplete": "tel"}),
    )
    direccion = forms.CharField(
        label="Dirección de entrega",
        max_length=200,
        widget=forms.TextInput(attrs={"autocomplete": "street-address"}),
    )
    ciudad = forms.CharField(label="Ciudad o comuna", max_length=80)
    opcion_pago = forms.ChoiceField(
        label="Monto a pagar",
        choices=[("abono", "Abono del 50 %"), ("total", "Pago total")],
        initial="abono",
    )
    medio_pago = forms.ChoiceField(
        label="Medio de pago",
        choices=[
            (MedioPago.WEBPAY, "Webpay Plus"),
            (MedioPago.FLOW, "Flow"),
            (MedioPago.TRANSFERENCIA, "Transferencia (sandbox)"),
        ],
        initial=MedioPago.WEBPAY,
        required=False,
    )

    def __init__(self, *args: object, solo_pago_total: bool = False, **kwargs: object) -> None:
        super().__init__(*args, **kwargs)  # type: ignore[arg-type]
        disponibles = _medios_disponibles()
        campo = cast(forms.ChoiceField, self.fields["medio_pago"])
        campo.choices = disponibles
        campo.initial = disponibles[0][0]
        if solo_pago_total:
            opcion = cast(forms.ChoiceField, self.fields["opcion_pago"])
            opcion.choices = [("total", "Pago total (producto disponible en bodega)")]
            opcion.initial = "total"

    def clean_medio_pago(self) -> str:
        valor = str(self.cleaned_data.get("medio_pago") or "")
        return valor or MedioPago.WEBPAY


def _uuid(valor: str) -> UUID | None:
    try:
        return UUID(valor)
    except ValueError:
        return None


def _requiere_https(ambiente: str) -> bool:
    """Exige HTTPS en pagos reales, salvo pasarelas de prueba en la demo local HTTP."""
    if ambiente == "falso":
        return False
    es_demo_http = bool(
        getattr(settings, "ES_DEMO_LOCAL", False)
        and not getattr(settings, "ES_DEMO_SERVIDOR", False)
    )
    return not (es_demo_http and ambiente in ("sandbox", "integracion"))


def _resultado(request: HttpRequest, encargo: EncargoTienda | None) -> HttpResponse:
    respuesta = render(request, "tienda/resultado.html", {"encargo": encargo})
    respuesta["Referrer-Policy"] = "no-referrer"
    return respuesta


@never_cache
@require_http_methods(["GET", "POST"])
@csp_update(
    {
        "form-action": [
            "https://webpay3gint.transbank.cl",
            "https://webpay3g.transbank.cl",
            "https://sandbox.flow.cl",
            "https://www.flow.cl",
        ]
    }
)
def checkout(request: HttpRequest) -> HttpResponse:
    """Datos de entrega y pago. El carro es público, pero pagar exige una cuenta de cliente.

    Sin sesión se va al acceso de clientes con `next` de vuelta aquí; el carro vive en la
    sesión y se conserva al ingresar, al crear la cuenta (con su código) y con Google (HU-73).
    """
    if not request.user.is_authenticated:
        return redirect(
            f"{reverse('ingreso_clientes')}?{urlencode({'next': reverse('tienda:checkout')})}"
        )
    if not request.user.has_perm("tienda.comprar"):
        raise PermissionDenied("La tienda en línea es para cuentas de clientes.")
    usuario = cast(Usuario, request.user)
    sesion = request.session.get(SESION_CHECKOUT, {})
    clave = _uuid(sesion.get("clave", ""))
    cantidades = carro.leer(request.session, CLAVE_SESION)
    existente = encargo_por_clave(clave) if clave else None
    if existente and existente.pago.estado == EstadoPago.AUTORIZADO:
        if cantidades == sesion.get("cantidades"):
            request.session.pop(CLAVE_SESION, None)
        request.session.pop(SESION_CHECKOUT, None)
        return _resultado(request, existente)
    if existente and (existente.pago.estado == EstadoPago.PENDIENTE or request.method == "POST"):
        return _pasarela(request, existente)
    if not cantidades:
        return redirect("tienda:inicio")
    try:
        cotizacion = cotizar(cantidades, timezone.localdate())
    except ValidationError as error:
        return render(request, "tienda/checkout.html", {"error": error.messages[0]})
    resumen = cotizacion.resumen()
    formulario = EntregaForm(request.POST or None, solo_pago_total=cotizacion.es_stock_pt)
    estado_http = 200
    if request.method == "POST" and formulario.is_valid():
        if (
            clave is None
            or formulario.cleaned_data["clave"] != clave
            or sesion.get("resumen") != resumen
        ):
            formulario.add_error(None, "Cambió el precio o el plazo. Revisa el nuevo resumen.")
        elif _limite_agotado(request):
            formulario.add_error(None, MENSAJE_LIMITE)
            estado_http = 429
        else:
            try:
                medio = formulario.cleaned_data["medio_pago"]
                if _requiere_https(ambiente_para_medio(medio)) and not request.is_secure():
                    raise webpay.WebpayError("El pago requiere una conexión HTTPS.")
                encargo, creado = preparar_encargo(
                    clave, cantidades, resumen, formulario.cleaned_data, usuario
                )
            except ValidationError as error:
                formulario.add_error(None, error)
            except (webpay.WebpayError, flow.FlowError) as error:
                formulario.add_error(None, str(error))
            else:
                if creado:
                    _descontar_limite(request)
                return _pasarela(request, encargo)
    if existente or sesion.get("resumen") != resumen or clave is None:
        clave = uuid4()
        request.session[SESION_CHECKOUT] = {
            "clave": str(clave),
            "resumen": resumen,
            "cantidades": cantidades,
        }
    if formulario.is_bound:
        datos = request.POST.copy()
        datos["clave"] = str(clave)
        formulario.data = datos
    else:
        formulario.initial.update(datos_entrega(usuario), clave=clave)
    fotos_checkout = fotos_productos(variante.producto_id for variante, _, _ in cotizacion.lineas)
    lineas_resumen = [
        {
            "variante": variante,
            "cantidad": cantidad,
            "foto": fotos_checkout.get(variante.producto_id),
        }
        for variante, cantidad, _ in cotizacion.lineas
    ]
    return render(
        request,
        "tienda/checkout.html",
        {
            "formulario": formulario,
            "correo_cuenta": usuario.correo,
            "lineas": lineas_resumen,
            "total": pesos(cotizacion.total),
            "abono": pesos(cotizacion.abono),
            "fecha": cotizacion.fecha,
            "es_stock_pt": cotizacion.es_stock_pt,
        },
        status=estado_http,
    )


def _pasarela(request: HttpRequest, encargo: EncargoTienda) -> HttpResponse:
    if encargo.pago.estado != EstadoPago.PENDIENTE or encargo.requiere_revision:
        return _resultado(request, encargo)
    if request.method == "GET":
        return render(request, "tienda/continuar.html", {"encargo": encargo})
    medio = encargo.pago.medio
    usa_flow = medio == MedioPago.FLOW or (
        medio == MedioPago.TRANSFERENCIA and encargo.ambiente != "falso"
    )
    if usa_flow:
        retorno = request.build_absolute_uri(
            reverse("tienda:retorno_flow") + f"?encargo={encargo.pago.pedido.clave_operacion}"
        )
        confirmacion = request.build_absolute_uri(reverse("tienda:confirmacion_flow"))
    else:
        retorno = request.build_absolute_uri(
            reverse("tienda:retorno") + f"?encargo={encargo.pago.pedido.clave_operacion}"
        )
        confirmacion = ""
    try:
        if _requiere_https(encargo.ambiente) and not request.is_secure():
            raise webpay.WebpayError("El pago requiere una conexión HTTPS.")
        if encargo.vence_en <= timezone.now():
            return _resultado(request, resolver_pago(encargo.pk))
        encargo = iniciar_pago(encargo.pk, retorno, confirmacion=confirmacion)
    except (webpay.WebpayError, flow.FlowError, ValidationError) as error:
        mensaje = error.messages[0] if isinstance(error, ValidationError) else str(error)
        return render(request, "tienda/continuar.html", {"encargo": encargo, "error": mensaje})
    if encargo.pago.estado != EstadoPago.PENDIENTE or not encargo.pago.token:
        return _resultado(request, encargo)
    destino = (
        flow.DESTINOS.get(encargo.ambiente)
        if usa_flow
        else webpay.DESTINOS.get(encargo.ambiente)
        if medio == MedioPago.WEBPAY
        else None
    )
    return render(
        request,
        "tienda/pasarela.html",
        {
            "encargo": encargo,
            "destino": destino,
            "es_flow": usa_flow,
            "es_khipu": medio == MedioPago.TRANSFERENCIA and usa_flow,
            "es_transferencia": medio == MedioPago.TRANSFERENCIA,
        },
    )


@never_cache
@require_POST
def simular(request: HttpRequest) -> HttpResponse:
    clave = _uuid(request.session.get(SESION_CHECKOUT, {}).get("clave", ""))
    encargo = encargo_por_clave(clave) if clave else None
    opcion = request.POST.get("resultado", "")
    if encargo is None or encargo.ambiente != "falso" or opcion not in ("autorizar", "rechazar"):
        raise Http404
    try:
        activo = ambiente_para_medio(encargo.pago.medio) == "falso"
    except (webpay.WebpayError, flow.FlowError, ValidationError):
        activo = False
    if not activo:
        raise Http404
    return _resultado(request, resolver_pago(encargo.pk, simular=opcion))


@csrf_exempt
@never_cache
@require_http_methods(["GET", "POST"])
def retorno(request: HttpRequest) -> HttpResponse:
    parametros = request.POST if request.method == "POST" else request.GET
    token = parametros.get("token_ws")
    cancelacion = parametros.get("TBK_TOKEN")
    clave = _uuid(request.GET.get("encargo", ""))
    encargo = encargo_por_clave(clave) if clave else None
    if clave is None and (token or cancelacion) and len(token or cancelacion or "") <= 120:
        encargo = (
            EncargoTienda.objects.select_related("pago__pedido")
            .filter(pago__token=token or cancelacion)
            .first()
        )
    if encargo is None or encargo.pago.medio != MedioPago.WEBPAY or encargo.ambiente == "falso":
        return _resultado(request, None)
    if (token or cancelacion) and encargo.pago.token != (token or cancelacion):
        return _resultado(request, None)
    # Si la pasarela no responde, conciliación vuelve a consultar el estado.
    with suppress(webpay.WebpayError):
        encargo = resolver_pago(
            encargo.pk, confirmar=bool(token and not cancelacion), cancelar=bool(cancelacion)
        )
    return _resultado(request, encargo)


@csrf_exempt
@never_cache
@require_http_methods(["GET", "POST"])
def retorno_flow(request: HttpRequest) -> HttpResponse:
    parametros = request.POST if request.method == "POST" else request.GET
    token = parametros.get("token")
    clave = _uuid(request.GET.get("encargo", ""))
    encargo = encargo_por_clave(clave) if clave else None
    medios_flow = (MedioPago.FLOW, MedioPago.TRANSFERENCIA)
    if clave is None and token and len(token) <= 120:
        encargo = (
            EncargoTienda.objects.select_related("pago__pedido")
            .filter(pago__medio__in=medios_flow, pago__token=token)
            .first()
        )
    if encargo is None or encargo.pago.medio not in medios_flow or encargo.ambiente == "falso":
        return _resultado(request, None)
    if token and encargo.pago.token != token:
        return _resultado(request, None)
    with suppress(flow.FlowError):
        encargo = resolver_pago(encargo.pk)
    return _resultado(request, encargo)


@csrf_exempt
@never_cache
@require_POST
def confirmacion_flow(request: HttpRequest) -> HttpResponse:
    """Webhook de confirmación de Flow (recibe POST con token y consulta getStatus)."""
    token = request.POST.get("token", "")
    if not token or len(token) > 120:
        return HttpResponse(status=400)
    encargo = (
        EncargoTienda.objects.select_related("pago__pedido")
        .filter(pago__medio__in=(MedioPago.FLOW, MedioPago.TRANSFERENCIA), pago__token=token)
        .exclude(ambiente="falso")
        .first()
    )
    if encargo is not None:
        with suppress(flow.FlowError):
            resolver_pago(encargo.pk)
    return HttpResponse(status=200)
