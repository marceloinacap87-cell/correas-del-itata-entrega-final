"""Prepara documentos de una entrega y conserva el historial de sus envíos."""

from dataclasses import dataclass
from datetime import timedelta
from decimal import ROUND_HALF_UP, Decimal
from typing import Any
from uuid import UUID, uuid4

from django.conf import settings
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction
from django.db.models import Sum
from django.utils import timezone

from apps.catalogo.services import con_iva, neto_desde_total, total_consumidor
from apps.cuentas.models import Usuario
from apps.cuentas.services import registrar
from apps.ventas.models import Cliente, Despacho, EstadoDespacho, Pedido, TipoCliente
from apps.ventas.rut import validar_rut

from . import openfactura
from .facturable import es_facturable
from .models import DocumentoTributario, EstadoDocumento, TipoDocumento

TIPOS_NOTA = (TipoDocumento.CREDITO, TipoDocumento.DEBITO)
EMISOR_REQUERIDO = ("RUTEmisor", "RznSoc", "GiroEmis", "Acteco", "DirOrigen", "CmnaOrigen")


@dataclass(frozen=True)
class Montos:
    neto: int
    iva: int
    total: int


def montos_tributarios(neto: Decimal) -> Montos:
    redondeado = int(neto.to_integral_value(rounding=ROUND_HALF_UP))
    total = int(con_iva(Decimal(redondeado)))
    return Montos(redondeado, total - redondeado, total)


def montos_boleta(lineas: list[tuple[str, int, Decimal]]) -> Montos:
    """Boleta del consumidor (D-38): el total es lo cobrado y de él se desprende el neto."""
    total = total_consumidor((cantidad, precio) for _, cantidad, precio in lineas)
    neto = neto_desde_total(total)
    return Montos(int(neto), int(total - neto), int(total))


def montos_entrega(cliente: Cliente, lineas: list[tuple[str, int, Decimal]]) -> Montos:
    """Montos del documento base de una entrega: boleta del consumidor o factura de empresa."""
    if cliente.tipo == TipoCliente.EMPRESA:
        return montos_tributarios(sum((c * p for _, c, p in lineas), Decimal(0)))
    return montos_boleta(lineas)


def montos_credito_boleta(
    original: DocumentoTributario, total: int, excluir_id: int | None = None
) -> Montos:
    """Nota de crédito sobre una boleta: el monto se indica con IVA, como se cobró (D-38).

    El neto se desprende del total. Si la nota completa el total de la boleta, toma su neto
    y su IVA restantes, para que la anulación completa cuadre al peso con lo cobrado.
    """
    previas = original.notas.filter(tipo=TipoDocumento.CREDITO).exclude(
        estado=EstadoDocumento.RECHAZADO
    )
    if excluir_id is not None:
        previas = previas.exclude(pk=excluir_id)
    acreditado = previas.aggregate(
        total=Sum("total", default=0), neto=Sum("neto", default=0), iva=Sum("iva", default=0)
    )
    if acreditado["total"] + total > original.total:
        raise ValidationError("El crédito supera el total de la boleta original.")
    if acreditado["total"] + total == original.total:
        neto = original.neto - acreditado["neto"]
        return Montos(neto, original.iva - acreditado["iva"], total)
    neto = int(neto_desde_total(Decimal(total)))
    return Montos(neto, total - neto, total)


def lineas_entrega(despacho: Despacho) -> list[tuple[str, int, Decimal]]:
    lineas = getattr(despacho, "lineas_para_dte", None)
    if lineas is None:
        lineas = despacho.lineas.select_related(
            "lote__linea_pedido__variante__producto",
            "linea_pedido__variante__producto",
        ).order_by("pk")
    return [
        (
            str(linea.linea_origen.variante)[:80],
            linea.cantidad,
            linea.linea_origen.precio_neto,
        )
        for linea in lineas
    ]


def _receptor(cliente: Cliente, *, boleta: bool) -> dict[str, str]:
    if not boleta:
        if not all(
            (cliente.rut, cliente.razon_social, cliente.giro, cliente.direccion, cliente.ciudad)
        ):
            raise ValidationError(
                "Completa RUT, razón social, giro, dirección y comuna del cliente."
            )
        validar_rut(cliente.rut or "")
    receptor = {
        "RUTRecep": cliente.rut or "66666666-6",
        "RznSocRecep": cliente.razon_social[:100],
        "GiroRecep": cliente.giro[:40],
        "DirRecep": cliente.direccion[:70],
        "CmnaRecep": cliente.ciudad[:20],
    }
    return {campo: valor for campo, valor in receptor.items() if valor}


