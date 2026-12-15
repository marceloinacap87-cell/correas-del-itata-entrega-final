"""Dominio Ventas: clientes (HU-07) y pedidos de todos los canales (HU-01)."""

import uuid
from decimal import Decimal
from typing import Any, ClassVar

from django.conf import settings
from django.core.validators import MinValueValidator
from django.db import models

from .rut import normalizar_rut, validar_rut


class TipoCliente(models.TextChoices):
    """Tipo de cliente; define el canal de precios y si rige el pedido mínimo (RN-08)."""

    EMPRESA = "empresa", "Empresa"
    CONSUMIDOR = "consumidor", "Consumidor"


class Categoria(models.TextChoices):
    """Categoría comercial del cliente (A, B o C) [S]."""

    A = "A", "A"
    B = "B", "B"
    C = "C", "C"


class Cliente(models.Model):
    """Empresas y consumidores que compran. Datos tributarios de HU-07."""

    # Campo técnico (D-10): los informes identifican a los clientes como CL-01 a CL-10.
    codigo = models.CharField("código", max_length=10, unique=True, null=True, blank=True)
    rut = models.CharField(
        "RUT", max_length=12, unique=True, null=True, blank=True, validators=[validar_rut]
    )
    razon_social = models.CharField("razón social", max_length=150)
    giro = models.CharField("giro", max_length=150, blank=True, default="")
    direccion = models.CharField("dirección", max_length=200, blank=True, default="")
    ciudad = models.CharField("ciudad", max_length=80, blank=True, default="")
    correo_contacto = models.EmailField(blank=True, default="")
    telefono = models.CharField("teléfono", max_length=30, blank=True, default="")
    tipo = models.CharField("tipo", max_length=20, choices=TipoCliente.choices)
    plazo_pago_dias = models.PositiveIntegerField("plazo de pago (días)", default=0)
    cupo_credito = models.DecimalField(
        "cupo de crédito",
        max_digits=12,
        decimal_places=2,
        default=Decimal("0"),
        validators=[MinValueValidator(Decimal("0"))],
    )
    categoria = models.CharField(
        "categoría", max_length=1, choices=Categoria.choices, blank=True, default=""
    )

    class Meta:
        verbose_name = "cliente"
        verbose_name_plural = "clientes"
        ordering: ClassVar = ["codigo", "razon_social"]

    def __str__(self) -> str:
        return f"{self.codigo} {self.razon_social}" if self.codigo else self.razon_social

    def save(self, *args: Any, **kwargs: Any) -> None:
        self._normalizar()
        super().save(*args, **kwargs)

    def _normalizar(self) -> None:
        """Guarda el RUT sin puntos y con guion, o None si viene vacío (así no choca el único)."""
        self.rut = normalizar_rut(self.rut) if self.rut else None

    def clean_fields(self, exclude: Any = None) -> None:
        # Antes de validar unicidad, para que '76.100.001-k' choque con '76100001-K'.
        self._normalizar()
        super().clean_fields(exclude=exclude)


class Canal(models.TextChoices):
    """Canal por el que llegó el pedido; todos comparten la bandeja y el correlativo."""

    PORTAL = "portal", "Portal"
    TIENDA = "tienda", "Tienda"
    TELEFONO = "telefono", "Teléfono"
    WHATSAPP = "whatsapp", "WhatsApp"
    PRESENCIAL = "presencial", "Presencial"


class OrigenAtencion(models.TextChoices):
    """Cómo se atiende el pedido: fabricación a pedido (MTO) o stock de productos terminados."""

    FABRICACION = "fabricacion", "Fabricación a pedido"
    STOCK_PT = "stock_pt", "Stock de productos terminados"


