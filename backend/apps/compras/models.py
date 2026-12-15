"""Historial de demanda y condiciones de abastecimiento."""

from decimal import Decimal
from typing import ClassVar

from django.conf import settings
from django.db import models
from django.utils import timezone


class DemandaHistorica(models.Model):
    """Correas vendidas en un mes. Base de la proyección de demanda (HU-19, CU-10).

    Entidad técnica (D-23): el modelo lógico tiene `Proyeccion`, pero no el historial del que
    se calcula. Se carga desde una planilla (HU-13) y se registra un mes por fila.
    """

    periodo = models.DateField("mes", unique=True, help_text="Primer día del mes.")
    correas = models.PositiveIntegerField("correas vendidas")
    cargado_por = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        verbose_name="cargado por",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="+",
    )
    cargado_en = models.DateTimeField("cargado el", default=timezone.now)

    class Meta:
        verbose_name = "demanda histórica"
        verbose_name_plural = "demanda histórica"
        ordering: ClassVar = ["periodo"]
        constraints: ClassVar = [
            # El mes se guarda siempre como su primer día: así no hay dos filas por mes.
            models.CheckConstraint(
                condition=models.Q(periodo__day=1), name="demanda_periodo_primer_dia"
            ),
        ]

    def __str__(self) -> str:
        return f"{self.periodo:%Y-%m}: {self.correas} correas"


class Proveedor(models.Model):
    nombre = models.CharField(max_length=150, unique=True)
    rut = models.CharField(max_length=12, unique=True, null=True, blank=True)
    condicion_pago = models.CharField(max_length=50)
    cupo_credito = models.DecimalField(max_digits=12, decimal_places=2, null=True, blank=True)
    deuda_vigente = models.DecimalField(max_digits=12, decimal_places=2, null=True, blank=True)

    class Meta:
        verbose_name_plural = "proveedores"
        constraints: ClassVar = [
            models.CheckConstraint(
                condition=models.Q(cupo_credito__gte=0) | models.Q(cupo_credito__isnull=True),
                name="proveedor_cupo_no_negativo",
            ),
            models.CheckConstraint(
                condition=models.Q(deuda_vigente__gte=0) | models.Q(deuda_vigente__isnull=True),
                name="proveedor_deuda_no_negativa",
            ),
        ]

    def __str__(self) -> str:
        return self.nombre