def _emisor(ambiente: str, *, boleta: bool) -> dict[str, Any]:
    emisor = dict(settings.OPENFACTURA_EMISOR)
    if ambiente == "desarrollo":
        if not all(emisor.get(campo) for campo in EMISOR_REQUERIDO):
            raise ValidationError("Configura los datos del emisor en OpenFactura de desarrollo.")
        validar_rut(emisor["RUTEmisor"])
    if boleta and emisor:
        emisor["RznSocEmisor"] = emisor.pop("RznSoc", "")
        emisor["GiroEmisor"] = emisor.pop("GiroEmis", "")
        emisor.pop("Acteco", None)
    return emisor


def _preparar_payload(
    documento: DocumentoTributario,
    lineas: list[tuple[str, int, Decimal]],
    transporte: dict[str, Any] | None = None,
    montos_fijos: Montos | None = None,
) -> None:
    """Arma el DTE. `montos_fijos` fija neto, IVA y total (nota de crédito sobre boleta)."""
    boleta = documento.tipo == TipoDocumento.BOLETA
    original = documento.original
    cliente = documento.cliente
    if documento.despacho is not None:
        cliente = documento.despacho.pedido.cliente
    if cliente is None:
        raise ValidationError("Falta el cliente del documento.")
    identificacion = {
        "TipoDTE": documento.tipo,
        "Folio": 0,
        "FchEmis": documento.fecha_emision.isoformat(),
    }
    if boleta:
        # Sin IndMntNeto: el detalle de la boleta va con IVA incluido (D-38).
        identificacion["IndServicio"] = 3
    elif documento.tipo == TipoDocumento.GUIA:
        identificacion["IndTraslado"] = 1
    elif not original:
        identificacion["FmaPago"] = 2 if cliente.plazo_pago_dias else 1
        identificacion["TpoTranCompra"] = 1
        identificacion["TpoTranVenta"] = 1
    neto_exacto = Decimal(0)
    acumulado = 0
    detalle = []
    if boleta and not original:
        montos = montos_boleta(lineas)
        for indice, (nombre, cantidad, precio) in enumerate(lineas, start=1):
            bruto = int(con_iva(precio))
            detalle.append(
                {
                    "NroLinDet": indice,
                    "NmbItem": nombre,
                    "QtyItem": cantidad,
                    "PrcItem": bruto,
                    "MontoItem": cantidad * bruto,
                }
            )
    for indice, (nombre, cantidad, precio) in enumerate(
        [] if boleta and not original else lineas, start=1
    ):
        neto_exacto += cantidad * precio
        montos = montos_tributarios(neto_exacto)
        monto_acumulado = montos.neto
        monto_item = monto_acumulado - acumulado
        detalle.append(
            {
                "NroLinDet": indice,
                "NmbItem": nombre,
                "QtyItem": cantidad,
                "PrcItem": format(precio, "f"),
                "MontoItem": monto_item,
            }
        )
        acumulado = monto_acumulado
    if montos_fijos is not None:
        montos = montos_fijos
    elif not (boleta and not original):
        montos = montos_tributarios(neto_exacto)
    if montos.neto <= 0:
        raise ValidationError("El documento debe tener un monto neto positivo.")
    documento.neto, documento.iva, documento.total = montos.neto, montos.iva, montos.total
    totales = {"MntNeto": montos.neto, "IVA": montos.iva, "MntTotal": montos.total}
    if not boleta:
        totales["TasaIVA"] = 19
    emisor = _emisor(documento.ambiente, boleta=boleta)
    if original:
        emisor_original = original.detalle["dte"]["Encabezado"]["Emisor"]
        if emisor.get("RUTEmisor") != emisor_original.get("RUTEmisor"):
            raise ValidationError("El emisor debe coincidir con el del documento original.")
    if documento.tipo == TipoDocumento.GUIA:
        if not cliente.rut:
            raise ValidationError("Registra el RUT del destinatario de la guía.")
        validar_rut(cliente.rut)
    dte: dict[str, Any] = {
        "Encabezado": {
            "IdDoc": identificacion,
            "Emisor": emisor,
            "Receptor": original.detalle["dte"]["Encabezado"]["Receptor"]
            if original
            else _receptor(cliente, boleta=boleta or documento.tipo == TipoDocumento.GUIA),
            "Totales": totales,
        },
        "Detalle": detalle,
    }
    if documento.tipo == TipoDocumento.GUIA:
        if not transporte:
            raise ValidationError("Registra los datos del transporte.")
        dte["Encabezado"]["Transporte"] = transporte
    if original:
        dte["Referencia"] = [
            {
                "NroLinRef": 1,
                "TpoDocRef": str(original.tipo),
                "FolioRef": str(original.folio),
                "FchRef": original.fecha_emision.isoformat(),
                "CodRef": 3,
                "RazonRef": documento.motivo,
            }
        ]
    documento.detalle = {"response": ["FOLIO"], "dte": dte}