class EstadoPedido(models.TextChoices):
    """Estados del pedido.

    Flujo normal (01_DISENO.md): pendiente de revisión → evaluado → aprobado (fecha propuesta
    y reserva hecha) → confirmado (el cliente acepta) → en producción → parcialmente
    despachado → despachado → entregado. Antes de despachar se puede cancelar; si el cliente
    rechaza o no responde a tiempo, pasa de aprobado a rechazado. El portal los muestra
    traducidos (portal/estados.py, D-19).
    """

    PENDIENTE_REVISION = "pendiente_revision", "Pendiente de revisión"
    EVALUADO = "evaluado", "Evaluado"
    APROBADO = "aprobado", "Aprobado"
    PENDIENTE_PAGO = "pendiente_pago", "Pendiente de pago"
    CONFIRMADO = "confirmado", "Confirmado"
    EN_PRODUCCION = "en_produccion", "En producción"
    PARCIALMENTE_DESPACHADO = "parcialmente_despachado", "Parcialmente despachado"
    DESPACHADO = "despachado", "Despachado"
    ENTREGADO = "entregado", "Entregado"
    CANCELADO = "cancelado", "Cancelado"
    RECHAZADO = "rechazado", "Rechazado"


class Correlativo(models.Model):
    """Contador con bloqueo de fila para numerar sin huecos ni repeticiones (RN-01)."""

    nombre = models.CharField("nombre", max_length=30, unique=True)
    ultimo = models.PositiveBigIntegerField("último número", default=0)

    class Meta:
        verbose_name = "correlativo"
        verbose_name_plural = "correlativos"

    def __str__(self) -> str:
        return f"{self.nombre}: {self.ultimo}"


class MedioDespacho(models.TextChoices):
    COURIER = "courier", "Courier"
    RUTA_PROPIA = "ruta_propia", "Ruta propia"
    RETIRO = "retiro", "Retiro"


class EstadoDespacho(models.TextChoices):
    EN_TRANSITO = "en_transito", "En tránsito"
    ENTREGADO = "entregado", "Entregado"
    FALLIDO = "fallido", "Entrega fallida"


class ValidacionDespacho(models.TextChoices):
    RECEPCION = "recepcion", "Recepción de bodega"
    STOCK_PT = "stock_pt", "Stock de productos terminados"
    MIGRACION = "migracion", "Migración histórica"


class Despacho(models.Model):
    pedido = models.ForeignKey("ventas.Pedido", on_delete=models.PROTECT, related_name="despachos")
    fecha = models.DateField()
    medio = models.CharField(max_length=30, choices=MedioDespacho.choices)
    bultos = models.PositiveSmallIntegerField()
    guia = models.CharField(max_length=60, blank=True)
    seguimiento = models.CharField(max_length=60, blank=True)
    estado = models.CharField(
        max_length=20, choices=EstadoDespacho.choices, default=EstadoDespacho.EN_TRANSITO
    )
    validacion = models.CharField(  # noqa: DJ001
        max_length=20,
        choices=ValidacionDespacho.choices,
        null=True,
        blank=True,
    )
    clave_operacion = models.UUIDField(unique=True, editable=False)
    creado_por = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    resuelto_en = models.DateTimeField(null=True, blank=True)
    motivo_falla = models.CharField(max_length=200, blank=True)

    class Meta:
        constraints: ClassVar = [
            models.CheckConstraint(
                condition=models.Q(bultos__gt=0), name="despacho_bultos_positivos"
            ),
        ]

    def __str__(self) -> str:
        return f"Despacho {self.pk} del pedido {self.pedido_id}"


class LineaDespacho(models.Model):
    despacho = models.ForeignKey(Despacho, on_delete=models.PROTECT, related_name="lineas")
    lote = models.ForeignKey("produccion.Lote", on_delete=models.PROTECT, null=True, blank=True)
    linea_pedido = models.ForeignKey(
        "ventas.LineaPedido", on_delete=models.PROTECT, null=True, blank=True
    )
    cantidad = models.PositiveIntegerField()

    class Meta:
        constraints: ClassVar = [
            models.CheckConstraint(
                condition=models.Q(cantidad__gt=0), name="linea_despacho_positiva"
            ),
            models.CheckConstraint(
                condition=(
                    models.Q(lote__isnull=False, linea_pedido__isnull=True)
                    | models.Q(lote__isnull=True, linea_pedido__isnull=False)
                ),
                name="linea_despacho_lote_o_linea_pedido",
            ),
            models.UniqueConstraint(
                fields=["despacho", "lote"],
                condition=models.Q(lote__isnull=False),
                name="lote_unico_por_despacho",
            ),
            models.UniqueConstraint(
                fields=["despacho", "linea_pedido"],
                condition=models.Q(linea_pedido__isnull=False),
                name="linea_pedido_unica_por_despacho",
            ),
        ]

    def __str__(self) -> str:
        if self.lote_id:
            return f"Lote {self.lote_id} · {self.cantidad} correas"
        return f"Línea {self.linea_pedido_id} · {self.cantidad} correas"

    @property
    def linea_origen(self) -> "LineaPedido":
        if self.linea_pedido_id is not None and self.linea_pedido is not None:
            return self.linea_pedido
        assert self.lote is not None
        return self.lote.linea_pedido


