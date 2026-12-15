"""Carga incremental e idempotente del modelo analítico BI (HU-101, T15.2)."""

import hashlib
import json
from collections import defaultdict
from datetime import date, datetime
from decimal import ROUND_HALF_UP, Decimal
from uuid import UUID, uuid4

from django.conf import settings
from django.db import connection, transaction
from django.db.models import Max, Q, Sum
from django.utils import timezone

from apps.catalogo.models import Material, Variante
from apps.compras.models import RecepcionCompra
from apps.comun.montos import entero_clp
from apps.cuentas.models import Bitacora, Usuario
from apps.cuentas.services import registrar
from apps.facturacion.models import (
    DocumentoTributario,
    EstadoDocumento,
    EstadoPago,
    Pago,
    TipoDocumento,
)
from apps.inventario.disponible import disponibles_reales, para_mostrar
from apps.inventario.models import EstadoReserva, MovimientoInventario, Reserva, TipoMovimiento
from apps.planificacion.models import Estacion, TiempoEstandar
from apps.produccion.models import (
    EstadoProduccion,
    Lote,
    RecepcionLote,
    RegistroAvance,
    TipoAvance,
)
from apps.ventas.models import Cliente, Despacho, EstadoDespacho, EstadoPedido, LineaPedido

from .models import (
    CargaBI,
    CodigoAreaBI,
    DimArea,
    DimCliente,
    DimEstacion,
    DimFecha,
    DimMaterial,
    DimProducto,
    EstadoCargaBI,
    HechoCompra,
    HechoConsumo,
    HechoDespacho,
    HechoDocumento,
    HechoInventario,
    HechoPago,
    HechoProduccion,
    HechoVenta,
    OrigenDato,
)

# Clave del candado consultivo de PostgreSQL que serializa las cargas (dos cargas simultaneas
# calcularian la misma version con Max + 1 y una fallaria por la restriccion unica).
CANDADO_CARGA_BI = 0x42_49_43_41  # "BICA"

ESTADOS_PEDIDO_EXCLUIDOS = (
    EstadoPedido.CANCELADO,
    EstadoPedido.RECHAZADO,
    EstadoPedido.PENDIENTE_PAGO,
)


def _asegurar_fechas(fechas: set[date]) -> None:
    if not fechas:
        return
    existentes = set(DimFecha.objects.filter(fecha__in=fechas).values_list("fecha", flat=True))
    nuevas = [
        DimFecha(
            fecha=dia,
            ano=dia.year,
            mes=dia.month,
            trimestre=(dia.month - 1) // 3 + 1,
            indice_estacional=Decimal("1.00"),
        )
        for dia in sorted(fechas - existentes)
    ]
    if nuevas:
        DimFecha.objects.bulk_create(nuevas, ignore_conflicts=True)


def _sincronizar_dimensiones() -> None:
    for codigo, nombre in CodigoAreaBI.choices:
        DimArea.objects.update_or_create(codigo=codigo, defaults={"nombre": nombre})

    for cliente in Cliente.objects.all().iterator():
        DimCliente.objects.update_or_create(
            cliente_id=cliente.pk,
            defaults={
                "codigo": cliente.codigo or "",
                "razon_social": cliente.razon_social,
                "categoria": cliente.categoria or "",
                "canal": cliente.tipo,
                "region": cliente.ciudad or "",
            },
        )

    for var in Variante.objects.select_related("producto__categoria").iterator():
        linea = (
            var.producto.categoria.nombre
            if var.producto.categoria_id and var.producto.categoria
            else f"{var.producto.ancho_cm} cm"
        )
        DimProducto.objects.update_or_create(
            variante_id=var.pk,
            defaults={
                "producto_id": var.producto_id,
                "codigo": var.producto.codigo,
                "nombre": var.producto.nombre,
                "linea": linea[:60],
                "color": var.color,
                "largo_cm": var.largo_cm,
            },
        )

    for mat in Material.objects.all().iterator():
        DimMaterial.objects.update_or_create(
            material_id=mat.pk,
            defaults={
                "codigo": mat.codigo,
                "nombre": mat.nombre,
                "tipo": mat.tipo,
                "unidad": mat.unidad,
            },
        )

    for est in Estacion.objects.all().iterator():
        DimEstacion.objects.update_or_create(
            estacion_id=est.pk,
            defaults={"nombre": est.nombre, "orden": est.orden},
        )


