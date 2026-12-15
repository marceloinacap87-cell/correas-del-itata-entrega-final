"""Representación impresa de un documento tributario emitido (D-77).

Lee el DTE guardado en `DocumentoTributario.detalle`: no recalcula montos ni inventa datos.
Los datos del emisor salen de `OPENFACTURA_EMISOR` y, si faltan, de la razón social y la
dirección configuradas para el sitio. Lo que no está configurado no se muestra.
"""

from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal, InvalidOperation
from typing import Any

from django.conf import settings

from .models import DocumentoTributario, TipoDocumento

FORMAS_PAGO = {1: "Contado", 2: "Crédito", 3: "Sin costo"}
CODIGOS_REFERENCIA = {
    1: "Anula documento de referencia",
    2: "Corrige texto del documento de referencia",
    3: "Corrige montos",
}


@dataclass
class Linea:
    numero: int
    descripcion: str
    cantidad: Decimal
    precio: Decimal
    total: int


@dataclass
class Referencia:
    documento: str
    folio: str
    fecha: date | None
    razon: str
    codigo: str


@dataclass
class Representacion:
    titulo: str
    folio: int
    fecha: date
    emisor: dict[str, str]
    receptor: dict[str, str]
    forma_pago: str
    lineas: list[Linea]
    neto: int
    iva: int
    total: int
    tasa_iva: int
    con_iva_incluido: bool
    referencias: list[Referencia] = field(default_factory=list)
    transporte: dict[str, str] = field(default_factory=dict)
    pedido: int | None = None
    con_validez_tributaria: bool = False


def _decimal(valor: Any) -> Decimal:
    try:
        return Decimal(str(valor))
    except (InvalidOperation, TypeError, ValueError):
        return Decimal(0)


def _fecha(valor: Any) -> date | None:
    try:
        return date.fromisoformat(str(valor))
    except (TypeError, ValueError):
        return None


def _emisor(dte_emisor: dict[str, Any], sitio: Any) -> dict[str, str]:
    """`sitio` es un `DatosSitio` (o None): aporta dirección, teléfono y correo publicados."""
    config = getattr(sitio, "configuracion", None)
    configurado = {**dict(getattr(settings, "OPENFACTURA_EMISOR", {}) or {}), **dte_emisor}
    emisor = {
        "razon_social": configurado.get("RznSoc")
        or configurado.get("RznSocEmisor")
        or settings.RAZON_SOCIAL,
        "rut": configurado.get("RUTEmisor", ""),
        "giro": configurado.get("GiroEmis") or configurado.get("GiroEmisor", ""),
        "direccion": configurado.get("DirOrigen") or getattr(config, "direccion", ""),
        "comuna": configurado.get("CmnaOrigen") or getattr(config, "comuna", ""),
        "telefono": configurado.get("Telefono") or getattr(sitio, "telefono", ""),
        "correo": configurado.get("CorreoEmisor") or getattr(sitio, "correo", ""),
        "sucursal_sii": configurado.get("SucursalSII", ""),
    }
    return {clave: str(valor) for clave, valor in emisor.items() if valor}


def representar(documento: DocumentoTributario, sitio: Any = None) -> Representacion:
    dte = (documento.detalle or {}).get("dte", {})
    encabezado = dte.get("Encabezado", {})
    identificacion = encabezado.get("IdDoc", {})
    receptor = encabezado.get("Receptor", {})
    totales = encabezado.get("Totales", {})
    boleta = documento.tipo == TipoDocumento.BOLETA
    lineas = [
        Linea(
            numero=int(item.get("NroLinDet") or indice),
            descripcion=str(item.get("NmbItem", "")),
            cantidad=_decimal(item.get("QtyItem")),
            precio=_decimal(item.get("PrcItem")),
            total=int(item.get("MontoItem") or 0),
        )
        for indice, item in enumerate(dte.get("Detalle", []), start=1)
    ]
    referencias = [
        Referencia(
            documento=_nombre_tipo(ref.get("TpoDocRef")),
            folio=str(ref.get("FolioRef", "")),
            fecha=_fecha(ref.get("FchRef")),
            razon=str(ref.get("RazonRef", "")),
            codigo=CODIGOS_REFERENCIA.get(int(ref.get("CodRef") or 0), ""),
        )
        for ref in dte.get("Referencia", [])
    ]
    transporte = encabezado.get("Transporte", {})
    chofer = transporte.get("Chofer", {}) if isinstance(transporte, dict) else {}
    datos_transporte = {
        "destino": " ".join(
            filter(None, [transporte.get("DirDest", ""), transporte.get("CmnaDest", "")])
        ),
        "transportista": transporte.get("RUTTrans", ""),
        "chofer": " ".join(
            filter(None, [chofer.get("NombreChofer", ""), chofer.get("RUTChofer", "")])
        ),
        "patente": transporte.get("Patente", ""),
    }
    pedido = documento.despacho.pedido.numero if documento.despacho is not None else None
    return Representacion(
        titulo=f"{documento.get_tipo_display()} electrónica".upper(),
        folio=int(documento.folio or 0),
        fecha=_fecha(identificacion.get("FchEmis")) or documento.fecha_emision,
        emisor=_emisor(encabezado.get("Emisor", {}), sitio),
        receptor={
            "razon_social": str(receptor.get("RznSocRecep", "")),
            "rut": str(receptor.get("RUTRecep", "")),
            "giro": str(receptor.get("GiroRecep", "")),
            "direccion": str(receptor.get("DirRecep", "")),
            "comuna": str(receptor.get("CmnaRecep", "")),
        },
        forma_pago=FORMAS_PAGO.get(int(identificacion.get("FmaPago") or 0), ""),
        lineas=lineas,
        neto=documento.neto,
        iva=documento.iva,
        total=documento.total,
        tasa_iva=int(totales.get("TasaIVA") or 19),
        con_iva_incluido=boleta,
        referencias=referencias,
        transporte={clave: valor for clave, valor in datos_transporte.items() if valor},
        pedido=pedido,
        # Solo un ambiente de producción emite documentos válidos ante el SII.
        con_validez_tributaria=documento.ambiente == "produccion",
    )


def _nombre_tipo(valor: Any) -> str:
    try:
        return TipoDocumento(int(valor)).label
    except (TypeError, ValueError):
        return str(valor or "")
