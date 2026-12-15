"""Reservas, movimientos y confirmaciones de importación."""

from decimal import Decimal
from typing import ClassVar

from django.conf import settings
from django.db import models

from apps.cuentas.models import Rol


class ConfirmacionCarga(models.Model):
    """Una clave consumida en la misma transacción que su importación."""

    clave = models.UUIDField(primary_key=True, editable=False)

    def __str__(self) -> str:
        return str(self.clave)


class EstadoReserva(models.TextChoices):
    VIGENTE = "vigente", "Vigente"
    CONSUMIDA = "consumida", "Consumida"
    LIBERADA = "liberada", "Liberada"


class Reserva(models.Model):
    pedido = models.ForeignKey("ventas.Pedido", on_delete=models.PROTECT, related_name="reservas")
    material = models.ForeignKey("catalogo.Material", on_delete=models.PROTECT)
    cantidad = models.DecimalField(max_digits=12, decimal_places=2)
    consumida = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    liberada = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    # M5: parte de la reserva que se descontó porque una merma real del mismo pedido dejaba el
    # físico bajo lo reservado. Es material que el pedido necesita y ya no tiene asegurado.
    descontada = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    # Requerimiento de cortes ya registrados que ni la reserva ni el stock libre del material
    # alcanzaron a cubrir. No se descuenta del físico (RN-02): la bodega real quedó bajo lo
    # registrado y el faltante sigue a la vista hasta conciliarlo.
    sin_cubrir = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    # Parte de lo descontado que dejó de faltar sin tocar otras reservas: se cortó con stock
    # libre del material (con su movimiento de consumo) o correspondía a correas descartadas.
    recuperada = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    # Cantidad acumulada que conciliaron recepciones de compra, ajustes positivos y conteos
    # aprobados del material. Incluye `repuesta`. El resto concilia lo cortado sin existencia.
    conciliada_cantidad = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    # Parte de lo conciliado que volvió a la reserva: material recibido que se asigna a los
    # cortes pendientes que la merma había dejado sin reserva. Sube el reservado del material.
    repuesta = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    # Se marca cuando el faltante queda en 0 tras una conciliación. Un nuevo corte sin cubrir o
    # una nueva merma descontada la vuelve a abrir.
    conciliada_en = models.DateTimeField(null=True, blank=True)
    conciliada_por = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="+",
    )
    conciliada_referencia = models.CharField(max_length=60, blank=True)
    distribucion = models.JSONField(default=dict, blank=True)
    estado = models.CharField(
        max_length=20, choices=EstadoReserva.choices, default=EstadoReserva.VIGENTE
    )
    creada_en = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints: ClassVar = [
            models.CheckConstraint(condition=models.Q(cantidad__gt=0), name="reserva_positiva"),
            models.CheckConstraint(
                condition=models.Q(
                    consumida__gte=0,
                    liberada__gte=0,
                    descontada__gte=0,
                    sin_cubrir__gte=0,
                    recuperada__gte=0,
                )
                & models.Q(
                    cantidad__gte=models.F("consumida")
                    + models.F("liberada")
                    + models.F("descontada")
                    - models.F("repuesta")
                ),
                name="reserva_saldo_no_negativo",
            ),
            # Lo repuesto sale de lo descontado y de lo conciliado, y lo conciliado sin reponer
            # nunca supera lo cortado sin existencia.
            models.CheckConstraint(
                condition=models.Q(
                    conciliada_cantidad__gte=0,
                    repuesta__gte=0,
                    repuesta__lte=models.F("descontada"),
                )
                & models.Q(repuesta__lte=models.F("conciliada_cantidad"))
                & models.Q(sin_cubrir__gte=models.F("conciliada_cantidad") - models.F("repuesta")),
                name="reserva_conciliacion_coherente",
            ),
            models.UniqueConstraint(
                fields=["pedido", "material"],
                condition=models.Q(estado=EstadoReserva.VIGENTE),
                name="reserva_vigente_por_material_pedido",
            ),
        ]

    def __str__(self) -> str:
        return f"Reserva {self.pk} del pedido {self.pedido_id}"

    @property
    def pendiente(self) -> Decimal:
        return self.cantidad - self.consumida - self.liberada - self.descontada + self.repuesta

    @property
    def por_cortar(self) -> Decimal:
        """Parte descontada que aún necesitan los cortes pendientes de una reserva vigente.

        Lo repuesto con una recepción o un ajuste ya volvió a la reserva y deja de faltar.
        """
        if self.estado != EstadoReserva.VIGENTE:
            return Decimal(0)
        return max(Decimal(0), self.descontada - self.repuesta - self.recuperada - self.sin_cubrir)

    @property
    def sin_cubrir_pendiente(self) -> Decimal:
        """Lo cortado sin reserva ni stock libre que todavía no se concilia.

        Es stock que figura en el físico registrado pero ya no está en bodega: el disponible
        real del material lo descuenta (`apps.inventario.disponible`).
        """
        return max(Decimal(0), self.sin_cubrir - (self.conciliada_cantidad - self.repuesta))

    @property
    def faltante(self) -> Decimal:
        """Material que el pedido necesita y la bodega no tiene, mientras no se concilie.

        Suma lo ya cortado sin cubrir que aún no se concilia (la bodega real quedó bajo lo
        registrado) y lo que aún piden los cortes pendientes. Cortar sin reserva no lo reduce:
        lo reducen cortar con stock libre o conciliar con una compra recibida, un ajuste
        positivo o un conteo, cada uno solo hasta la cantidad que concilia.
        """
        if self.conciliada_en is not None:
            return Decimal(0)
        return self.sin_cubrir_pendiente + self.por_cortar