class ProveedorMaterial(models.Model):
    proveedor = models.ForeignKey(Proveedor, on_delete=models.PROTECT)
    material = models.ForeignKey("catalogo.Material", on_delete=models.PROTECT)
    plazo_dias = models.PositiveSmallIntegerField()
    plazo_peak_dias = models.PositiveSmallIntegerField()
    lote_minimo = models.DecimalField(max_digits=12, decimal_places=2)
    precio_neto = models.DecimalField(max_digits=12, decimal_places=2)
    es_respaldo = models.BooleanField(default=False)

    class Meta:
        verbose_name_plural = "condiciones de proveedores"
        constraints: ClassVar = [
            models.UniqueConstraint(
                fields=["proveedor", "material"], name="proveedor_material_unico"
            ),
            models.CheckConstraint(
                condition=models.Q(lote_minimo__gt=0, precio_neto__gt=0),
                name="proveedor_material_lote_precio_positivos",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.proveedor} · {self.material}"


class EstadoCompra(models.TextChoices):
    APROBADA = "aprobada", "Aprobada"
    EMITIDA = "emitida", "Emitida"
    PARCIAL = "parcial", "Recepción parcial"
    RECIBIDA = "recibida", "Recibida"


class FacturaProveedor(models.Model):
    orden = models.ForeignKey("OrdenCompra", on_delete=models.PROTECT, related_name="facturas")
    proveedor = models.ForeignKey(Proveedor, on_delete=models.PROTECT)
    folio = models.PositiveBigIntegerField()
    fecha = models.DateField()
    vence = models.DateField()
    neto = models.DecimalField(max_digits=12, decimal_places=2)
    clave = models.UUIDField(unique=True, editable=False)
    usuario = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)

    class Meta:
        constraints: ClassVar = [
            models.UniqueConstraint(
                fields=["proveedor", "folio"], name="factura_folio_por_proveedor"
            ),
            models.CheckConstraint(
                condition=models.Q(neto__gt=0, vence__gte=models.F("fecha")),
                name="factura_proveedor_montos_y_fechas",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.proveedor} · factura {self.folio}"


class PagoProveedor(models.Model):
    factura = models.ForeignKey(FacturaProveedor, on_delete=models.PROTECT, related_name="pagos")
    monto_neto = models.DecimalField(max_digits=12, decimal_places=2)
    referencia = models.CharField(max_length=80)
    clave = models.UUIDField(unique=True, editable=False)
    usuario = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    creado_en = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints: ClassVar = [
            models.CheckConstraint(
                condition=models.Q(monto_neto__gt=0), name="pago_proveedor_neto_positivo"
            ),
        ]

    def __str__(self) -> str:
        return f"Pago a proveedor {self.pk}"


class OrdenCompra(models.Model):
    proveedor = models.ForeignKey(Proveedor, on_delete=models.PROTECT)
    aprobado_por = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    estado = models.CharField(
        max_length=20, choices=EstadoCompra.choices, default=EstadoCompra.APROBADA
    )
    fecha_estimada = models.DateField()
    clave_operacion = models.UUIDField(unique=True, editable=False)
    creada_en = models.DateTimeField(auto_now_add=True)

    def __str__(self) -> str:
        return f"Orden de compra N° {self.pk}"


class LineaCompra(models.Model):
    orden = models.ForeignKey(OrdenCompra, on_delete=models.PROTECT, related_name="lineas")
    material = models.ForeignKey("catalogo.Material", on_delete=models.PROTECT)
    cantidad = models.DecimalField(max_digits=12, decimal_places=2)
    recibida = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    precio_neto = models.DecimalField(max_digits=12, decimal_places=2)

    class Meta:
        constraints: ClassVar = [
            models.CheckConstraint(
                condition=models.Q(
                    cantidad__gt=0, recibida__gte=0, recibida__lte=models.F("cantidad")
                ),
                name="linea_compra_cantidades_validas",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.orden} · {self.material}"

    @property
    def pendiente(self) -> Decimal:
        return self.cantidad - self.recibida


class RecepcionCompra(models.Model):
    linea = models.ForeignKey(LineaCompra, on_delete=models.PROTECT, related_name="recepciones")
    usuario = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    aceptada = models.DecimalField(max_digits=12, decimal_places=2)
    rechazada = models.DecimalField(max_digits=12, decimal_places=2)
    motivo = models.CharField(max_length=200, blank=True)
    clave_operacion = models.UUIDField(unique=True, editable=False)
    creada_en = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints: ClassVar = [
            models.CheckConstraint(
                condition=(
                    models.Q(aceptada__gte=0, rechazada__gte=0)
                    & (models.Q(aceptada__gt=0) | models.Q(rechazada__gt=0))
                ),
                name="recepcion_compra_cantidades_validas",
            ),
        ]

    def __str__(self) -> str:
        return f"Recepción {self.pk} de {self.linea.orden}"


class MezclaColores(models.Model):
    """Participación porcentual que el dueño confirma para las alertas operativas."""

    negro = models.PositiveSmallIntegerField()
    cafe = models.PositiveSmallIntegerField()
    miel = models.PositiveSmallIntegerField()

    class Meta:
        constraints: ClassVar = [
            models.CheckConstraint(condition=models.Q(pk=1), name="mezcla_colores_fila_unica"),
            models.CheckConstraint(
                condition=models.Q(negro=100 - models.F("cafe") - models.F("miel")),
                name="mezcla_colores_suma_cien",
            ),
        ]

    def __str__(self) -> str:
        return f"Negro {self.negro} %, café {self.cafe} %, miel {self.miel} %"


class AlertaAbastecimiento(models.Model):
    material = models.ForeignKey("catalogo.Material", on_delete=models.PROTECT)
    punto_reorden = models.DecimalField(max_digits=16, decimal_places=2)
    fecha_quiebre = models.DateField(null=True)
    creada_en = models.DateTimeField(auto_now_add=True)
    cerrada_en = models.DateTimeField(null=True)

    class Meta:
        constraints: ClassVar = [
            models.UniqueConstraint(
                fields=["material"],
                condition=models.Q(cerrada_en__isnull=True),
                name="alerta_abierta_por_material",
            ),
        ]

    def __str__(self) -> str:
        return f"Alerta de {self.material}"


class EvaluacionAbastecimiento(models.Model):
    """Fotografía explicable, sin cambiar stock ni aprobar compras."""

    clave = models.UUIDField(unique=True, editable=False)
    usuario = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    creada_en = models.DateTimeField(auto_now_add=True)
    huella = models.CharField(max_length=64)
    datos = models.JSONField()

    def __str__(self) -> str:
        return f"Evaluación de materiales {self.pk}"


class AplicacionAbastecimiento(models.Model):
    evaluacion = models.ForeignKey(
        EvaluacionAbastecimiento, on_delete=models.PROTECT, related_name="aplicaciones"
    )
    material = models.ForeignKey("catalogo.Material", on_delete=models.PROTECT)
    oferta = models.ForeignKey(ProveedorMaterial, on_delete=models.PROTECT)
    orden = models.OneToOneField(OrdenCompra, on_delete=models.PROTECT)
    usuario = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    motivo = models.CharField(max_length=200)
    creada_en = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints: ClassVar = [
            models.UniqueConstraint(
                fields=["evaluacion", "material"], name="aplicacion_evaluacion_material_unica"
            )
        ]

    def __str__(self) -> str:
        return f"Evaluación {self.evaluacion_id} · OC {self.orden_id}"
