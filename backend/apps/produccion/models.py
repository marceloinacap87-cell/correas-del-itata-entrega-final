"""Órdenes de fabricación y lotes trazables."""

from typing import ClassVar
from uuid import uuid4

from django.conf import settings
from django.db import models

from apps.cuentas.models import Rol


class EstadoProduccion(models.TextChoices):
    PENDIENTE = "pendiente", "Pendiente"
    EN_CURSO = "en_curso", "En curso"
    TERMINADO = "terminado", "Terminado"


class Retazo(models.Model):
    lote = models.ForeignKey("Lote", on_delete=models.PROTECT, related_name="retazos")
    usuario = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    cantidad = models.DecimalField(max_digits=10, decimal_places=2)
    destino = models.CharField(max_length=120)
    clave = models.UUIDField(unique=True, editable=False)
    creado_en = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints: ClassVar = [
            models.CheckConstraint(
                condition=models.Q(cantidad__gt=0), name="retazo_cantidad_positiva"
            ),
        ]

    def __str__(self) -> str:
        return f"Retazo {self.pk} del lote {self.lote_id}"


class OrdenTrabajo(models.Model):
    numero = models.PositiveBigIntegerField(unique=True, editable=False)
    pedido = models.OneToOneField(
        "ventas.Pedido", on_delete=models.PROTECT, related_name="orden_trabajo"
    )
    estado = models.CharField(
        max_length=20, choices=EstadoProduccion.choices, default=EstadoProduccion.PENDIENTE
    )
    clave_operacion = models.UUIDField(unique=True, editable=False)
    estacion_corte = models.ForeignKey(
        "planificacion.Estacion", on_delete=models.PROTECT, null=True, blank=True
    )
    creada_por = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    creada_en = models.DateTimeField(auto_now_add=True)

    def __str__(self) -> str:
        return f"Orden de trabajo N° {self.numero}"


class Lote(models.Model):
    orden = models.ForeignKey(OrdenTrabajo, on_delete=models.PROTECT, related_name="lotes")
    linea_pedido = models.ForeignKey("ventas.LineaPedido", on_delete=models.PROTECT)
    posicion = models.PositiveIntegerField()
    codigo_qr = models.UUIDField(default=uuid4, unique=True, editable=False)
    cantidad = models.PositiveIntegerField()
    estado = models.CharField(
        max_length=20, choices=EstadoProduccion.choices, default=EstadoProduccion.PENDIENTE
    )

    class Meta:
        ordering: ClassVar = ["posicion"]
        constraints: ClassVar = [
            models.UniqueConstraint(fields=["orden", "posicion"], name="posicion_unica_lote"),
            models.CheckConstraint(
                condition=models.Q(cantidad__gt=0), name="lote_cantidad_positiva"
            ),
        ]

    def __str__(self) -> str:
        return f"OT {self.orden.numero} · Lote {self.posicion}"


class TipoAvance(models.TextChoices):
    INICIO = "inicio", "Inicio"
    TERMINO = "termino", "Término"


class RegistroAvance(models.Model):
    lote = models.ForeignKey(Lote, on_delete=models.PROTECT, related_name="avances")
    estacion = models.ForeignKey("planificacion.Estacion", on_delete=models.PROTECT)
    usuario = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    clave_cliente = models.UUIDField(unique=True, editable=False)
    tipo = models.CharField(max_length=10, choices=TipoAvance.choices)
    cantidad = models.PositiveIntegerField()
    ocurrido_en = models.DateTimeField()
    recibido_en = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints: ClassVar = [
            models.CheckConstraint(
                condition=models.Q(cantidad__gt=0), name="avance_cantidad_positiva"
            ),
        ]

    def __str__(self) -> str:
        return f"{self.get_tipo_display()} · lote {self.lote_id} · estación {self.estacion_id}"


class ResolucionDefecto(models.TextChoices):
    REPARAR = "reparar", "Reparar"
    DESCARTAR = "descartar", "Descartar"


class Defecto(models.Model):
    lote = models.ForeignKey(Lote, on_delete=models.PROTECT, related_name="defectos")
    estacion = models.ForeignKey("planificacion.Estacion", on_delete=models.PROTECT)
    usuario = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    clave_cliente = models.UUIDField(unique=True, editable=False)
    causa = models.CharField(max_length=50)
    cantidad = models.PositiveIntegerField()
    resolucion = models.CharField(max_length=20, choices=ResolucionDefecto.choices)
    movimiento = models.OneToOneField(
        "inventario.MovimientoInventario", on_delete=models.PROTECT, null=True, blank=True
    )
    ocurrido_en = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints: ClassVar = [
            models.CheckConstraint(
                condition=models.Q(cantidad__gt=0), name="defecto_cantidad_positiva"
            ),
        ]

    def __str__(self) -> str:
        return f"Defecto {self.pk} · lote {self.lote_id}"