class ConciliacionFaltante(models.Model):
    """Una operación (recepción, ajuste o conteo) que concilió faltantes de un material.

    `origen` identifica la operación y es único: la misma recepción o el mismo ajuste nunca
    concilian dos veces. `detalle` guarda lo conciliado en cada reserva, por pk.
    """

    origen = models.CharField(max_length=80, unique=True)
    material = models.ForeignKey("catalogo.Material", on_delete=models.PROTECT)
    usuario = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    referencia = models.CharField(max_length=60)
    entrada = models.DecimalField(max_digits=12, decimal_places=2)
    conciliada = models.DecimalField(max_digits=12, decimal_places=2)
    detalle = models.JSONField(default=dict)
    creada_en = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints: ClassVar = [
            models.CheckConstraint(
                condition=models.Q(entrada__gte=0, conciliada__gte=0),
                name="conciliacion_cantidades_no_negativas",
            ),
        ]

    def __str__(self) -> str:
        return f"Conciliación {self.origen}"


class TipoMovimiento(models.TextChoices):
    ENTRADA = "entrada", "Entrada"
    CONSUMO = "consumo", "Consumo"
    AJUSTE = "ajuste", "Ajuste"
    MERMA = "merma", "Merma"


class MovimientoInventario(models.Model):
    """Cantidad con signo. Un ajuste pendiente aún no modifica el saldo."""

    material = models.ForeignKey("catalogo.Material", on_delete=models.PROTECT)
    usuario = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    tipo = models.CharField(max_length=20, choices=TipoMovimiento.choices)
    cantidad = models.DecimalField(max_digits=12, decimal_places=2)
    referencia = models.CharField(max_length=60, blank=True)
    motivo = models.CharField(max_length=200, blank=True)
    clave_operacion = models.UUIDField(unique=True, editable=False)
    creado_en = models.DateTimeField(auto_now_add=True)
    aplicado_en = models.DateTimeField(null=True)
    aprobado_por = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, null=True, related_name="+"
    )

    class Meta:
        constraints: ClassVar = [
            models.CheckConstraint(
                condition=(
                    models.Q(tipo=TipoMovimiento.ENTRADA, cantidad__gt=0)
                    | models.Q(
                        tipo__in=[TipoMovimiento.CONSUMO, TipoMovimiento.MERMA], cantidad__lt=0
                    )
                    | (
                        models.Q(tipo=TipoMovimiento.AJUSTE)
                        & ~models.Q(cantidad=0)
                        & ~models.Q(motivo="")
                    )
                ),
                name="movimiento_tipo_cantidad_motivo",
            )
        ]

    def __str__(self) -> str:
        return f"{self.get_tipo_display()} de {self.material}: {self.cantidad}"


