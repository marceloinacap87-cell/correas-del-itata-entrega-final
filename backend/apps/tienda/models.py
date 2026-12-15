from typing import Any, ClassVar

from django.conf import settings
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models

# RN-08: desde 50 correas el volumen es mayorista y va por el portal de empresas. El tope por
# encargo de la tienda es editable, pero nunca puede llegar a ese mínimo.
MINIMO_MAYORISTA = 50


class ParametrosTienda(models.Model):
    """Fila única con los topes de la tienda pública (mismo patrón que ParametrosPlanificacion).

    Viven en la base y no en el código porque son valores de negocio editables [S]. El CHECK
    de la base repite los validadores: ni el admin ni un UPDATE directo dejan el tope por
    encargo en 50 o más.
    """

    max_correas_encargo = models.PositiveSmallIntegerField(
        "máximo de correas por encargo",
        default=20,
        validators=[MinValueValidator(1), MaxValueValidator(MINIMO_MAYORISTA - 1)],
        help_text="Entre 1 y 49: desde 50 correas el pedido es mayorista (RN-08).",
    )  # [S]
    porcentaje_pendientes = models.PositiveSmallIntegerField(
        "porcentaje del cupo semanal en encargos esperando pago",
        default=30,
        validators=[MinValueValidator(1), MaxValueValidator(100)],
        help_text="Tope de correas en encargos con pago pendiente y no vencidos (1 a 100 %).",
    )  # [S]
    permitir_encargo_sin_stock = models.BooleanField(
        "permitir encargo a fabricación cuando no hay stock terminado",
        default=True,
        help_text=(
            "Si está desactivado, las variantes sin stock terminado disponible se muestran "
            "agotadas y no admiten compra."
        ),
    )  # [S]

    class Meta:
        verbose_name = "parámetros de la tienda"
        verbose_name_plural = "parámetros de la tienda"
        constraints: ClassVar = [
            models.CheckConstraint(condition=models.Q(id=1), name="parametros_tienda_fila_unica"),
            models.CheckConstraint(
                condition=models.Q(
                    max_correas_encargo__gte=1, max_correas_encargo__lt=MINIMO_MAYORISTA
                ),
                name="tienda_tope_encargo_bajo_mayorista",
            ),
            models.CheckConstraint(
                condition=models.Q(porcentaje_pendientes__gte=1, porcentaje_pendientes__lte=100),
                name="tienda_porcentaje_pendientes_valido",
            ),
        ]

    def __str__(self) -> str:
        return "Parámetros de la tienda"

    def save(self, *args: Any, **kwargs: Any) -> None:
        """Siempre guarda la fila 1: los parámetros son una fila única."""
        self.pk = 1
        super().save(*args, **kwargs)

    @classmethod
    def vigentes(cls) -> "ParametrosTienda":
        """La fila única de parámetros; la crea con los valores por defecto si falta."""
        parametros, _ = cls.objects.get_or_create(pk=1)
        return parametros


class EncargoTienda(models.Model):
    """Datos de contacto del checkout e identidad de la transacción Webpay."""

    pago = models.OneToOneField(
        "facturacion.Pago", on_delete=models.PROTECT, related_name="encargo_tienda"
    )
    # Cuenta de cliente que hizo el encargo (HU-73). Vacía en los encargos de invitados
    # anteriores a exigir sesión.
    usuario = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="encargos_tienda",
    )
    correo = models.EmailField()
    telefono = models.CharField(max_length=30)
    ambiente = models.CharField(max_length=15)
    vence_en = models.DateTimeField(db_index=True)
    requiere_revision = models.BooleanField(default=False)
    # Conciliación de encargos vencidos: fallos seguidos y cuándo volver a consultar.
    intentos_conciliacion = models.PositiveSmallIntegerField(default=0)
    proximo_intento = models.DateTimeField(null=True, blank=True, db_index=True)
    # Cierre manual de la revisión: quién verificó el pago en Webpay, cuándo y por qué.
    conciliado_en = models.DateTimeField(null=True, blank=True)
    conciliado_por = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="+",
    )
    conciliacion_motivo = models.CharField(max_length=200, blank=True)
    # El pago se autorizó, pero al reservar no alcanzó el material (o la receta cambió): el
    # pedido quedó confirmado y alguien debe revisar los materiales. El detalle lo resume.
    sin_material = models.BooleanField(default=False)
    sin_material_detalle = models.CharField(max_length=300, blank=True)

    def __str__(self) -> str:
        return f"Encargo de tienda para el pago {self.pago_id}"

    @property
    def orden_webpay(self) -> str:
        return f"IT-{self.pago.pedido.numero}"

    @property
    def sesion_webpay(self) -> str:
        return self.pago.pedido.clave_operacion.hex