class ReclamoEntrega(models.Model):
    class Tipo(models.TextChoices):
        DEVOLUCION = "devolucion", "Devolución"
        GARANTIA = "garantia", "Garantía"

    class Resultado(models.TextChoices):
        ACEPTADO = "aceptado", "Aceptado"
        RECHAZADO = "rechazado", "Rechazado"

    linea = models.ForeignKey(LineaDespacho, on_delete=models.PROTECT, related_name="reclamos")
    documento = models.ForeignKey(
        "facturacion.DocumentoTributario", on_delete=models.PROTECT, null=True
    )
    tipo = models.CharField(max_length=15, choices=Tipo.choices)
    cantidad = models.PositiveIntegerField()
    motivo = models.CharField(max_length=200)
    resolucion = models.CharField(max_length=200, blank=True)
    resultado = models.CharField(max_length=15, choices=Resultado.choices, blank=True)
    usuario = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    clave = models.UUIDField(unique=True, editable=False)
    creado_en = models.DateTimeField(auto_now_add=True)
    resuelto_en = models.DateTimeField(null=True)

    def __str__(self) -> str:
        return f"Reclamo {self.pk}"


class EventoCourier(models.Model):
    despacho = models.ForeignKey(Despacho, on_delete=models.PROTECT, related_name="eventos_courier")
    empresa = models.CharField(max_length=80)
    seguimiento = models.CharField(max_length=60)
    estado = models.CharField(max_length=80)
    usuario = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, null=True)
    clave = models.UUIDField(unique=True, editable=False)
    creado_en = models.DateTimeField(auto_now_add=True)

    def __str__(self) -> str:
        return f"{self.empresa} {self.seguimiento}"


class AvisoPedido(models.Model):
    pedido = models.ForeignKey("Pedido", on_delete=models.PROTECT, related_name="avisos")
    usuario = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    destino = models.EmailField()
    asunto = models.CharField(max_length=100)
    texto = models.TextField(max_length=1500)
    clave = models.UUIDField(unique=True, editable=False)
    estado = models.CharField(max_length=15, default="pendiente")
    creado_en = models.DateTimeField(auto_now_add=True)
    enviado_en = models.DateTimeField(null=True)

    def __str__(self) -> str:
        return f"Aviso {self.pk} del pedido {self.pedido_id}"


class SolicitudDatos(models.Model):
    class Tipo(models.TextChoices):
        ACCESO = "acceso", "Acceso"
        RECTIFICACION = "rectificacion", "Rectificación"

    cliente = models.ForeignKey(Cliente, on_delete=models.PROTECT, related_name="solicitudes_datos")
    usuario = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    tipo = models.CharField(max_length=15, choices=Tipo.choices)
    referencia = models.CharField(max_length=120)
    campos = models.CharField(max_length=200, blank=True)
    clave = models.UUIDField(unique=True, editable=False)
    atendida_en = models.DateTimeField(auto_now_add=True)

    def __str__(self) -> str:
        return f"Solicitud de datos {self.pk}"


class PedidoQuerySet(models.QuerySet["Pedido"]):
    """Consultas de pedidos filtradas según quién las pide."""

    def for_user(self, usuario: Any) -> "PedidoQuerySet":
        """Pedidos que se pueden consultar según el rol activo y el cliente."""
        from apps.cuentas.models import ROLES_CLIENTES

        if not getattr(usuario, "is_authenticated", False) or not usuario.is_active:
            return self.none()
        if usuario.has_perm("ventas.consultar_pedidos_internos"):
            return self
        if usuario.rol in ROLES_CLIENTES and usuario.cliente_id:
            return self.filter(cliente_id=usuario.cliente_id)
        return self.none()