class ConteoFisico(models.Model):
    clave = models.UUIDField(unique=True, editable=False)
    material = models.ForeignKey("catalogo.Material", on_delete=models.PROTECT)
    usuario = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    registrado = models.DecimalField(max_digits=12, decimal_places=2)
    contado = models.DecimalField(max_digits=12, decimal_places=2)
    # Lo cortado sin existencia y sin conciliar del material al contar. Si cambia antes de
    # aprobar el ajuste, el conteo ya no refleja esos cortes y se pide uno nuevo.
    cortado_sin_existencia = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    motivo = models.CharField(max_length=200)
    movimiento = models.OneToOneField(
        MovimientoInventario, on_delete=models.PROTECT, null=True, related_name="conteo_fisico"
    )
    creado_en = models.DateTimeField(auto_now_add=True)

    def __str__(self) -> str:
        return f"Conteo {self.pk} de {self.material}"

    @property
    def diferencia(self) -> Decimal:
        return self.contado - self.registrado


class ResultadoRevision(models.TextChoices):
    VISTO_BUENO = "visto_bueno", "Visto bueno"
    FALTANTE = "faltante", "Faltante"


class RevisionMateriales(models.Model):
    """Visto bueno o informe de faltante de Bodega sobre un pedido evaluado (HU-104)."""

    pedido = models.ForeignKey(
        "ventas.Pedido", on_delete=models.PROTECT, related_name="revisiones_materiales"
    )
    resultado = models.CharField(max_length=20, choices=ResultadoRevision.choices)
    detalle = models.JSONField(default=list)
    fecha_reposicion = models.DateField(null=True, blank=True)
    evaluacion = models.ForeignKey(
        "compras.EvaluacionAbastecimiento",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="revisiones_materiales",
    )
    usuario = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    rol = models.CharField(max_length=30, choices=Rol.choices, blank=True, default="")
    motivo = models.CharField(max_length=200, blank=True, default="")
    clave = models.UUIDField(unique=True, editable=False)
    creada_en = models.DateTimeField(auto_now_add=True)
    invalidada_en = models.DateTimeField(null=True, blank=True)

    class Meta:
        constraints: ClassVar = [
            models.UniqueConstraint(
                fields=["pedido"],
                condition=models.Q(invalidada_en__isnull=True),
                name="revision_materiales_vigente_por_pedido",
            ),
            models.CheckConstraint(
                condition=(
                    models.Q(resultado=ResultadoRevision.VISTO_BUENO)
                    | (
                        models.Q(resultado=ResultadoRevision.FALTANTE)
                        & models.Q(fecha_reposicion__isnull=False)
                    )
                ),
                name="revision_materiales_faltante_exige_fecha",
            ),
        ]

    def __str__(self) -> str:
        return f"Revisión de materiales del pedido {self.pedido_id}: {self.get_resultado_display()}"


class StockProductoTerminado(models.Model):
    """Existencias en bodega de productos terminados por variante (separado de materias primas)."""

    variante = models.OneToOneField(
        "catalogo.Variante",
        verbose_name="variante",
        on_delete=models.PROTECT,
        related_name="stock_pt",
    )
    stock_fisico = models.PositiveIntegerField("stock físico", default=0)
    stock_reservado = models.PositiveIntegerField("stock reservado", default=0)
    actualizado_en = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = "stock de producto terminado"
        verbose_name_plural = "stocks de productos terminados"
        constraints: ClassVar = [
            models.CheckConstraint(
                condition=models.Q(stock_reservado__lte=models.F("stock_fisico")),
                name="stock_pt_reservado_no_supera_fisico",
            ),
        ]

    def __str__(self) -> str:
        return f"Stock PT {self.variante}: {self.disponible} disp. ({self.stock_fisico} fís.)"

    @property
    def disponible(self) -> int:
        """Unidades terminadas libres para venta minorista."""
        return self.stock_fisico - self.stock_reservado


