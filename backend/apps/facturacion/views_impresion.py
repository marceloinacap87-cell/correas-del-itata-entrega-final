"""Ver, imprimir y enviar por correo un documento tributario emitido (D-77)."""

from typing import cast
from uuid import UUID, uuid4

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.http import Http404, HttpRequest, HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_GET, require_POST

from apps.cuentas.models import Usuario
from apps.sitio.publico import datos_sitio
from apps.ventas.models import Pedido

from . import envio
from .impresion import representar
from .models import DocumentoTributario, EstadoDocumento


def _documento_del_negocio(request: HttpRequest, pk: int) -> tuple[Usuario, DocumentoTributario]:
    usuario = request.user
    if not isinstance(usuario, Usuario) or not usuario.has_perm("facturacion.gestionar_documentos"):
        raise PermissionDenied
    documento = get_object_or_404(
        DocumentoTributario.objects.select_related(
            "despacho__pedido__cliente", "despacho__pedido__creado_por", "cliente", "original"
        ),
        pk=pk,
    )
    if documento.estado != EstadoDocumento.EMITIDO or not documento.folio:
        raise Http404("El documento aún no tiene folio.")
    if documento.despacho is not None:
        pedido = documento.despacho.pedido
        if not Pedido.objects.for_user(usuario).filter(
            pk=pedido.pk
        ).exists() or not usuario.has_perm("ventas.ver_pedido", pedido):
            raise PermissionDenied
    return usuario, documento


@login_required
@require_GET
def imprimir_documento(request: HttpRequest, pk: int) -> HttpResponse:
    _, documento = _documento_del_negocio(request, pk)
    return render(
        request,
        "facturacion/imprimir.html",
        {
            "documento": documento,
            "factura": representar(documento, datos_sitio()),
            "envio": {
                "clave": uuid4(),
                "destino": envio.destino(documento),
                "ultimo": envio.ultimo_envio(documento),
            },
        },
    )


def _volver(request: HttpRequest, documento: DocumentoTributario) -> HttpResponse:
    if request.POST.get("volver") == "documentos" and documento.despacho is not None:
        return redirect("ventas:documentos", numero=documento.despacho.pedido.numero)
    return redirect("imprimir_documento", pk=documento.pk)


@login_required
@require_POST
def enviar_documento_correo(request: HttpRequest, pk: int) -> HttpResponse:
    usuario, documento = _documento_del_negocio(request, pk)
    try:
        clave = UUID(request.POST.get("clave", ""))
    except ValueError:
        messages.error(request, "La solicitud no es válida. Vuelve a intentarlo.")
        return _volver(request, documento)
    try:
        if envio.enviar(usuario, documento, clave):
            messages.success(
                request,
                f"{documento.get_tipo_display()} N.º {documento.folio} enviada a "
                f"{envio.destino(documento)}.",
            )
        else:
            messages.info(request, "Ese envío ya se había hecho.")
    except envio.EnvioNoPosibleError as error:
        messages.error(request, str(error))
    return _volver(request, documento)


@login_required
@require_GET
def factura_cliente(request: HttpRequest, pk: int) -> HttpResponse:
    """El cliente empresa ve e imprime sus documentos emitidos desde el portal."""
    if not request.user.has_perm("ventas.ver_mis_pedidos"):
        raise PermissionDenied
    usuario = cast(Usuario, request.user)
    if usuario.cliente_id is None:
        raise PermissionDenied
    documento = get_object_or_404(
        envio.documentos_del_cliente(usuario.cliente_id).select_related(
            "despacho__pedido", "original"
        ),
        pk=pk,
    )
    respuesta = render(
        request,
        "facturacion/imprimir.html",
        {
            "documento": documento,
            "factura": representar(documento, datos_sitio()),
            "vista_cliente": True,
        },
    )
    respuesta["Cache-Control"] = "no-store"
    return respuesta