class Pedido(models.Model):
    """Solicitud y compromiso con un cliente. Nunca se borra: se cancela o rechaza."""

    numero = models.PositiveBigIntegerField("número", unique=True, editable=False)
    cliente = models.ForeignKey(
        Cliente, verbose_name="cliente", on_delete=models.PROTECT, related_name="pedidos"
    )
    canal = models.CharField("canal", max_length=20, choices=Canal.choices)
    origen_atencion = models.CharField(
        "origen de atención",
        max_length=20,
        choices=OrigenAtencion.choices,
        default=OrigenAtencion.FABRICACION,
        db_index=True,
    )
    estado = models.CharField(
        "estado",
        max_length=30,
        choices=EstadoPedido.choices,
        default=EstadoPedido.PENDIENTE_REVISION,
        db_index=True,
    )
    # prioridad, fecha_sugerida, limitante y vence_propuesta los llenará el motor de promesa
    # (HU-23, I3): la fecha que sugiere el motor, el recurso que la limita y hasta cuándo vale
    # la propuesta al cliente. El cliente nunca ve la fecha sugerida ni el limitante (D-19).
    prioridad = models.IntegerField("prioridad", default=0)
    fecha_solicitada = models.DateField("fecha solicitada", null=True, blank=True)
    fecha_sugerida = models.DateField("fecha sugerida", null=True, blank=True)
    fecha_comprometida = models.DateField("fecha comprometida", null=True, blank=True)
    semana_consumidor = models.DateField(
        "inicio del lote semanal de consumidores", null=True, blank=True, db_index=True
    )
    limitante = models.CharField("limitante", max_length=100, blank=True, default="")
    aprobado_por = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        verbose_name="aprobado por",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="+",
    )
    vence_propuesta = models.DateTimeField("vence la propuesta", null=True, blank=True)
    # Campos técnicos (D-13): idempotencia del registro y trazabilidad.
    clave_operacion = models.UUIDField("clave de operación", unique=True, default=uuid.uuid4)
    creado_por = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        verbose_name="registrado por",
        on_delete=models.PROTECT,
        related_name="+",
        null=True,
        blank=True,
    )
    creado_en = models.DateTimeField("registrado el", auto_now_add=True, db_index=True)

    objects = PedidoQuerySet.as_manager()

    class Meta:
        verbose_name = "pedido"
        verbose_name_plural = "pedidos"
        ordering: ClassVar = ["-numero"]

    def __str__(self) -> str:
        return f"Pedido N° {self.numero}"

    def delete(self, *args: Any, **kwargs: Any) -> tuple[int, dict[str, int]]:
        raise models.ProtectedError("Los pedidos no se borran: se cancelan.", {self})


class LineaPedido(models.Model):
    """Variante, cantidad y precio neto aplicado en un pedido; el precio queda fijo."""

    pedido = models.ForeignKey(
        Pedido, verbose_name="pedido", on_delete=models.PROTECT, related_name="lineas"
    )
    variante = models.ForeignKey(
        "catalogo.Variante", verbose_name="variante", on_delete=models.PROTECT, related_name="+"
    )
    cantidad = models.PositiveIntegerField("cantidad", validators=[MinValueValidator(1)])
    precio_neto = models.DecimalField(
        "precio neto",
        max_digits=12,
        decimal_places=2,
        validators=[MinValueValidator(Decimal("0"))],
    )
    cantidad_entregada = models.PositiveIntegerField("cantidad entregada", default=0)

    class Meta:
        verbose_name = "línea de pedido"
        verbose_name_plural = "líneas de pedido"
        ordering: ClassVar = ["id"]
        constraints: ClassVar = [
            models.CheckConstraint(
                condition=models.Q(cantidad__gte=1), name="linea_cantidad_positiva"
            ),
            models.CheckConstraint(
                condition=models.Q(cantidad_entregada__lte=models.F("cantidad")),
                name="linea_no_entrega_de_mas",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.cantidad} x {self.variante}"

    @property
    def subtotal(self) -> Decimal:
        """Precio neto por cantidad, sin IVA."""
        return self.precio_neto * self.cantidad
