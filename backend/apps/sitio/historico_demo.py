"""Importación sintética cerrada: no ejecuta producción, stock ni integraciones externas."""

import json
import math
from calendar import monthrange
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path
from uuid import NAMESPACE_URL, uuid5

from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import transaction
from django.utils import timezone

from apps.catalogo.models import Color, Variante
from apps.catalogo.services import con_iva
from apps.cuentas.management.commands.cargar_caso import (
    DEMANDA_POR_ANO,
    LARGOS,
    PRODUCTOS,
    repartir_por_largo,
)
from apps.cuentas.models import Rol, Usuario
from apps.cuentas.services import registrar
from apps.facturacion.documentos import montos_entrega
from apps.facturacion.models import (
    DocumentoTributario,
    EstadoDocumento,
    EstadoPago,
    MedioPago,
    Pago,
    TipoDocumento,
)
from apps.produccion.models import EstadoProduccion, Lote, OrdenTrabajo
from apps.ventas.models import (
    Canal,
    Cliente,
    Despacho,
    EstadoDespacho,
    EstadoPedido,
    LineaDespacho,
    LineaPedido,
    MedioDespacho,
    Pedido,
    TipoCliente,
)
from apps.ventas.services import siguiente_numero

CONFIGURACION = Path(__file__).with_name("demo") / "historico.json"


@dataclass(frozen=True)
class EncargoHistorico:
    clave: str
    periodo: date
    campana: str
    consumidor: bool
    cantidad: int
    producto: str
    color: str
    registrado: date
    entregado: date
    cancelado: bool = False


def identificador(texto):
    return uuid5(NAMESPACE_URL, f"talabarteria-demo/{texto}")


def configuracion():
    return json.loads(CONFIGURACION.read_text(encoding="utf-8"))


def exigir_base_demo():
    destino = Path(settings.BASE_DIR) / "datos_demo" / "catalogo.sqlite3"
    base = settings.DATABASES["default"]
    if (
        not getattr(settings, "ES_DEMO_LOCAL", False)
        or base["ENGINE"] != "django.db.backends.sqlite3"
        or Path(base["NAME"]).resolve() != destino.resolve()
    ):
        raise ValidationError("El histórico solo admite la base separada de demostración.")


def _partes(total, maximo):
    numero = max(1, math.ceil(total / maximo))
    base, resto = divmod(total, numero)
    return [base + (i < resto) for i in range(numero)]


def plan_historico(config=None):
    """24 meses cerrados, conservando exactamente la demanda del caso por mes de entrega."""
    config = config or configuracion()
    inicio = date.fromisoformat(config["inicio"])
    fin = date.fromisoformat(config["fin"])
    if inicio.day != 1 or fin.day != monthrange(fin.year, fin.month)[1]:
        raise ValidationError("El histórico debe abarcar meses completos.")
    if fin >= timezone.localdate():
        raise ValidationError("El histórico no puede incluir fechas actuales o futuras.")
    periodo = inicio
    resultado = []
    while periodo <= fin:
        try:
            total = DEMANDA_POR_ANO[periodo.year][periodo.month - 1]
        except (KeyError, IndexError) as error:
            raise ValidationError("No hay demanda observada para todo el período.") from error
        consumidor = total * config["porcentaje_consumidor"] // 100
        campanas = config["fechas_por_ano"].get(
            periodo.strftime("%Y-%m"), config["campanas"][str(periodo.month)]
        )
        for minorista, unidades, maximo in (
            (False, total - consumidor, config["maximo_empresa"]),
            (True, consumidor, config["maximo_consumidor"]),
        ):
            for indice, cantidad in enumerate(_partes(unidades, maximo)):
                nombre, dia = campanas[indice % len(campanas)]
                # Los Cyber se compran durante el evento; regalos se entregan antes de la fecha.
                digital = nombre in ("CyberDay", "CyberMonday", "Black Friday")
                ancla = date(periodo.year, periodo.month, dia)
                if digital:
                    registro = ancla + timedelta(days=indice % 3)
                    entrega = registro + timedelta(days=7 if minorista else 10)
                else:
                    entrega = ancla - timedelta(days=1 + indice % 8)
                    registro = entrega - timedelta(days=7 if minorista else 15)
                # Las campañas de fin de mes se entregan dentro del mes contable de referencia.
                ultimo = periodo.replace(day=monthrange(periodo.year, periodo.month)[1])
                entrega = min(entrega, ultimo)
                if registro >= entrega:
                    registro = entrega - timedelta(days=1)
                codigo = PRODUCTOS[indice % len(PRODUCTOS)][0]
                # Preferencia sintética por hebilla de fragua en la temporada huasa.
                if periodo.month in (8, 9) and indice % 3 == 0:
                    codigo = "C4-F"
                clave = f"{config['version']}/{periodo:%Y-%m}/{int(minorista)}/{indice}"
                resultado.append(
                    EncargoHistorico(
                        clave,
                        periodo,
                        nombre,
                        minorista,
                        cantidad,
                        codigo,
                        Color.values[indice % len(Color.values)],
                        registro,
                        entrega,
                    )
                )
        # Un pedido cancelado por mes: no integra unidades vendidas, cobros ni documentos.
        resultado.append(
            EncargoHistorico(
                f"{config['version']}/{periodo:%Y-%m}/cancelado",
                periodo,
                "Cancelación de prueba",
                False,
                50,
                "C4-L",
                Color.NEGRO,
                periodo + timedelta(days=2),
                periodo + timedelta(days=20),
                True,
            )
        )
        periodo = date(periodo.year + (periodo.month == 12), periodo.month % 12 + 1, 1)
    return resultado