def _origen_pedido(pedido_id: int, historicos: set[int], es_prueba: bool) -> str:
    if pedido_id in historicos:
        return OrigenDato.HISTORICO
    if es_prueba or getattr(settings, "ES_DEMO_LOCAL", False):
        return OrigenDato.SINTETICO
    return OrigenDato.REAL


def _serializar_cargas() -> None:
    """Toma el candado de carga hasta el fin de la transaccion en curso.

    En SQLite no hace falta: la escritura ya se serializa a nivel de base de datos.
    """
    if connection.vendor == "postgresql":
        with connection.cursor() as cursor:
            cursor.execute("SELECT pg_advisory_xact_lock(%s)", [CANDADO_CARGA_BI])


def _proxima_version() -> int:
    ultima = CargaBI.objects.aggregate(max_v=Max("version"))["max_v"]
    return int(ultima or 0) + 1


@transaction.atomic
def cargar(
    *,
    desde: date,
    hasta: date,
    clave: UUID | None = None,
    usuario: Usuario | None = None,
) -> CargaBI:
    """Recarga los hechos de la ventana [desde, hasta] de forma atómica e idempotente (HU-101)."""
    # Antes de leer la clave y la version: asi un reintento concurrente con la misma clave
    # espera y devuelve la carga ya hecha, y dos cargas distintas no repiten la version.
    _serializar_cargas()
    clave_efectiva = clave or uuid4()
    existente = CargaBI.objects.filter(clave=clave_efectiva).first()
    if existente is not None:
        return existente

    if desde > hasta:
        desde, hasta = hasta, desde

    carga = CargaBI.objects.create(
        version=_proxima_version(),
        clave=clave_efectiva,
        desde=desde,
        hasta=hasta,
        estado=EstadoCargaBI.EN_CURSO,
        ejecutada_por=usuario,
    )

    _sincronizar_dimensiones()

    historicos = {
        int(eid)
        for eid in Bitacora.objects.filter(
            entidad="ventas.pedido", accion="importar_historico_demo"
        ).values_list("entidad_id", flat=True)
    }

    hoy = timezone.localdate()
    dia_inventario = min(hasta, hoy)
    fechas_necesarias: set[date] = {desde, hasta, dia_inventario}

    # --- 1. HechoVenta (por fecha de creación del pedido)
    lineas_venta = list(
        LineaPedido.objects.filter(
            pedido__creado_en__date__gte=desde,
            pedido__creado_en__date__lte=hasta,
        )
        .exclude(pedido__estado__in=ESTADOS_PEDIDO_EXCLUIDOS)
        .select_related("pedido", "variante__producto")
    )
    for lp in lineas_venta:
        fechas_necesarias.add(timezone.localdate(lp.pedido.creado_en))

    # --- 2. HechoDespacho (por fecha de entrega confirmada)
    despachos = list(
        Despacho.objects.filter(
            estado=EstadoDespacho.ENTREGADO,
            resuelto_en__date__gte=desde,
            resuelto_en__date__lte=hasta,
        )
        .select_related("pedido")
        .prefetch_related("lineas__lote", "pedido__lineas")
    )
    lote_ids_desp = {
        ld.lote_id for d in despachos for ld in d.lineas.all() if ld.lote_id is not None
    }
    recibidas_por_lote: dict[int, int] = {
        int(f["lote_id"]): max(0, int(f["total"] or 0))
        for f in RecepcionLote.objects.filter(lote_id__in=lote_ids_desp)
        .values("lote_id")
        .annotate(total=Sum("conformes"))
    }
    for desp in despachos:
        if desp.resuelto_en:
            fechas_necesarias.add(timezone.localdate(desp.resuelto_en))

    # --- 3. HechoDocumento (emitidos excluyendo guías, por fecha_emision)
    documentos = list(
        DocumentoTributario.objects.filter(
            estado=EstadoDocumento.EMITIDO,
            fecha_emision__gte=desde,
            fecha_emision__lte=hasta,
        )
        .exclude(tipo=TipoDocumento.GUIA)
        .select_related("despacho__pedido")
    )
    for doc in documentos:
        fechas_necesarias.add(doc.fecha_emision)

    # --- 4. HechoPago (autorizados, por pagado_en__date)
    pagos = list(
        Pago.objects.filter(
            estado=EstadoPago.AUTORIZADO,
            pagado_en__date__gte=desde,
            pagado_en__date__lte=hasta,
        ).select_related("pedido")
    )
    for pago in pagos:
        if pago.pagado_en:
            fechas_necesarias.add(timezone.localdate(pago.pagado_en))

    # --- 5. HechoConsumo (salidas/consumos de inventario en la ventana)
    movimientos = list(
        MovimientoInventario.objects.filter(
            aplicado_en__date__gte=desde,
            aplicado_en__date__lte=hasta,
            tipo__in=(TipoMovimiento.CONSUMO, TipoMovimiento.MERMA),
        )
    )
    for mov in movimientos:
        if mov.aplicado_en:
            fechas_necesarias.add(timezone.localdate(mov.aplicado_en))

    # --- 6. HechoCompra (recepciones de compra en la ventana)
    recepciones_compra = list(
        RecepcionCompra.objects.filter(
            creada_en__date__gte=desde,
            creada_en__date__lte=hasta,
        ).select_related("linea__orden__proveedor", "linea__material")
    )
    for rec in recepciones_compra:
        fechas_necesarias.add(timezone.localdate(rec.creada_en))

    # --- 7. HechoProduccion (lotes creados en la ventana + recepciones de bodega I16)
    lotes = list(
        Lote.objects.filter(
            orden__creada_en__date__gte=desde,
            orden__creada_en__date__lte=hasta,
        ).select_related("orden__pedido", "linea_pedido__variante__producto")
    )
    lote_ids_prod = [lote.pk for lote in lotes]
    rec_bodega_prod: dict[int, tuple[int, int]] = {
        int(f["lote_id"]): (max(0, int(f["conf"] or 0)), int(f["dif"] or 0))
        for f in RecepcionLote.objects.filter(lote_id__in=lote_ids_prod)
        .values("lote_id")
        .annotate(conf=Sum("conformes"), dif=Sum("diferencia"))
    }
    avances_por_lote: dict[int, tuple[int, datetime | None, datetime | None]] = {}
    for fila_av in (
        RegistroAvance.objects.filter(lote_id__in=lote_ids_prod)
        .values("lote_id")
        .annotate(
            term=Sum("cantidad", filter=Q(tipo=TipoAvance.TERMINO)),
            primero=Max("ocurrido_en", filter=Q(tipo=TipoAvance.INICIO)),
            ultimo=Max("ocurrido_en", filter=Q(tipo=TipoAvance.TERMINO)),
        )
    ):
        avances_por_lote[int(fila_av["lote_id"])] = (
            int(fila_av["term"] or 0),
            fila_av["primero"],
            fila_av["ultimo"],
        )
    tiempos_est: dict[int, Decimal] = {}
    for te in TiempoEstandar.objects.all():
        tiempos_est[te.producto_id] = tiempos_est.get(te.producto_id, Decimal(0)) + te.minutos_100u
    for lote in lotes:
        fechas_necesarias.add(timezone.localdate(lote.orden.creada_en))

    _asegurar_fechas(fechas_necesarias)

    # Borrado e inserción atómica SOLO de hechos derivados en la ventana [desde, hasta].
    HechoVenta.objects.filter(fecha_id__gte=desde, fecha_id__lte=hasta).delete()
    HechoDespacho.objects.filter(fecha_id__gte=desde, fecha_id__lte=hasta).delete()
    HechoDocumento.objects.filter(fecha_id__gte=desde, fecha_id__lte=hasta).delete()
    HechoPago.objects.filter(fecha_id__gte=desde, fecha_id__lte=hasta).delete()
    HechoInventario.objects.filter(fecha_id=dia_inventario).delete()
    HechoConsumo.objects.filter(fecha_id__gte=desde, fecha_id__lte=hasta).delete()
    HechoCompra.objects.filter(fecha_id__gte=desde, fecha_id__lte=hasta).delete()
    HechoProduccion.objects.filter(fecha_id__gte=desde, fecha_id__lte=hasta).delete()

    # Inserción 1: HechoVenta
    objetos_venta = [
        HechoVenta(
            fecha_id=timezone.localdate(lp.pedido.creado_en),
            cliente_id=lp.pedido.cliente_id,
            producto_id=lp.variante_id,
            pedido_id=lp.pedido_id,
            linea_id=lp.pk,
            canal=lp.pedido.canal,
            estado_pedido=lp.pedido.estado,
            unidades=lp.cantidad,
            neto=lp.subtotal,
            origen=_origen_pedido(lp.pedido_id, historicos, lp.variante.producto.es_prueba),
        )
        for lp in lineas_venta
    ]
    HechoVenta.objects.bulk_create(objetos_venta, batch_size=500)

    # Inserción 2: HechoDespacho (con recepciones de Bodega y horas de flujo I16)
    objetos_despacho: list[HechoDespacho] = []
    for desp in despachos:
        assert desp.resuelto_en is not None
        dia_entrega = timezone.localdate(desp.resuelto_en)
        unidades_env = sum(ld.cantidad for ld in desp.lineas.all())
        unidades_rec = sum(
            recibidas_por_lote.get(ld.lote_id, 0) if ld.lote_id is not None else ld.cantidad
            for ld in desp.lineas.all()
        )
        pedido = desp.pedido
        pedidas = sum(lp.cantidad for lp in pedido.lineas.all())
        entregadas = sum(lp.cantidad_entregada for lp in pedido.lineas.all())
        completo = entregadas >= pedidas and pedidas > 0
        comprometida = pedido.fecha_comprometida
        a_tiempo = comprometida is not None and dia_entrega <= comprometida
        atraso = max(0, (dia_entrega - comprometida).days) if comprometida else 0
        horas = Decimal(
            max(0.0, (desp.resuelto_en - pedido.creado_en).total_seconds()) / 3600.0
        ).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
        objetos_despacho.append(
            HechoDespacho(
                fecha_id=dia_entrega,
                cliente_id=pedido.cliente_id,
                despacho_id=desp.pk,
                pedido_id=pedido.pk,
                unidades_enviadas=unidades_env,
                unidades_recibidas_bodega=unidades_rec,
                validacion_bodega=desp.validacion or "",
                a_tiempo=a_tiempo,
                completo=completo,
                otif=a_tiempo and completo,
                atraso_dias=atraso,
                horas_flujo=horas,
                origen=_origen_pedido(pedido.pk, historicos, False),
            )
        )
    HechoDespacho.objects.bulk_create(objetos_despacho, batch_size=500)

    # Inserción 3: HechoDocumento
    objetos_doc: list[HechoDocumento] = []
    for doc in documentos:
        cliente_id = doc.cliente_id or (
            doc.despacho.pedido.cliente_id if doc.despacho_id and doc.despacho else None
        )
        if cliente_id is None:
            continue
        pedido_id = doc.despacho.pedido_id if doc.despacho_id and doc.despacho else 0
        origen = (
            OrigenDato.HISTORICO
            if pedido_id in historicos
            else (
                OrigenDato.SINTETICO
                if doc.ambiente == "falso" or getattr(settings, "ES_DEMO_LOCAL", False)
                else OrigenDato.REAL
            )
        )
        objetos_doc.append(
            HechoDocumento(
                fecha_id=doc.fecha_emision,
                cliente_id=cliente_id,
                documento_id=doc.pk,
                tipo=doc.tipo,
                signo=-1 if doc.tipo == TipoDocumento.CREDITO else 1,
                neto=int(doc.neto),
                iva=int(doc.iva),
                total=int(doc.total),
                origen=origen,
            )
        )
    HechoDocumento.objects.bulk_create(objetos_doc, batch_size=500)

    # Inserción 4: HechoPago
    objetos_pago: list[HechoPago] = []
    for pago in pagos:
        assert pago.pagado_en is not None
        dia_pago = timezone.localdate(pago.pagado_en)
        base_fecha = pago.pedido.fecha_comprometida or timezone.localdate(pago.pedido.creado_en)
        dias_cobro = max(0, (dia_pago - base_fecha).days)
        objetos_pago.append(
            HechoPago(
                fecha_id=dia_pago,
                cliente_id=pago.pedido.cliente_id,
                pago_id=pago.pk,
                pedido_id=pago.pedido_id,
                medio=pago.medio,
                monto=entero_clp(pago.monto),
                dias_cobro=dias_cobro,
                origen=_origen_pedido(pago.pedido_id, historicos, False),
            )
        )
    HechoPago.objects.bulk_create(objetos_pago, batch_size=500)

    # Inserción 5: HechoInventario (foto del día)
    materiales = list(Material.objects.all())
    reales_inv = disponibles_reales(materiales)
    reservado_por_mat: dict[int, Decimal] = defaultdict(lambda: Decimal(0))
    for fila_res in (
        Reserva.objects.filter(estado=EstadoReserva.VIGENTE)
        .values("material_id")
        .annotate(total=Sum("cantidad"))
    ):
        reservado_por_mat[int(fila_res["material_id"])] = fila_res["total"] or Decimal(0)
    origen_inv = (
        OrigenDato.SINTETICO if getattr(settings, "ES_DEMO_LOCAL", False) else OrigenDato.REAL
    )
    objetos_inv = [
        HechoInventario(
            fecha_id=dia_inventario,
            material_id=mat.pk,
            fisico=mat.stock_fisico,
            reservado=reservado_por_mat[mat.pk],
            disponible=para_mostrar(reales_inv.get(mat.pk, Decimal(0))),
            origen=origen_inv,
        )
        for mat in materiales
    ]
    HechoInventario.objects.bulk_create(objetos_inv, batch_size=500)

    # Inserción 6: HechoConsumo
    objetos_consumo = [
        HechoConsumo(
            fecha_id=timezone.localdate(mov.aplicado_en),
            material_id=mov.material_id,
            movimiento_id=mov.pk,
            pedido_id=None,
            cantidad=abs(mov.cantidad),
            es_merma=mov.tipo == TipoMovimiento.MERMA,
            origen=origen_inv,
        )
        for mov in movimientos
        if mov.aplicado_en is not None
    ]
    HechoConsumo.objects.bulk_create(objetos_consumo, batch_size=500)

    # Inserción 7: HechoCompra
    objetos_compra: list[HechoCompra] = []
    for rec in recepciones_compra:
        orden_c = rec.linea.orden
        dia_rec = timezone.localdate(rec.creada_en)
        fecha_inicio = timezone.localdate(orden_c.creada_en)
        plazo_comp = (
            max(0, (orden_c.fecha_estimada - fecha_inicio).days) if orden_c.fecha_estimada else 0
        )
        plazo_real = max(0, (dia_rec - fecha_inicio).days)
        objetos_compra.append(
            HechoCompra(
                fecha_id=dia_rec,
                material_id=rec.linea.material_id,
                recepcion_id=rec.pk,
                orden_id=orden_c.pk,
                proveedor_nombre=orden_c.proveedor.nombre,
                cantidad_aceptada=rec.aceptada,
                cantidad_rechazada=rec.rechazada,
                plazo_comprometido_dias=plazo_comp,
                plazo_real_dias=plazo_real,
                origen=origen_inv,
            )
        )
    HechoCompra.objects.bulk_create(objetos_compra, batch_size=500)

    # Inserción 8: HechoProduccion (incluye recepción en Bodega y tiempo por etapa I16)
    objetos_prod: list[HechoProduccion] = []
    for lote in lotes:
        dia_ot = timezone.localdate(lote.orden.creada_en)
        term_av, inicio_av, fin_av = avances_por_lote.get(lote.pk, (0, None, None))
        terminadas = (
            lote.cantidad
            if lote.estado == EstadoProduccion.TERMINADO
            else min(term_av, lote.cantidad)
        )
        rec_conf, rec_dif = rec_bodega_prod.get(lote.pk, (0, 0))
        min_100 = tiempos_est.get(lote.linea_pedido.variante.producto_id, Decimal(0))
        min_est = (min_100 * Decimal(lote.cantidad) / Decimal(100)).quantize(
            Decimal("0.01"), rounding=ROUND_HALF_UP
        )
        min_reales = Decimal("0.00")
        horas_etapa = None
        if inicio_av is not None and fin_av is not None and fin_av >= inicio_av:
            segs = (fin_av - inicio_av).total_seconds()
            min_reales = Decimal(segs / 60.0).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
            horas_etapa = Decimal(segs / 3600.0).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
        eficiencia = (
            ((min_est / min_reales) * Decimal(100)).quantize(
                Decimal("0.01"), rounding=ROUND_HALF_UP
            )
            if min_reales > 0 and min_est > 0
            else None
        )
        objetos_prod.append(
            HechoProduccion(
                fecha_id=dia_ot,
                estacion=None,
                producto_id=lote.linea_pedido.variante_id,
                lote_id=lote.pk,
                unidades_plan=lote.cantidad,
                unidades_terminadas=terminadas,
                unidades_recibidas_bodega=rec_conf,
                unidades_diferencia_bodega=rec_dif,
                minutos_estandar=min_est,
                minutos_reales=min_reales,
                eficiencia_pct=eficiencia,
                horas_etapa=horas_etapa,
                origen=_origen_pedido(
                    lote.orden.pedido_id, historicos, lote.linea_pedido.variante.producto.es_prueba
                ),
            )
        )
    HechoProduccion.objects.bulk_create(objetos_prod, batch_size=500)

    filas_por_hecho = {
        "ventas": len(objetos_venta),
        "despachos": len(objetos_despacho),
        "documentos": len(objetos_doc),
        "pagos": len(objetos_pago),
        "inventario": len(objetos_inv),
        "consumos": len(objetos_consumo),
        "compras": len(objetos_compra),
        "produccion": len(objetos_prod),
    }
    huella = hashlib.sha256(
        json.dumps(
            {"desde": desde.isoformat(), "hasta": hasta.isoformat(), "filas": filas_por_hecho},
            sort_keys=True,
        ).encode()
    ).hexdigest()

    carga.filas_por_hecho = filas_por_hecho
    carga.huella = huella
    carga.estado = EstadoCargaBI.COMPLETADA
    carga.finalizada_en = timezone.now()
    carga.save(update_fields=["filas_por_hecho", "huella", "estado", "finalizada_en"])

    if usuario is not None:
        registrar(
            usuario,
            "ejecutar_carga_bi",
            carga,
            motivo=f"Ventana {desde:%d-%m-%Y} a {hasta:%d-%m-%Y} (v{carga.version})",
        )
    return carga
