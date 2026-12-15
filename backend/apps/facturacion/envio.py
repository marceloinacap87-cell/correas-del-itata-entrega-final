"""Envío por correo de un documento tributario emitido, con su PDF adjunto (04-12-2026).

Usa el mismo transporte y la misma regla de destinatarios que las propuestas del portal
(`ventas.aprobaciones._enviar_propuesta`): las cuentas `.test` de la defensa se redirigen a
`DEFENSA_DESTINATARIOS_CORREO`. Cada envío queda en la bitácora; la clave del formulario evita
mandar dos veces el mismo correo por un doble clic.
"""

from smtplib import SMTPException
from typing import Any
from uuid import UUID

from django.conf import settings
from django.core.mail import EmailMessage, get_connection
from django.db import transaction
from django.db.models import Q, QuerySet
from django.template.loader import render_to_string
from django.urls import reverse

from apps.cuentas.models import Bitacora, Rol, Usuario
from apps.cuentas.services import registrar
from apps.produccion.etiquetas import generar_pdf
from apps.sitio.publico import datos_sitio
from apps.ventas.models import Cliente

from .impresion import representar
from .models import DocumentoTributario, EstadoDocumento, TipoDocumento

ACCION = "enviar_documento_correo"
ESTILOS_PDF = settings.BASE_DIR / "static" / "facturacion" / "factura_pdf.css"


class EnvioNoPosibleError(Exception):
    """El documento no se puede enviar (sin correo de destino o falla del transporte)."""


TIPOS_PARA_CLIENTE = (
    TipoDocumento.FACTURA,
    TipoDocumento.BOLETA,
    TipoDocumento.DEBITO,
    TipoDocumento.CREDITO,
)


def documentos_del_cliente(cliente_id: int) -> QuerySet[DocumentoTributario]:
    """Documentos emitidos con folio de un cliente: por período o por sus despachos."""
    return DocumentoTributario.objects.filter(
        Q(cliente_id=cliente_id, periodo__isnull=False)
        | Q(despacho__pedido__cliente_id=cliente_id),
        estado=EstadoDocumento.EMITIDO,
        folio__gt=0,
        tipo__in=TIPOS_PARA_CLIENTE,
    )


def cliente_de(documento: DocumentoTributario) -> Cliente | None:
    if documento.despacho is not None:
        return documento.despacho.pedido.cliente
    return documento.cliente


def destino(documento: DocumentoTributario) -> str:
    """Correo del cliente: quien hizo el pedido en el portal, el de contacto o su única cuenta."""
    cliente = cliente_de(documento)
    if cliente is None:
        return ""
    if documento.despacho is not None:
        comprador = documento.despacho.pedido.creado_por
        if comprador and comprador.cliente_id == cliente.pk and comprador.is_active:
            return comprador.correo
    if cliente.correo_contacto:
        return cliente.correo_contacto
    correos = list(
        Usuario.objects.filter(cliente=cliente, is_active=True)
        .values_list("correo", flat=True)
        .distinct()[:2]
    )
    return correos[0] if len(correos) == 1 else ""


def ultimo_envio(documento: DocumentoTributario) -> Any:
    return (
        Bitacora.objects.filter(accion=ACCION, entidad="facturacion.documentotributario")
        .filter(entidad_id=documento.pk)
        .values_list("creado_en", flat=True)
        .first()
    )


def _destinatarios(correo: str) -> list[str]:
    redireccion = list(getattr(settings, "DEFENSA_DESTINATARIOS_CORREO", ()) or ())
    return redireccion if correo.lower().endswith(".test") and redireccion else [correo]


def _tiene_portal(cliente: Cliente | None) -> bool:
    return bool(
        cliente
        and Usuario.objects.filter(
            cliente=cliente, is_active=True, rol=Rol.CLIENTE_EMPRESA
        ).exists()
    )


def enviar(usuario: Usuario, documento: DocumentoTributario, clave: UUID) -> bool:
    """Envía el documento. Devuelve False si esa misma clave ya se envió (doble clic)."""
    marca = f"clave {clave}"
    if Bitacora.objects.filter(
        accion=ACCION, entidad_id=documento.pk, motivo__endswith=marca
    ).exists():
        return False
    correo = destino(documento)
    if not correo:
        raise EnvioNoPosibleError("El cliente no tiene un correo de contacto registrado.")
    factura = representar(documento, datos_sitio())
    titulo = f"{documento.get_tipo_display()} N.º {documento.folio}"
    cuerpo = [
        "Hola:",
        "",
        f"Te enviamos la {documento.get_tipo_display().lower()} N.º {documento.folio} de "
        f"{settings.RAZON_SOCIAL}, emitida el {factura.fecha:%d-%m-%Y}, "
        "por un total de $" + f"{factura.total:,}".replace(",", ".") + ".",
    ]
    if factura.pedido:
        cuerpo.append(f"Corresponde al pedido N.º {factura.pedido}.")
    cliente = cliente_de(documento)
    if _tiene_portal(cliente):
        origen = getattr(settings, "DEFENSA_ORIGEN", f"https://{settings.DOMINIO_SITIO}")
        cuerpo += [
            "",
            "También puedes verla e imprimirla cuando quieras desde tu cuenta: "
            + origen
            + reverse("portal:factura", args=[documento.pk]),
        ]
    pdf = generar_pdf(
        render_to_string(
            "facturacion/imprimir_pdf.html", {"documento": documento, "factura": factura}
        ),
        estilos=ESTILOS_PDF,
    )
    if pdf is None:
        cuerpo += ["", "El documento va en el enlace de tu cuenta (este correo no trae adjunto)."]
    cuerpo += ["", f"Saludos,\n{settings.NOMBRE_SITIO}"]
    mensaje = EmailMessage(
        f"{settings.NOMBRE_SITIO}: {titulo}",
        "\n".join(cuerpo),
        None,
        _destinatarios(correo),
        connection=get_connection(getattr(settings, "EMAIL_BACKEND_PROPUESTAS", None)),
    )
    if pdf is not None:
        nombre = f"{documento.get_tipo_display().replace(' ', '_')}_{documento.folio}.pdf"
        mensaje.attach(nombre, pdf, "application/pdf")
    try:
        enviados = mensaje.send()
    except (SMTPException, OSError, ValueError) as error:
        raise EnvioNoPosibleError("No se pudo enviar el correo. Inténtalo de nuevo.") from error
    if enviados != 1:
        raise EnvioNoPosibleError("No se pudo enviar el correo. Inténtalo de nuevo.")
    with transaction.atomic():
        registrar(usuario, ACCION, documento, f"{'con' if pdf else 'sin'} PDF · {marca}")
    return True