@transaction.atomic
def solicitar_documento(
    usuario: Usuario,
    numero: int,
    *,
    despacho_id: int,
    clave: UUID,
    tipo: int | None = None,
    original_id: int | None = None,
    monto: int = 0,
    motivo: str = "",
    transporte: dict[str, Any] | None = None,
) -> DocumentoTributario:
    pedido = _pedido(usuario, numero)
    despacho = (
        pedido.despachos.select_for_update(of=("self",))
        .select_related("pedido__cliente")
        .get(pk=despacho_id)
    )
    guia = tipo == TipoDocumento.GUIA
    if guia and (original_id or despacho.estado != EstadoDespacho.EN_TRANSITO):
        raise ValidationError("La guía se prepara para un despacho en tránsito.")
    if not guia and despacho.estado != EstadoDespacho.ENTREGADO:
        raise ValidationError("La entrega debe estar confirmada.")
    existente = DocumentoTributario.objects.filter(clave=clave).first()
    if existente:
        if (
            existente.despacho_id,
            existente.original_id,
            existente.tipo if original_id or guia else None,
        ) != (
            despacho.pk,
            original_id,
            tipo,
        ) or (
            original_id
            and (
                (
                    existente.total
                    if existente.original and existente.original.tipo == TipoDocumento.BOLETA
                    else existente.neto
                )
                != monto
                or existente.motivo != motivo.strip()
            )
        ):
            raise ValidationError("La clave ya se usó para otro documento.")
        return existente
    if original_id is None:
        if guia:
            existente = despacho.documentos.filter(tipo=TipoDocumento.GUIA).first()
        else:
            vinculo = (
                despacho.vinculos_documentales.filter(es_base=True)
                .select_related("documento")
                .first()
            )
            if vinculo and vinculo.documento.periodo is not None:
                raise ValidationError("Este despacho ya está incluido en una factura por período.")
            existente = vinculo.documento if vinculo else None
        if existente:
            return existente
        if not guia and not es_facturable(despacho):
            raise ValidationError(
                "El despacho requiere recepción de bodega y entrega confirmada antes de facturarse."
            )
        tipo = (
            TipoDocumento.GUIA
            if guia
            else (
                TipoDocumento.FACTURA
                if pedido.cliente.tipo == TipoCliente.EMPRESA
                else TipoDocumento.BOLETA
            )
        )
        original = None
        montos_fijos = None
        lineas = lineas_entrega(despacho)
    else:
        original = despacho.documentos.get(
            pk=original_id,
            original__isnull=True,
            estado=EstadoDocumento.EMITIDO,
            tipo__in=(TipoDocumento.FACTURA, TipoDocumento.BOLETA),
        )
        motivo = motivo.strip()
        if tipo not in TIPOS_NOTA or not 1 <= monto <= 9_999_999_999 or not 1 <= len(motivo) <= 90:
            raise ValidationError("Indica el tipo de nota, un monto positivo y el motivo.")
        if tipo == TipoDocumento.DEBITO and original.tipo != TipoDocumento.FACTURA:
            raise ValidationError("La nota de débito se emite sobre una factura.")
        if original.ambiente != settings.OPENFACTURA_MODO:
            raise ValidationError("La nota debe emitirse en el ambiente del documento original.")
        montos_fijos = None
        if original.tipo == TipoDocumento.BOLETA:
            montos_fijos = montos_credito_boleta(original, monto)
        elif tipo == TipoDocumento.CREDITO:
            acreditado = (
                original.notas.filter(tipo=tipo)
                .exclude(estado=EstadoDocumento.RECHAZADO)
                .aggregate(total=Sum("neto", default=0))["total"]
            )
            if acreditado + monto > original.neto:
                raise ValidationError("El crédito supera el saldo neto del documento original.")
        neto_nota = montos_fijos.neto if montos_fijos else monto
        lineas = [(motivo[:80], 1, Decimal(neto_nota))]
    ahora = timezone.now()
    documento = DocumentoTributario(
        despacho=despacho,
        original=original,
        tipo=tipo,
        clave=clave,
        motivo=motivo,
        ambiente=settings.OPENFACTURA_MODO,
        fecha_emision=timezone.localdate(ahora),
        siguiente_envio=ahora,
    )
    _preparar_payload(documento, lineas, transporte, montos_fijos)
    documento.save()
    registrar(usuario, "solicitar_documento", documento, f"Entrega {despacho.pk}")
    _programar(documento.pk)
    return documento


def _pedido(usuario: Usuario, numero: int) -> Pedido:
    if not usuario.has_perm("facturacion.gestionar_documentos"):
        raise PermissionDenied
    pedido = Pedido.objects.for_user(usuario).select_for_update().get(numero=numero)
    if not usuario.has_perm("ventas.ver_pedido", pedido):
        raise PermissionDenied
    return pedido


