"""Abonos y pagos vinculados a pedidos."""

from typing import Any, ClassVar
from uuid import uuid4

from django.db import models, router, transaction


class MedioPago(models.TextChoices):
    TRANSFERENCIA = "transferencia", "Transferencia"
    WEBPAY = "webpay", "Webpay"
    FLOW = "flow", "Flow"
    OTRO = "otro", "Otro"


class EstadoPago(models.TextChoices):
    PENDIENTE = "pendiente", "Pendiente"
    AUTORIZADO = "autorizado", "Autorizado"
    RECHAZADO = "rechazado", "Rechazado"


class Pago(models.Model):
    pedido = models.ForeignKey("ventas.Pedido", on_delete=models.PROTECT, related_name="pagos")
    medio = models.CharField(max_length=20, choices=MedioPago.choices)
    monto = models.DecimalField(max_digits=12, decimal_places=2)
    token = models.CharField(max_length=120, unique=True, null=True, blank=True)
    estado = models.CharField(
        max_length=20, choices=EstadoPago.choices, default=EstadoPago.PENDIENTE
    )
    pagado_en = models.DateTimeField(null=True, blank=True)
    clave_registro = models.UUIDField(unique=True, null=True, editable=False)
    referencia = models.CharField(max_length=80, blank=True)

    class Meta:
        constraints: ClassVar = [
            models.CheckConstraint(condition=models.Q(monto__gt=0), name="pago_monto_positivo")
        ]

    def __str__(self) -> str:
        return f"Pago {self.pk} del pedido {self.pedido_id}"


class TipoDocumento(models.IntegerChoices):
    FACTURA = 33, "Factura"
    BOLETA = 39, "Boleta"
    GUIA = 52, "Guía de despacho"
    DEBITO = 56, "Nota de débito"
    CREDITO = 61, "Nota de crédito"


class EstadoDocumento(models.TextChoices):
    PENDIENTE = "pendiente", "En cola"
    EMITIDO = "emitido", "Emitido"
    RECHAZADO = "rechazado", "Rechazado"
    CONCILIAR = "conciliar", "Requiere conciliación"


class DocumentoTributario(models.Model):
    despacho = models.ForeignKey(
        "ventas.Despacho",
        on_delete=models.PROTECT,
        related_name="documentos",
        null=True,
        blank=True,
    )
    periodo = models.DateField(null=True, blank=True)
    cliente = models.ForeignKey(
        "ventas.Cliente",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="facturas_por_periodo",
    )
    original = models.ForeignKey("self", on_delete=models.PROTECT, null=True, related_name="notas")
    tipo = models.PositiveSmallIntegerField(choices=TipoDocumento.choices)
    estado = models.CharField(
        max_length=15, choices=EstadoDocumento.choices, default=EstadoDocumento.PENDIENTE
    )
    clave = models.UUIDField(default=uuid4, unique=True, editable=False)
    clave_envio = models.UUIDField(default=uuid4, unique=True, editable=False)
    folio = models.PositiveBigIntegerField(null=True)
    token_proveedor = models.CharField(max_length=250, blank=True)
    neto = models.PositiveBigIntegerField()
    iva = models.PositiveBigIntegerField()
    total = models.PositiveBigIntegerField()
    motivo = models.CharField(max_length=90, blank=True)
    detalle = models.JSONField()
    ambiente = models.CharField(max_length=15)
    error = models.CharField(max_length=300, blank=True)
    creado_en = models.DateTimeField(auto_now_add=True)
    fecha_emision = models.DateField()
    primer_envio = models.DateTimeField(null=True)
    siguiente_envio = models.DateTimeField(db_index=True)
    intentos = models.PositiveSmallIntegerField(default=0)

    class Meta:
        constraints: ClassVar = [
            models.UniqueConstraint(
                fields=["despacho"],
                condition=models.Q(original__isnull=True, tipo__in=[33, 39]),
                name="documento_base_unico_por_despacho",
            ),
            models.UniqueConstraint(
                fields=["despacho"],
                condition=models.Q(tipo=52),
                name="guia_unica_por_despacho",
            ),
            models.UniqueConstraint(
                fields=["ambiente", "tipo", "folio"], name="folio_unico_por_tipo_ambiente"
            ),
            models.CheckConstraint(
                condition=models.Q(periodo__isnull=True, despacho__isnull=False)
                | models.Q(
                    periodo__isnull=False,
                    periodo__day=1,
                    despacho__isnull=True,
                    cliente__isnull=False,
                    tipo=TipoDocumento.FACTURA,
                    original__isnull=True,
                ),
                name="dte_despacho_o_periodo_valido",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.get_tipo_display()} {self.folio or 'pendiente'}"

    def save(self, *args: Any, **kwargs: Any) -> None:
        if not (
            self._state.adding
            and self.despacho_id
            and self.original_id is None
            and self.tipo in (TipoDocumento.FACTURA, TipoDocumento.BOLETA)
        ):
            super().save(*args, **kwargs)
            return
        alias = kwargs.get("using") or router.db_for_write(type(self), instance=self)
        with transaction.atomic(using=alias):
            super().save(*args, **kwargs)
            DocumentoDespacho.objects.using(alias).create(
                documento=self, despacho_id=self.despacho_id, es_base=True
            )


class DocumentoDespacho(models.Model):
    """Asocia un documento a los despachos que cubre."""

    documento = models.ForeignKey(
        DocumentoTributario, on_delete=models.PROTECT, related_name="despachos_facturados"
    )
    despacho = models.ForeignKey(
        "ventas.Despacho", on_delete=models.PROTECT, related_name="vinculos_documentales"
    )
    es_base = models.BooleanField()

    class Meta:
        constraints: ClassVar = [
            models.UniqueConstraint(
                fields=["documento", "despacho"], name="vinculo_documento_despacho_unico"
            ),
            models.UniqueConstraint(
                fields=["despacho"],
                condition=models.Q(es_base=True),
                name="despacho_base_facturado_una_vez",
            ),
        ]

    def __str__(self) -> str:
        return f"Documento {self.documento_id} · despacho {self.despacho_id}"
