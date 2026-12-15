"""Prepara bandejas operativas mediante los servicios que usa la página."""

from datetime import date, timedelta
from decimal import Decimal
from uuid import NAMESPACE_URL, uuid5

from django.core.exceptions import ValidationError
from django.utils import timezone

from apps.catalogo.models import Color, Material, Variante
from apps.catalogo.services import materiales_de_pedido
from apps.compras.models import OrdenCompra, ProveedorMaterial
from apps.compras.ordenes import aprobar_orden, emitir_orden, recibir_linea
from apps.facturacion.documentos import solicitar_documento
from apps.facturacion.models import EstadoDocumento
from apps.facturacion.tasks import enviar_documento
from apps.indicadores.predictivo import ejecutar
from apps.inventario.models import ResultadoRevision, TipoMovimiento
from apps.inventario.movimientos import registrar_movimiento
from apps.inventario.revisiones import revisar_materiales
from apps.planificacion.estaciones import guardar_estacion
from apps.planificacion.evaluacion import evaluar_pedido
from apps.planificacion.models import Estacion
from apps.produccion.avances import registrar_avance
from apps.produccion.models import MotivoDiferenciaRecepcion, TipoAvance
from apps.produccion.recepciones import recibir_lote
from apps.produccion.services import generar_orden, limite_lote
from apps.ventas.aprobaciones import aprobar_pedido, cerrar_propuesta, confirmar_propuesta
from apps.ventas.cambios import cambiar
from apps.ventas.despachos import registrar_despacho, resolver_despacho
from apps.ventas.models import Canal, EstadoDespacho, EstadoPedido, MedioDespacho, Pedido
from apps.ventas.services import LineaSolicitada, registrar_pedido

VERSION = "defensa-postgres-v1"
PEDIDOS = {
    2: 100,
    3: 50,
    4: 50,
    5: 80,
    6: 90,
    7: 50,
    8: 70,
    9: 60,
    10: 55,
    12: 120,
    13: 50,
    14: 100,
    15: 50,
    16: 50,
}


def clave_defensa(caso, paso="pedido"):
    sufijo = "" if paso == "pedido" else f"/{paso}"
    return uuid5(NAMESPACE_URL, f"{VERSION}/DEF-{caso:02d}{sufijo}")


def preparar_stock(actor):
    for codigo, cantidad in (
        ("CUE-NEG", "40"),
        ("HEB-EST", "900"),
        ("REM-PAS", "1800"),
        ("HIL-TIN", "1"),
    ):
        material = Material.objects.filter(codigo=codigo).first()
        if material is None:
            raise ValidationError(f"Falta el material {codigo} del catálogo.")
        registrar_movimiento(
            usuario=actor,
            material_id=material.pk,
            tipo=TipoMovimiento.ENTRADA,
            cantidad=Decimal(cantidad),
            clave=uuid5(NAMESPACE_URL, f"{VERSION}/stock/{codigo}"),
            motivo="Entrada de evaluación para los pedidos de defensa",
            referencia=VERSION,
        )


def asignar_estaciones(perfiles):
    for indice, estacion in enumerate(Estacion.objects.filter(activa=True)):
        responsable = perfiles["operario" if indice < 5 else "operario2"]
        if estacion.responsable_id != responsable.pk:
            estacion.responsable = responsable
            guardar_estacion(usuario=perfiles["dueno"], estacion=estacion)


