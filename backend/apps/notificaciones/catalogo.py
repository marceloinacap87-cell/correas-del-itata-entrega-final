"""Mensajes por lista positiva. No se publica texto libre de bitácora ni del dispositivo."""

from dataclasses import dataclass

from apps.cuentas.models import Rol

from .models import Prioridad


@dataclass(frozen=True)
class Definicion:
    titulo: str
    texto: str
    area: str
    prioridad: str = Prioridad.INFORMACION
    interna: bool = True
    atencion: bool = False
    rol_destino: Rol | None = None


TIPOS = {
    "factura_periodo": Definicion(
        "Factura por período registrada",
        "Consulta su estado de emisión desde Finanzas.",
        "pagos",
    ),
    "pedido_recibido": Definicion(
        "Solicitud recibida",
        "La solicitud fue registrada. Esto no confirma el pago ni la fecha.",
        "pedidos",
        interna=False,
    ),
    "pedido_revision": Definicion(
        "Pedido por revisar",
        "Revisa la solicitud y su factibilidad antes de confirmar.",
        "pedidos",
        Prioridad.ADVERTENCIA,
        atencion=True,
    ),
    "pedido_confirmado": Definicion(
        "Pedido actualizado",
        "Consulta el estado y los compromisos vigentes de tu pedido.",
        "pedidos",
        interna=False,
    ),
    "pedido_cancelado": Definicion(
        "Pedido cancelado o rechazado",
        "Consulta el detalle de la operación.",
        "pedidos",
        interna=False,
    ),
    "abono_propuesta_rechazada": Definicion(
        "Abono de pedido rechazado por el cliente",
        "Revisa el abono en Cobranza y coordina su devolución con el cliente.",
        "pagos",
        Prioridad.ADVERTENCIA,
        atencion=True,
    ),
    "pago_validado": Definicion(
        "Pago validado",
        "El servidor confirmó el pago. Consulta el estado actual del pedido.",
        "pagos",
        Prioridad.CONFIRMACION,
        interna=False,
    ),
    "pago_rechazado": Definicion(
        "Pago rechazado",
        "El pago no se confirmó. Revisa tu operación antes de intentarlo otra vez.",
        "pagos",
        Prioridad.ADVERTENCIA,
        interna=False,
    ),
    "pago_revision": Definicion(
        "Pago por conciliar",
        "Se requiere revisión del pago desde su servicio de conciliación.",
        "pagos",
        Prioridad.CRITICA,
        atencion=True,
    ),
    "pedido_sin_material": Definicion(
        "Material insuficiente para un pedido",
        "Revisa materiales y abastecimiento. Leer este aviso no elimina el faltante.",
        "materiales",
        Prioridad.CRITICA,
        atencion=True,
    ),
    "material_faltante": Definicion(
        "Material en riesgo",
        "Revisa el faltante, las reservas y las compras previstas.",
        "materiales",
        Prioridad.ADVERTENCIA,
        atencion=True,
    ),
    "material_resuelto": Definicion(
        "Alerta de material cerrada",
        "El control de abastecimiento cerró este episodio.",
        "materiales",
        Prioridad.CONFIRMACION,
    ),
    "material_ingresado": Definicion(
        "Movimiento de material registrado",
        "Consulta el movimiento aplicado y el saldo actual.",
        "inventario",
    ),
    "ajuste_revision": Definicion(
        "Ajuste de inventario por aprobar",
        "Revisa el ajuste desde inventario; este aviso no modifica stock.",
        "inventario",
        Prioridad.ADVERTENCIA,
        atencion=True,
    ),
    "compra_aprobada": Definicion(
        "Compra de materiales aprobada",
        "La compra fue aprobada; aún no significa que el material haya llegado.",
        "compras",
    ),
    "compra_emitida": Definicion(
        "Compra de materiales emitida",
        "Revisa la fecha estimada y la recepción pendiente.",
        "compras",
    ),
    "material_recibido": Definicion(
        "Recepción de materiales registrada",
        "Consulta las cantidades aceptadas y pendientes de la compra.",
        "compras",
        Prioridad.CONFIRMACION,
    ),
    "recepcion_diferencia": Definicion(
        "Recepción con material rechazado",
        "Revisa las diferencias y acuerda su tratamiento con el proveedor.",
        "compras",
        Prioridad.ADVERTENCIA,
        atencion=True,
    ),
    "lote_asignado": Definicion(
        "Trabajo disponible en el taller",
        "Consulta el lote y las estaciones que tienes asignadas.",
        "produccion",
        interna=False,
    ),
    "lote_bloqueado": Definicion(
        "Lote con material pendiente",
        "Faltan materiales de esta orden. Revisa la disponibilidad antes de continuar.",
        "produccion",
        Prioridad.CRITICA,
        interna=False,
        atencion=True,
    ),
    "avance": Definicion(
        "Avance de producción registrado",
        "Consulta el estado actual del lote.",
        "produccion",
        interna=False,
    ),
    "merma": Definicion(
        "Defecto o merma por revisar",
        "Revisa el registro y su efecto sobre materiales y producción.",
        "produccion",
        Prioridad.ADVERTENCIA,
        atencion=True,
        interna=False,
    ),
    "conflicto": Definicion(
        "Registro del taller pendiente de revisión",
        "La sincronización detectó un conflicto. El registro no se declara aplicado.",
        "taller",
        Prioridad.ADVERTENCIA,
        interna=False,
        atencion=True,
    ),
    "despacho": Definicion(
        "Despacho actualizado",
        "Consulta el estado y seguimiento disponibles de tu pedido.",
        "despachos",
        interna=False,
    ),
    "mayorista_revision": Definicion(
        "Cuenta mayorista por revisar",
        "Revisa la solicitud desde la bandeja de cuentas mayoristas.",
        "cuentas",
        Prioridad.ADVERTENCIA,
        atencion=True,
    ),
    "mayorista_resultado": Definicion(
        "Solicitud mayorista actualizada",
        "Consulta la decisión sobre tu solicitud.",
        "cuentas",
        interna=False,
    ),
    # Traspasos validados entre secciones (HU-108, I16).
    "materiales_por_revisar": Definicion(
        "Pedido evaluado espera visto bueno de bodega",
        "Revisa la disponibilidad de materiales y confirma si alcanza o informa el faltante.",
        "materiales",
        Prioridad.ADVERTENCIA,
        atencion=True,
        rol_destino=Rol.JEFE_BODEGA,
    ),
    "faltante_informado": Definicion(
        "Bodega informó faltante de materiales",
        "Revisa el detalle del faltante y la propuesta de compra antes de aprobar el pedido.",
        "pedidos",
        Prioridad.ADVERTENCIA,
        atencion=True,
    ),
    "orden_por_generar": Definicion(
        "Pedido confirmado listo para orden de trabajo",
        "Revisa la reserva completa y genera la orden de producción para el taller.",
        "produccion",
        Prioridad.ADVERTENCIA,
        atencion=True,
        rol_destino=Rol.JEFE_PRODUCCION,
    ),
    "lote_por_recibir": Definicion(
        "Lote terminado espera recepción en bodega",
        "Cuenta y registra las correas conformes del lote antes del despacho.",
        "inventario",
        Prioridad.ADVERTENCIA,
        atencion=True,
        rol_destino=Rol.JEFE_BODEGA,
    ),
    "lote_recibido": Definicion(
        "Lote recibido conforme en bodega",
        "El lote quedó disponible para programar y registrar su despacho.",
        "despachos",
        Prioridad.CONFIRMACION,
        atencion=True,
        rol_destino=Rol.JEFE_COMERCIAL,
    ),
    "despacho_por_facturar": Definicion(
        "Despacho entregado listo para facturar",
        "La entrega fue confirmada; revisa sus validaciones para emitir el documento tributario.",
        "pagos",
        Prioridad.ADVERTENCIA,
        atencion=True,
        rol_destino=Rol.FINANZAS,
    ),
}