def _instante(dia, hora=12):
    return timezone.make_aware(datetime.combine(dia, time(hora)))


@transaction.atomic
def importar_historico(plan, config=None):
    """Carga de legado, atómica e idempotente; auditada hoy como simulación, sin fingir avances."""
    exigir_base_demo()
    config = config or configuracion()
    actor = Usuario.objects.select_for_update().filter(rol=Rol.DUENO).first()
    if actor is None:
        raise ValidationError("Ejecuta preparar_demo antes de cargar el histórico.")
    empresas = list(Cliente.objects.filter(codigo__in=[f"CL-{i:02}" for i in range(1, 11)]))
    return importar_legado_sintetico(
        plan, config=config, actor=actor, empresas=empresas, codigo_consumidor="HDEMO-CONS"
    )


@transaction.atomic
def importar_legado_sintetico(plan, *, config, actor, empresas, codigo_consumidor):
    """Persiste el histórico sintético de un destino validado por su comando de carga."""
    variantes = {
        (v.producto.codigo, v.color, v.largo_cm): v
        for v in Variante.objects.select_related("producto").filter(
            producto__codigo__in=[p[0] for p in PRODUCTOS]
        )
    }
    if len(empresas) != 10 or len(variantes) != 48:
        raise ValidationError("Se requieren diez clientes empresa y las 48 variantes del caso.")
    consumidor, _ = Cliente.objects.get_or_create(
        codigo=codigo_consumidor,
        defaults={
            "razon_social": "Consumidor histórico de demostración",
            "tipo": TipoCliente.CONSUMIDOR,
            "ciudad": "Chillán",
        },
    )
    precios = {p[0]: (Decimal(p[3]), Decimal(p[4])) for p in PRODUCTOS}
    creados = 0
    for indice, encargo in enumerate(plan):
        clave = identificador(encargo.clave)
        if Pedido.objects.filter(clave_operacion=clave).exists():
            continue
        cliente = consumidor if encargo.consumidor else empresas[indice % len(empresas)]
        factor = Decimal(config["factores_precio"][str(encargo.periodo.year)])
        empresa, publico = precios[encargo.producto]
        precio = (
            publico * factor / Decimal("1.19") if encargo.consumidor else empresa * factor
        ).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
        pedido = Pedido.objects.create(
            numero=siguiente_numero(),
            cliente=cliente,
            canal=(Canal.PORTAL if encargo.consumidor and indice % 2 else Canal.TIENDA)
            if encargo.consumidor
            else (Canal.WHATSAPP if indice % 2 else Canal.TELEFONO),
            estado=EstadoPedido.CANCELADO if encargo.cancelado else EstadoPedido.ENTREGADO,
            fecha_solicitada=encargo.entregado,
            fecha_comprometida=encargo.entregado,
            clave_operacion=clave,
            creado_por=actor,
        )
        Pedido.objects.filter(pk=pedido.pk).update(creado_en=_instante(encargo.registrado))
        lineas = []
        for largo, cantidad in zip(LARGOS, repartir_por_largo(encargo.cantidad), strict=True):
            if cantidad:
                lineas.append(
                    LineaPedido.objects.create(
                        pedido=pedido,
                        variante=variantes[encargo.producto, encargo.color, largo],
                        cantidad=cantidad,
                        precio_neto=precio,
                        cantidad_entregada=0 if encargo.cancelado else cantidad,
                    )
                )
        if not encargo.cancelado:
            _cerrar_venta(pedido, lineas, encargo, actor)
        registrar(
            actor,
            "importar_historico_demo",
            pedido,
            f"SIMULACIÓN {config['version']}; {encargo.campana}; "
            f"mes de venta {encargo.periodo:%Y-%m}; "
            "legado sin movimientos ni tiempos de producción.",
        )
        creados += 1
    return creados