@transaction.atomic
def reintentar_documento(usuario: Usuario, numero: int, documento_id: int) -> None:
    pedido = _pedido(usuario, numero)
    documento = DocumentoTributario.objects.select_for_update().get(
        pk=documento_id, despacho__pedido=pedido
    )
    if documento.estado != EstadoDocumento.RECHAZADO:
        raise ValidationError("Solo se pueden reenviar documentos con rechazo confirmado.")
    if documento.original_id and documento.ambiente != settings.OPENFACTURA_MODO:
        raise ValidationError("La nota debe emitirse en el ambiente del documento original.")
    montos_fijos = None
    if documento.original and documento.original.tipo == TipoDocumento.BOLETA:
        montos_fijos = montos_credito_boleta(
            documento.original, documento.total, excluir_id=documento.pk
        )
    elif documento.tipo == TipoDocumento.CREDITO:
        original = documento.original
        assert original is not None
        acreditado = (
            original.notas.filter(tipo=TipoDocumento.CREDITO)
            .exclude(estado=EstadoDocumento.RECHAZADO)
            .aggregate(total=Sum("neto", default=0))["total"]
        )
        if acreditado + documento.neto > original.neto:
            raise ValidationError("El crédito supera el saldo neto del documento original.")
    documento.ambiente = settings.OPENFACTURA_MODO
    if documento.original_id:
        lineas = [(documento.motivo[:80], 1, Decimal(documento.neto))]
    elif documento.despacho is not None:
        lineas = lineas_entrega(documento.despacho)
    else:
        raise ValidationError("Este documento se gestiona desde facturación por período.")
    transporte = documento.detalle["dte"]["Encabezado"].get("Transporte")
    _preparar_payload(documento, lineas, transporte, montos_fijos)
    documento.clave_envio = uuid4()
    documento.primer_envio = None
    documento.intentos = 0
    documento.estado = EstadoDocumento.PENDIENTE
    documento.error = ""
    documento.siguiente_envio = timezone.now()
    documento.save()
    registrar(usuario, "reintentar_documento", documento)
    _programar(documento.pk)


def _programar(documento_id: int) -> None:
    from .tasks import enviar_documento

    # Beat retoma la fila pendiente si la cola no está disponible al confirmar.
    transaction.on_commit(lambda: enviar_documento.delay(documento_id), robust=True)


def conciliar_documento(usuario: Usuario, numero: int, documento_id: int) -> None:
    with transaction.atomic():
        pedido = _pedido(usuario, numero)
        documento = DocumentoTributario.objects.get(pk=documento_id, despacho__pedido=pedido)
        if documento.estado != EstadoDocumento.CONCILIAR or not documento.token_proveedor:
            raise ValidationError("La conciliación requiere el token informado por OpenFactura.")
    folio = openfactura.recuperar_folio(documento)
    if folio is None:
        raise ValidationError("El registro de OpenFactura aún no confirma este documento.")
    with transaction.atomic():
        actual = DocumentoTributario.objects.select_for_update().get(pk=documento_id)
        if (
            actual.estado != EstadoDocumento.CONCILIAR
            or actual.token_proveedor != documento.token_proveedor
        ):
            return
        if (
            DocumentoTributario.objects.filter(
                ambiente=actual.ambiente, tipo=actual.tipo, folio=folio
            )
            .exclude(pk=actual.pk)
            .exists()
        ):
            raise ValidationError("El folio ya está asociado a otro documento.")
        actual.folio, actual.estado, actual.error = folio, EstadoDocumento.EMITIDO, ""
        actual.save(update_fields=["folio", "estado", "error"])
        registrar(usuario, "conciliar_documento", actual, f"Folio confirmado {folio}")


@transaction.atomic
def reclamar(documento_id: int) -> DocumentoTributario | None:
    documento = DocumentoTributario.objects.select_for_update().get(pk=documento_id)
    ahora = timezone.now()
    if documento.estado != EstadoDocumento.PENDIENTE or documento.siguiente_envio > ahora:
        return None
    if documento.primer_envio and ahora - documento.primer_envio >= timedelta(hours=23):
        documento.estado = EstadoDocumento.CONCILIAR
        documento.error = "Se agotó el plazo seguro de reenvío de la clave."
        documento.save(update_fields=["estado", "error"])
        registrar(None, "resultado_documento", documento, documento.get_estado_display())
        return None
    documento.primer_envio = documento.primer_envio or ahora
    documento.intentos += 1
    documento.siguiente_envio = ahora + timedelta(
        seconds=min(30 * 2 ** min(documento.intentos - 1, 8), 3600)
    )
    documento.save(update_fields=["primer_envio", "intentos", "siguiente_envio"])
    return documento