class PlanCorte(models.Model):
    orden = models.ForeignKey(OrdenTrabajo, on_delete=models.PROTECT, related_name="planes_corte")
    parametros = models.JSONField()
    pieles_estimadas = models.DecimalField(max_digits=12, decimal_places=2)
    retazo_pct = models.DecimalField(max_digits=5, decimal_places=2)
    clave_operacion = models.UUIDField(unique=True, editable=False)
    publicado_por = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    publicado_en = models.DateTimeField(auto_now_add=True)

    def __str__(self) -> str:
        return f"Plan de corte {self.pk} · OT {self.orden_id}"


class GrupoPlanCorte(models.Model):
    plan = models.ForeignKey(PlanCorte, on_delete=models.PROTECT, related_name="grupos")
    ancho_cm = models.PositiveSmallIntegerField()
    color = models.CharField(max_length=20)
    correas = models.PositiveIntegerField()
    pieles_base = models.PositiveIntegerField()
    pieles_estimadas = models.DecimalField(max_digits=12, decimal_places=2)
    correas_por_piel = models.DecimalField(max_digits=8, decimal_places=2)
    retazo_pct = models.DecimalField(max_digits=5, decimal_places=2)

    class Meta:
        ordering: ClassVar = ["ancho_cm", "color"]

    def __str__(self) -> str:
        return f"Corte de {self.ancho_cm} cm · {self.color}"


class ColumnaCorte(models.Model):
    grupo = models.ForeignKey(GrupoPlanCorte, on_delete=models.PROTECT, related_name="columnas")
    largo_a_cm = models.PositiveSmallIntegerField()
    largo_b_cm = models.PositiveSmallIntegerField(null=True)
    cantidad = models.PositiveIntegerField()

    class Meta:
        ordering: ClassVar = ["-largo_a_cm", "largo_b_cm"]

    def __str__(self) -> str:
        return f"Columna {self.largo_a_cm} + {self.largo_b_cm or 0} cm"


class EventoTaller(models.Model):
    clave_cliente = models.UUIDField(unique=True, editable=False)
    usuario = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    huella = models.CharField(max_length=64)
    ocurrido_dispositivo = models.DateTimeField(null=True)
    recibido_en = models.DateTimeField(auto_now_add=True)

    def __str__(self) -> str:
        return str(self.clave_cliente)


class Conflicto(models.Model):
    evento = models.OneToOneField(EventoTaller, on_delete=models.PROTECT)
    lote = models.ForeignKey(Lote, on_delete=models.PROTECT, null=True)
    detalle = models.CharField(max_length=300)

    def __str__(self) -> str:
        return f"Conflicto de taller {self.pk}"


class MotivoDiferenciaRecepcion(models.TextChoices):
    FALTANTE = "faltante", "Faltante"
    DEFECTO = "defecto", "Defecto"


class RecepcionLote(models.Model):
    """Recepción de producto terminado en Bodega por lote (HU-106).

    `conformes` y `diferencia` admiten signo para que una corrección sea una fila nueva
    que referencia a `corrige` con `motivo` obligatorio (CA-106.5).
    """

    lote = models.ForeignKey(Lote, on_delete=models.PROTECT, related_name="recepciones_bodega")
    usuario = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    rol = models.CharField(max_length=30, choices=Rol.choices, blank=True, default="")
    conformes = models.IntegerField()
    diferencia = models.IntegerField(default=0)
    motivo_diferencia = models.CharField(
        max_length=20, choices=MotivoDiferenciaRecepcion.choices, blank=True, default=""
    )
    defecto = models.ForeignKey(
        Defecto, on_delete=models.PROTECT, null=True, blank=True, related_name="recepciones_bodega"
    )
    motivo = models.CharField(max_length=200, blank=True, default="")
    corrige = models.ForeignKey(
        "self", on_delete=models.PROTECT, null=True, blank=True, related_name="correcciones"
    )
    clave = models.UUIDField(unique=True, editable=False)
    creada_en = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints: ClassVar = [
            models.CheckConstraint(
                condition=models.Q(corrige__isnull=True) | ~models.Q(motivo=""),
                name="recepcion_lote_correccion_exige_motivo",
            ),
            models.CheckConstraint(
                condition=(
                    models.Q(corrige__isnull=False)
                    | (models.Q(conformes__gte=0) & models.Q(diferencia__gte=0))
                ),
                name="recepcion_lote_inicial_no_negativa",
            ),
            models.CheckConstraint(
                condition=(
                    models.Q(diferencia=0)
                    | models.Q(corrige__isnull=False)
                    | ~models.Q(motivo_diferencia="")
                ),
                name="recepcion_lote_diferencia_exige_motivo",
            ),
        ]

    def __str__(self) -> str:
        return f"Recepción {self.pk} del lote {self.lote_id}: {self.conformes} conformes"