def _cerrar_venta(pedido, lineas, encargo, actor):
    orden = OrdenTrabajo.objects.create(
        numero=siguiente_numero("orden_trabajo"),
        pedido=pedido,
        estado=EstadoProduccion.TERMINADO,
        clave_operacion=identificador(encargo.clave + "/ot"),
        creada_por=actor,
    )
    OrdenTrabajo.objects.filter(pk=orden.pk).update(
        creada_en=_instante(encargo.registrado + timedelta(days=1))
    )
    despacho = Despacho.objects.create(
        pedido=pedido,
        fecha=encargo.entregado,
        medio=MedioDespacho.RETIRO if encargo.consumidor else MedioDespacho.RUTA_PROPIA,
        bultos=math.ceil(encargo.cantidad / 50),
        estado=EstadoDespacho.ENTREGADO,
        clave_operacion=identificador(encargo.clave + "/despacho"),
        creado_por=actor,
        resuelto_en=_instante(encargo.entregado, 16),
        guia=f"DEMO-HIST-{pedido.numero}",
    )
    posicion = 0
    for linea in lineas:
        for cantidad in _partes(linea.cantidad, 50):
            posicion += 1
            lote = Lote.objects.create(
                orden=orden,
                linea_pedido=linea,
                posicion=posicion,
                cantidad=cantidad,
                estado=EstadoProduccion.TERMINADO,
                codigo_qr=identificador(f"{encargo.clave}/lote/{posicion}"),
            )
            LineaDespacho.objects.create(despacho=despacho, lote=lote, cantidad=cantidad)
    montos = montos_entrega(
        pedido.cliente,
        [(str(linea.variante), linea.cantidad, linea.precio_neto) for linea in lineas],
    )
    neto, iva, total = montos.neto, montos.iva, montos.total
    tipo = TipoDocumento.BOLETA if encargo.consumidor else TipoDocumento.FACTURA
    documento = DocumentoTributario.objects.create(
        despacho=despacho,
        tipo=tipo,
        estado=EstadoDocumento.EMITIDO,
        clave=identificador(encargo.clave + "/documento"),
        clave_envio=identificador(encargo.clave + "/envio"),
        folio=8_000_000 + pedido.numero,
        neto=neto,
        iva=iva,
        total=total,
        ambiente="falso",
        motivo="SIMULACIÓN: importación histórica de demo",
        detalle=_detalle_demo(pedido, lineas, encargo, tipo, montos),
        fecha_emision=encargo.entregado,
        siguiente_envio=_instante(encargo.entregado),
    )
    DocumentoTributario.objects.filter(pk=documento.pk).update(
        creado_en=_instante(encargo.entregado)
    )
    # Cobro al entregar: evita inventar deuda vigente que altere los cupos del caso.
    Pago.objects.create(
        pedido=pedido,
        medio=MedioPago.TRANSFERENCIA,
        monto=total,
        estado=EstadoPago.AUTORIZADO,
        pagado_en=_instante(encargo.entregado, 17),
        clave_registro=identificador(encargo.clave + "/pago"),
        referencia=f"DEMO HISTÓRICO · {encargo.campana}",
    )


def _detalle_demo(pedido, lineas, encargo, tipo, montos):
    """Conserva el formato que leen la exportación y las notas, sin enviar un DTE."""
    acumulado = Decimal(0)
    anterior = 0
    detalle = []
    for indice, linea in enumerate(lineas, start=1):
        precio = con_iva(linea.precio_neto) if encargo.consumidor else linea.precio_neto
        acumulado += linea.cantidad * precio
        entero = int(acumulado.quantize(Decimal(1), rounding=ROUND_HALF_UP))
        detalle.append(
            {
                "NroLinDet": indice,
                "NmbItem": str(linea.variante),
                "QtyItem": linea.cantidad,
                "PrcItem": str(precio),
                "MontoItem": entero - anterior,
            }
        )
        anterior = entero
    return {
        "simulacion": True,
        "campana": encargo.campana,
        "origen": encargo.clave,
        "response": ["FOLIO"],
        "dte": {
            "Encabezado": {
                "IdDoc": {"TipoDTE": tipo, "Folio": 0, "FchEmis": encargo.entregado.isoformat()},
                "Emisor": {},
                "Receptor": {
                    "RUTRecep": pedido.cliente.rut or "66666666-6",
                    "RznSocRecep": pedido.cliente.razon_social,
                    "CmnaRecep": pedido.cliente.ciudad,
                },
                "Totales": {"MntNeto": montos.neto, "IVA": montos.iva, "MntTotal": montos.total},
            },
            "Detalle": detalle,
        },
    }
