"""Modelo analítico (estrella) y registro de cargas del BI integrado (HU-101, T15.1)."""

from decimal import Decimal
from typing import ClassVar
from uuid import uuid4

from django.conf import settings
from django.db import models


class OrigenDato(models.TextChoices):
    REAL = "real", "Real"
    SINTETICO = "sintetico", "Sintético"
    HISTORICO = "historico", "Histórico"


class CodigoAreaBI(models.TextChoices):
    GENERAL = "general", "General"
    COMERCIAL = "comercial", "Comercial"
    PRODUCCION = "produccion", "Producción"
    BODEGA = "bodega", "Bodega"
    FINANZAS = "finanzas", "Finanzas"


class DimFecha(models.Model):
    fecha = models.DateField(primary_key=True)
    ano = models.PositiveSmallIntegerField(db_index=True)
    mes = models.PositiveSmallIntegerField(db_index=True)
    trimestre = models.PositiveSmallIntegerField()
    indice_estacional = models.DecimalField(max_digits=5, decimal_places=2, default=Decimal("1.00"))

    class Meta:
        ordering: ClassVar = ["fecha"]

    def __str__(self) -> str:
        return self.fecha.isoformat()


class DimCliente(models.Model):
    cliente_id = models.BigIntegerField(primary_key=True)
    codigo = models.CharField(max_length=15, blank=True, default="")
    razon_social = models.CharField(max_length=150)
    categoria = models.CharField(max_length=10, blank=True, default="")
    canal = models.CharField(max_length=20, blank=True, default="")
    region = models.CharField(max_length=80, blank=True, default="")

    class Meta:
        ordering: ClassVar = ["razon_social"]

    def __str__(self) -> str:
        return f"{self.codigo} {self.razon_social}".strip()


class DimProducto(models.Model):
    variante_id = models.BigIntegerField(primary_key=True)
    producto_id = models.BigIntegerField(db_index=True)
    codigo = models.CharField(max_length=20)
    nombre = models.CharField(max_length=120)
    linea = models.CharField(max_length=60, blank=True, default="")
    color = models.CharField(max_length=30, blank=True, default="")
    largo_cm = models.PositiveSmallIntegerField(default=0)

    class Meta:
        ordering: ClassVar = ["codigo", "color", "largo_cm"]

    def __str__(self) -> str:
        return f"{self.codigo} {self.color} {self.largo_cm} cm".strip()


class DimMaterial(models.Model):
    material_id = models.BigIntegerField(primary_key=True)
    codigo = models.CharField(max_length=20)
    nombre = models.CharField(max_length=120)
    tipo = models.CharField(max_length=30)
    unidad = models.CharField(max_length=20)

    class Meta:
        ordering: ClassVar = ["codigo"]

    def __str__(self) -> str:
        return f"{self.codigo} · {self.nombre}"


class DimEstacion(models.Model):
    estacion_id = models.BigIntegerField(primary_key=True)
    nombre = models.CharField(max_length=80)
    orden = models.PositiveSmallIntegerField(default=0)

    class Meta:
        ordering: ClassVar = ["orden", "estacion_id"]

    def __str__(self) -> str:
        return self.nombre


class DimArea(models.Model):
    codigo = models.CharField(max_length=20, primary_key=True, choices=CodigoAreaBI.choices)
    nombre = models.CharField(max_length=60)

    class Meta:
        ordering: ClassVar = ["codigo"]

    def __str__(self) -> str:
        return self.nombre


class HechoVenta(models.Model):
    fecha = models.ForeignKey(DimFecha, on_delete=models.PROTECT, related_name="ventas")
    cliente = models.ForeignKey(DimCliente, on_delete=models.PROTECT, related_name="ventas")
    producto = models.ForeignKey(DimProducto, on_delete=models.PROTECT, related_name="ventas")
    pedido_id = models.BigIntegerField(db_index=True)
    linea_id = models.BigIntegerField(unique=True)
    canal = models.CharField(max_length=20)
    estado_pedido = models.CharField(max_length=30)
    unidades = models.PositiveIntegerField()
    neto = models.DecimalField(max_digits=14, decimal_places=2)
    origen = models.CharField(max_length=15, choices=OrigenDato.choices, default=OrigenDato.REAL)

    class Meta:
        indexes: ClassVar = [models.Index(fields=["fecha", "origen"])]

    def __str__(self) -> str:
        return f"Venta línea {self.linea_id} ({self.fecha_id})"