def preparar_compras(perfiles):
    oferta = (
        ProveedorMaterial.objects.filter(
            material__codigo="HEB-EST", proveedor__cupo_credito__isnull=True
        )
        .order_by("lote_minimo", "pk")
        .first()
    )
    if oferta is None:
        raise ValidationError("Falta una oferta sin cupo de crédito para HEB-EST.")
    compras = {}
    for caso in (1, 2, 3):
        codigo = f"C-{caso:02d}"
        clave = uuid5(NAMESPACE_URL, f"{VERSION}/{codigo}")
        orden = OrdenCompra.objects.filter(clave_operacion=clave).first()
        if orden is None:
            cantidad = oferta.lote_minimo * 2
            orden = aprobar_orden(
                usuario=perfiles["dueno"],
                oferta_id=oferta.pk,
                cantidad=cantidad,
                fecha=timezone.localdate() + timedelta(days=7),
                clave=clave,
            )
            emitir_orden(usuario=perfiles["bodega"], orden_id=orden.pk)
            if caso in (2, 3):
                recibir_linea(
                    usuario=perfiles["bodega"],
                    linea_id=orden.lineas.get().pk,
                    aceptada=oferta.lote_minimo if caso == 2 else cantidad,
                    rechazada=Decimal(0),
                    motivo="Recepción de compra de evaluación",
                    clave=uuid5(clave, "recepcion"),
                )
        compras[codigo] = orden.pk
    return compras


def preparar_motor(actor, desde, hasta):
    diciembre = date(hasta.year + (hasta.month == 12), 12, 1)
    versiones = {}
    for codigo, ajuste, mes, motivo in (
        ("M-01", Decimal(0), None, ""),
        ("M-02", Decimal(20), diciembre, "Campaña de Navidad para la defensa"),
    ):
        corrida = ejecutar(
            usuario=actor,
            desde=desde,
            hasta=hasta,
            horizonte=6,
            fuente="caso",
            alfa=Decimal("0.3"),
            color=Color.NEGRO,
            ajuste=ajuste,
            mes_evento=mes,
            motivo=motivo,
            clave=uuid5(NAMESPACE_URL, f"{VERSION}/{codigo}"),
        )
        versiones[codigo] = corrida.pk
    return versiones


def preparar_flujo(perfiles, cliente, variante, *, facturacion_simulada):
    estaciones = list(Estacion.objects.filter(activa=True).select_related("responsable"))
    if not estaciones or any(
        e.responsable is None
        or not e.responsable.is_active
        or not e.responsable.has_perm("produccion.registrar_avance")
        for e in estaciones
    ):
        raise ValidationError("Cada estación activa requiere un responsable con permiso de avance.")

    variante_fragua = (
        Variante.objects.select_related("producto")
        .filter(producto__codigo="C4-F", color=Color.NEGRO, largo_cm=100)
        .first()
    )
    if variante_fragua is None:
        raise ValidationError("Falta la variante C4-F negra de 100 cm.")
    casos = {**PEDIDOS, **({11: 50} if facturacion_simulada else {})}
    numeros = {}
    for caso, cantidad in sorted(casos.items()):
        clave = clave_defensa(caso)
        existente = Pedido.objects.filter(clave_operacion=clave).first()
        if existente:
            if existente.cliente_id != cliente.pk:
                raise ValidationError(f"La clave DEF-{caso:02d} pertenece a otro cliente.")
            numeros[caso] = existente.numero
            continue
        try:
            numeros[caso] = _preparar_pedido(
                caso,
                cantidad,
                perfiles,
                cliente,
                variante_fragua if caso == 12 else variante,
                estaciones,
            )
        except ValidationError as error:
            raise ValidationError(f"DEF-{caso:02d}: {'; '.join(error.messages)}") from error
    return numeros