class ReservaProductoTerminado(models.Model):
    """Unidades terminadas comprometidas para un pedido confirmado o en checkout vigente."""

    pedido = models.ForeignKey(
        "ventas.Pedido",
        on_delete=models.PROTECT,
        related_name="reservas_pt",
    )
    linea_pedido = models.OneToOneField(
        "ventas.LineaPedido",
        on_delete=models.PROTECT,
        related_name="reserva_pt",
    )
    variante = models.ForeignKey("catalogo.Variante", on_delete=models.PROTECT)
    cantidad = models.PositiveIntegerField()
    despachada = models.PositiveIntegerField(default=0)
    liberada = models.PositiveIntegerField(default=0)
    estado = models.CharField(
        max_length=20, choices=EstadoReserva.choices, default=EstadoReserva.VIGENTE
    )
    vence_en = models.DateTimeField(null=True, blank=True, db_index=True)
    creada_en = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = "reserva de producto terminado"
        verbose_name_plural = "reservas de productos terminados"
        constraints: ClassVar = [
            models.CheckConstraint(
                condition=models.Q(cantidad__gt=0),
                name="reserva_pt_positiva",
            ),
            models.CheckConstraint(
                condition=models.Q(cantidad__gte=models.F("despachada") + models.F("liberada")),
                name="reserva_pt_saldo_no_negativo",
            ),
        ]

    def __str__(self) -> str:
        return f"Reserva PT {self.pk} del pedido {self.pedido_id} ({self.variante})"

    @property
    def pendiente(self) -> int:
        return self.cantidad - self.despachada - self.liberada


class TipoMovimientoPT(models.TextChoices):
    ENTRADA_INICIAL = "entrada_inicial", "Carga inicial"
    ENTRADA_PRODUCCION = "entrada_produccion", "Entrada de producción"
    SALIDA_DESPACHO = "salida_despacho", "Salida por despacho"
    DEVOLUCION = "devolucion", "Devolución a bodega"
    AJUSTE = "ajuste", "Ajuste"


class MovimientoProductoTerminado(models.Model):
    """Historial inmutable de entradas y salidas de bodega de productos terminados."""

    variante = models.ForeignKey(
        "catalogo.Variante",
        on_delete=models.PROTECT,
        related_name="movimientos_pt",
    )
    usuario = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
    )
    tipo = models.CharField(max_length=25, choices=TipoMovimientoPT.choices)
    cantidad = models.IntegerField()
    referencia = models.CharField(max_length=60, blank=True)
    motivo = models.CharField(max_length=200, blank=True)
    clave_operacion = models.UUIDField(unique=True, editable=False)
    creado_en = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = "movimiento de producto terminado"
        verbose_name_plural = "movimientos de productos terminados"
        constraints: ClassVar = [
            models.CheckConstraint(
                condition=(
                    models.Q(
                        tipo__in=[
                            TipoMovimientoPT.ENTRADA_INICIAL,
                            TipoMovimientoPT.ENTRADA_PRODUCCION,
                            TipoMovimientoPT.DEVOLUCION,
                        ],
                        cantidad__gt=0,
                    )
                    | models.Q(tipo=TipoMovimientoPT.SALIDA_DESPACHO, cantidad__lt=0)
                    | (
                        models.Q(tipo=TipoMovimientoPT.AJUSTE)
                        & ~models.Q(cantidad=0)
                        & ~models.Q(motivo="")
                    )
                ),
                name="movimiento_pt_tipo_cantidad_motivo",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.get_tipo_display()} PT {self.variante}: {self.cantidad}"