class HechoDespacho(models.Model):
    fecha = models.ForeignKey(DimFecha, on_delete=models.PROTECT, related_name="despachos")
    cliente = models.ForeignKey(DimCliente, on_delete=models.PROTECT, related_name="despachos")
    despacho_id = models.BigIntegerField(unique=True)
    pedido_id = models.BigIntegerField(db_index=True)
    unidades_enviadas = models.PositiveIntegerField(default=0)
    unidades_recibidas_bodega = models.PositiveIntegerField(default=0)
    validacion_bodega = models.CharField(max_length=20, blank=True, default="")
    a_tiempo = models.BooleanField(default=False)
    completo = models.BooleanField(default=False)
    otif = models.BooleanField(default=False)
    atraso_dias = models.IntegerField(default=0)
    horas_flujo = models.DecimalField(max_digits=8, decimal_places=2, default=Decimal("0"))
    origen = models.CharField(max_length=15, choices=OrigenDato.choices, default=OrigenDato.REAL)

    class Meta:
        indexes: ClassVar = [models.Index(fields=["fecha", "origen"])]

    def __str__(self) -> str:
        return f"Despacho {self.despacho_id} ({self.fecha_id})"


class HechoDocumento(models.Model):
    fecha = models.ForeignKey(DimFecha, on_delete=models.PROTECT, related_name="documentos")
    cliente = models.ForeignKey(DimCliente, on_delete=models.PROTECT, related_name="documentos")
    documento_id = models.BigIntegerField(unique=True)
    tipo = models.PositiveSmallIntegerField()
    signo = models.SmallIntegerField(default=1)
    neto = models.BigIntegerField()
    iva = models.BigIntegerField()
    total = models.BigIntegerField()
    origen = models.CharField(max_length=15, choices=OrigenDato.choices, default=OrigenDato.REAL)

    class Meta:
        indexes: ClassVar = [models.Index(fields=["fecha", "tipo", "origen"])]

    def __str__(self) -> str:
        return f"Documento {self.documento_id} ({self.fecha_id})"


class HechoPago(models.Model):
    fecha = models.ForeignKey(DimFecha, on_delete=models.PROTECT, related_name="pagos")
    cliente = models.ForeignKey(DimCliente, on_delete=models.PROTECT, related_name="pagos")
    pago_id = models.BigIntegerField(unique=True)
    pedido_id = models.BigIntegerField(db_index=True)
    medio = models.CharField(max_length=20)
    monto = models.BigIntegerField()
    dias_cobro = models.IntegerField(default=0)
    origen = models.CharField(max_length=15, choices=OrigenDato.choices, default=OrigenDato.REAL)

    class Meta:
        indexes: ClassVar = [models.Index(fields=["fecha", "origen"])]

    def __str__(self) -> str:
        return f"Pago {self.pago_id} ({self.fecha_id})"


class HechoInventario(models.Model):
    fecha = models.ForeignKey(DimFecha, on_delete=models.PROTECT, related_name="inventarios")
    material = models.ForeignKey(DimMaterial, on_delete=models.PROTECT, related_name="inventarios")
    fisico = models.DecimalField(max_digits=12, decimal_places=2)
    reservado = models.DecimalField(max_digits=12, decimal_places=2)
    disponible = models.DecimalField(max_digits=12, decimal_places=2)
    origen = models.CharField(max_length=15, choices=OrigenDato.choices, default=OrigenDato.REAL)

    class Meta:
        constraints: ClassVar = [
            models.UniqueConstraint(
                fields=["fecha", "material"], name="bi_inventario_fecha_material_unico"
            )
        ]

    def __str__(self) -> str:
        return f"Inventario {self.material_id} ({self.fecha_id})"