def _preparar_pedido(caso, cantidad, perfiles, cliente, variante, estaciones):
    dueno = perfiles["dueno"]
    comercial = perfiles["comercial"]
    bodega = perfiles["bodega"]
    pedido = registrar_pedido(
        usuario=dueno,
        cliente=cliente,
        canal=Canal.TELEFONO,
        lineas=[LineaSolicitada(variante, cantidad)],
        clave_operacion=clave_defensa(caso),
        fecha_solicitada=timezone.localdate() + timedelta(days=10 + caso),
    ).pedido
    numero = pedido.numero
    if caso == 15:
        cambiar(dueno, numero, "cancelar", None, "Cancelación solicitada en el caso de evaluación.")
        return numero

    evaluacion = evaluar_pedido(usuario=comercial, numero=numero)
    if caso == 2:
        return numero
    if caso == 12:
        materiales = materiales_de_pedido(pedido)
        if materiales is None or materiales.sin_lista:
            raise ValidationError("El caso requiere una receta activa para C4-F.")
        faltantes = {fila.material.codigo for fila in materiales.lineas if fila.faltante > 0}
        if faltantes != {"HEB-FRA"}:
            raise ValidationError("El caso requiere que falte solo la hebilla de fragua HEB-FRA.")
        revisar_materiales(
            usuario=bodega,
            numero=numero,
            resultado=ResultadoRevision.FALTANTE,
            fecha_reposicion=timezone.localdate() + timedelta(days=30),
            motivo="La existencia libre de hebillas de fragua no cubre el pedido de evaluación.",
            clave=clave_defensa(caso, "revision"),
        )
        return numero
    revisar_materiales(
        usuario=bodega,
        numero=numero,
        resultado=ResultadoRevision.VISTO_BUENO,
        clave=clave_defensa(caso, "revision"),
    )
    if caso == 3:
        return numero
    aprobar_pedido(usuario=dueno, numero=numero, fecha=evaluacion.fecha_entrega)
    if caso == 4:
        return numero
    if caso == 16:
        cerrar_propuesta(
            usuario=dueno,
            numero=numero,
            motivo="El cliente rechazó la fecha propuesta en el caso de evaluación.",
            estado=EstadoPedido.RECHAZADO,
        )
        return numero
    confirmar_propuesta(usuario=dueno, numero=numero)
    if caso == 5:
        return numero
    orden = generar_orden(
        usuario=perfiles["produccion"],
        numero_pedido=numero,
        maximo=limite_lote(),
        clave=clave_defensa(caso, "orden"),
    )
    if caso == 6:
        return numero

    lotes = list(orden.lotes.order_by("posicion"))
    for lote in lotes:
        for estacion in estaciones:
            for tipo in (TipoAvance.INICIO, TipoAvance.TERMINO):
                registrar_avance(
                    usuario=estacion.responsable,
                    codigo=lote.codigo_qr,
                    estacion_id=estacion.pk,
                    tipo=tipo,
                    cantidad=lote.cantidad,
                    clave=clave_defensa(caso, f"lote/{lote.posicion}/{estacion.orden}/{tipo}"),
                )
    if caso == 7:
        return numero

    for indice, lote in enumerate(lotes):
        diferencia = 2 if caso == 13 and indice == 0 else 0
        recibir_lote(
            usuario=bodega,
            lote_id=lote.pk,
            conformes=lote.cantidad - diferencia,
            diferencia=diferencia,
            motivo_diferencia=MotivoDiferenciaRecepcion.FALTANTE if diferencia else "",
            motivo="Recepción del caso de evaluación",
            clave=clave_defensa(caso, f"recepcion/{lote.posicion}"),
        )
    if caso in (8, 13):
        return numero

    cantidades = {}
    pendiente = 60 if caso == 14 else cantidad
    for lote in lotes:
        if pendiente == 0:
            break
        cantidades[lote.pk] = min(lote.cantidad, pendiente)
        pendiente -= cantidades[lote.pk]
    despacho = registrar_despacho(
        usuario=comercial,
        numero=numero,
        cantidades=cantidades,
        medio=MedioDespacho.RETIRO,
        bultos=len(cantidades),
        guia=f"DEF-{caso:02d}",
        seguimiento="",
        clave=clave_defensa(caso, "despacho"),
    )
    if caso != 9:
        resolver_despacho(
            usuario=comercial,
            numero=numero,
            despacho_id=despacho.pk,
            estado=EstadoDespacho.ENTREGADO,
            motivo="Entrega registrada para la evaluación",
        )
    if caso == 11:
        documento = solicitar_documento(
            perfiles["finanzas"],
            numero,
            despacho_id=despacho.pk,
            clave=clave_defensa(caso, "documento"),
        )
        enviar_documento.run(documento.pk)
        documento.refresh_from_db()
        if documento.estado != EstadoDocumento.EMITIDO:
            raise ValidationError("La factura simulada no llegó a emitirse.")
    return numero