class HechoConsumo(models.Model):
    fecha = models.ForeignKey(DimFecha, on_delete=models.PROTECT, related_name="consumos")
    material = models.ForeignKey(DimMaterial, on_delete=models.PROTECT, related_name="consumos")
    movimiento_id = models.BigIntegerField(unique=True)
    pedido_id = models.BigIntegerField(null=True, blank=True, db_index=True)
    cantidad = models.DecimalField(max_digits=12, decimal_places=2)
    es_merma = models.BooleanField(default=False)
    origen = models.CharField(max_length=15, choices=OrigenDato.choices, default=OrigenDato.REAL)

    def __str__(self) -> str:
        return f"Consumo {self.movimiento_id} ({self.fecha_id})"


class HechoCompra(models.Model):
    fecha = models.ForeignKey(DimFecha, on_delete=models.PROTECT, related_name="compras")
    material = models.ForeignKey(DimMaterial, on_delete=models.PROTECT, related_name="compras")
    recepcion_id = models.BigIntegerField(unique=True)
    orden_id = models.BigIntegerField(db_index=True)
    proveedor_nombre = models.CharField(max_length=150)
    cantidad_aceptada = models.DecimalField(max_digits=12, decimal_places=2)
    cantidad_rechazada = models.DecimalField(max_digits=12, decimal_places=2, default=Decimal("0"))
    plazo_comprometido_dias = models.IntegerField(default=0)
    plazo_real_dias = models.IntegerField(default=0)
    origen = models.CharField(max_length=15, choices=OrigenDato.choices, default=OrigenDato.REAL)

    def __str__(self) -> str:
        return f"Compra {self.recepcion_id} ({self.fecha_id})"


class HechoProduccion(models.Model):
    fecha = models.ForeignKey(DimFecha, on_delete=models.PROTECT, related_name="producciones")
    estacion = models.ForeignKey(
        DimEstacion, on_delete=models.PROTECT, null=True, blank=True, related_name="producciones"
    )
    producto = models.ForeignKey(DimProducto, on_delete=models.PROTECT, related_name="producciones")
    lote_id = models.BigIntegerField(db_index=True)
    unidades_plan = models.PositiveIntegerField(default=0)
    unidades_terminadas = models.PositiveIntegerField(default=0)
    unidades_recibidas_bodega = models.PositiveIntegerField(default=0)
    unidades_diferencia_bodega = models.IntegerField(default=0)
    minutos_estandar = models.DecimalField(max_digits=10, decimal_places=2, default=Decimal("0"))
    minutos_reales = models.DecimalField(max_digits=10, decimal_places=2, default=Decimal("0"))
    eficiencia_pct = models.DecimalField(max_digits=7, decimal_places=2, null=True, blank=True)
    horas_etapa = models.DecimalField(max_digits=8, decimal_places=2, null=True, blank=True)
    origen = models.CharField(max_length=15, choices=OrigenDato.choices, default=OrigenDato.REAL)

    class Meta:
        indexes: ClassVar = [models.Index(fields=["fecha", "lote_id"])]

    def __str__(self) -> str:
        return f"Producción lote {self.lote_id} ({self.fecha_id})"


class EstadoCargaBI(models.TextChoices):
    EN_CURSO = "en_curso", "En curso"
    COMPLETADA = "completada", "Completada"
    FALLIDA = "fallida", "Fallida"


class CargaBI(models.Model):
    version = models.PositiveIntegerField(default=1)
    clave = models.UUIDField(unique=True, default=uuid4, editable=False)
    desde = models.DateField()
    hasta = models.DateField()
    iniciada_en = models.DateTimeField(auto_now_add=True)
    finalizada_en = models.DateTimeField(null=True, blank=True)
    estado = models.CharField(
        max_length=20, choices=EstadoCargaBI.choices, default=EstadoCargaBI.EN_CURSO
    )
    filas_por_hecho = models.JSONField(default=dict)
    huella = models.CharField(max_length=64, blank=True, default="")
    ejecutada_por = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="+",
    )

    class Meta:
        ordering: ClassVar = ["-iniciada_en", "-pk"]

    def __str__(self) -> str:
        return f"Carga BI v{self.version} ({self.desde} a {self.hasta})"
