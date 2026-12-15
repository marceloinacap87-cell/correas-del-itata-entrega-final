"""HU-81: hecho durable, alerta compartida y recepción privada son estados diferentes."""

from typing import Any, ClassVar

from django.conf import settings
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models
from django.utils import timezone

from apps.cuentas.models import Rol

AREAS_POR_ROL = {
    Rol.FINANZAS: ("pagos",),
    Rol.JEFE_PRODUCCION: ("produccion", "taller"),
    Rol.JEFE_BODEGA: ("materiales", "inventario", "compras"),
    Rol.JEFE_COMERCIAL: ("pedidos", "despachos"),
}


class Prioridad(models.TextChoices):
    CRITICA = "critica", "Acción urgente"
    ADVERTENCIA = "advertencia", "Revisar"
    INFORMACION = "informacion", "Información"
    CONFIRMACION = "confirmacion", "Completado"


class EstadoAtencion(models.TextChoices):
    ABIERTO = "abierto", "Abierto"
    ATENCION = "atencion", "En atención"
    RESUELTO = "resuelto", "Resuelto"


class AvisoQuerySet(models.QuerySet["Aviso"]):
    def for_user(self, usuario: Any) -> "AvisoQuerySet":
        if not getattr(usuario, "is_authenticated", False) or not usuario.is_active:
            return self.none()
        if usuario.rol == Rol.DUENO:
            return self
        if usuario.rol in AREAS_POR_ROL:
            return self.filter(area__in=AREAS_POR_ROL[usuario.rol])
        externos = self.filter(solo_interno=False)
        if usuario.rol in (Rol.CLIENTE_EMPRESA, Rol.CONSUMIDOR):
            # Tienda: propiedad por cuenta, nunca por correo ni por un Cliente compartido.
            tienda = models.Q(pedido__pagos__encargo_tienda__usuario=usuario)
            empresa = (
                (
                    models.Q(pedido__cliente_id=usuario.cliente_id)
                    & ~models.Q(pedido__canal="tienda")
                )
                if usuario.cliente_id
                else models.Q(pk__in=[])
            )
            return externos.filter(tienda | empresa | models.Q(cuenta=usuario)).distinct()
        if usuario.rol == Rol.OPERARIO:
            from apps.planificacion.models import TiempoEstandar

            productos = TiempoEstandar.objects.filter(
                estacion__responsable=usuario, estacion__activa=True
            ).values("producto_id")
            return externos.filter(
                (
                    models.Q(lote__linea_pedido__variante__producto_id__in=productos)
                    & ~models.Q(tipo="conflicto")
                )
                | models.Q(cuenta=usuario)
            )
        return self.none()


class Aviso(models.Model):
    grupo = models.CharField(max_length=160, unique=True)
    tipo = models.CharField(max_length=50)
    area = models.CharField(max_length=25)
    titulo = models.CharField(max_length=160)
    texto = models.CharField(max_length=400)
    prioridad = models.CharField(max_length=20, choices=Prioridad.choices)
    solo_interno = models.BooleanField(default=True)
    requiere_atencion = models.BooleanField(default=False)
    estado = models.CharField(
        max_length=15, choices=EstadoAtencion.choices, default=EstadoAtencion.ABIERTO
    )
    responsable = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, null=True, related_name="+"
    )
    pedido = models.ForeignKey("ventas.Pedido", on_delete=models.PROTECT, null=True)
    lote = models.ForeignKey("produccion.Lote", on_delete=models.PROTECT, null=True)
    material = models.ForeignKey("catalogo.Material", on_delete=models.PROTECT, null=True)
    compra = models.ForeignKey("compras.OrdenCompra", on_delete=models.PROTECT, null=True)
    cuenta = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, null=True, related_name="+"
    )
    origen_modelo = models.CharField(max_length=70, blank=True)
    origen_id = models.PositiveBigIntegerField(null=True)
    version = models.PositiveIntegerField(default=1)
    ultimo_evento_id = models.PositiveBigIntegerField(default=0)
    episodio = models.PositiveIntegerField(default=1)
    episodio_iniciado_en = models.DateTimeField(default=timezone.now)
    creado_en = models.DateTimeField(auto_now_add=True)
    actualizado_en = models.DateTimeField(auto_now=True, db_index=True)
    resuelto_en = models.DateTimeField(null=True)

    objects = AvisoQuerySet.as_manager()

    class Meta:
        ordering: ClassVar = ["-actualizado_en", "-pk"]

    def __str__(self) -> str:
        return self.titulo


class EventoNotificacion(models.Model):
    """Bandeja transaccional. Sin motivos libres, datos de tarjeta ni contactos."""

    clave = models.CharField(max_length=160, unique=True)
    datos = models.JSONField()
    ocurrido_en = models.DateTimeField(auto_now_add=True)
    procesado_en = models.DateTimeField(null=True, db_index=True)
    aviso = models.ForeignKey(Aviso, on_delete=models.PROTECT, null=True, related_name="eventos")
    intentos = models.PositiveIntegerField(default=0)
    error = models.CharField(max_length=80, blank=True)

    def __str__(self) -> str:
        return f"Evento de notificación {self.pk}"

    @property
    def titulo_evento(self) -> str:
        from .catalogo import TIPOS

        definicion = TIPOS.get(self.datos.get("tipo", ""))
        titulo = definicion.titulo if definicion else "Actualización registrada"
        return f"Resolución: {titulo}" if self.datos.get("resuelto") else titulo


class RecepcionQuerySet(models.QuerySet["Recepcion"]):
    def for_user(self, usuario: Any) -> "RecepcionQuerySet":
        if not getattr(usuario, "is_authenticated", False) or not usuario.is_active:
            return self.none()
        return self.filter(
            usuario=usuario,
            rol=usuario.rol,
            aviso_id__in=Aviso.objects.for_user(usuario).values("pk"),
        )


class Recepcion(models.Model):
    aviso = models.ForeignKey(Aviso, on_delete=models.PROTECT, related_name="recepciones")
    usuario = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    rol = models.CharField(max_length=25, choices=Rol.choices)
    leida_version = models.PositiveIntegerField(default=0)
    archivada_version = models.PositiveIntegerField(default=0)
    leida_en = models.DateTimeField(null=True)

    objects = RecepcionQuerySet.as_manager()

    class Meta:
        constraints: ClassVar = [
            models.UniqueConstraint(
                fields=["aviso", "usuario", "rol"], name="aviso_cuenta_rol_unico"
            )
        ]

    def __str__(self) -> str:
        return f"Recepción {self.pk} de notificación {self.aviso_id}"


class Seguimiento(models.Model):
    aviso = models.ForeignKey(Aviso, on_delete=models.PROTECT, related_name="seguimientos")
    usuario = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    clave = models.UUIDField(unique=True)
    accion = models.CharField(max_length=20)
    motivo = models.CharField(max_length=200)
    version_previa = models.PositiveIntegerField()
    creado_en = models.DateTimeField(auto_now_add=True)

    def __str__(self) -> str:
        return f"Seguimiento {self.pk}: {self.accion}"


class ConfiguracionNotificaciones(models.Model):
    """Umbrales opcionales: no se inventa una merma crítica ni un SLA empresarial."""

    intervalo_segundos = models.PositiveIntegerField(
        default=30, validators=[MinValueValidator(10), MaxValueValidator(300)]
    )
    merma_critica_unidades = models.PositiveIntegerField(
        null=True, blank=True, validators=[MinValueValidator(1)]
    )
    escalamiento_horas = models.PositiveIntegerField(
        null=True, blank=True, validators=[MinValueValidator(1)]
    )
    conservacion_dias = models.PositiveIntegerField(
        null=True, blank=True, validators=[MinValueValidator(1)]
    )

    class Meta:
        constraints: ClassVar = [
            models.CheckConstraint(condition=models.Q(pk=1), name="notificaciones_config_unica"),
            models.CheckConstraint(
                condition=models.Q(intervalo_segundos__gte=10, intervalo_segundos__lte=300),
                name="notificaciones_intervalo_valido",
            ),
        ]

    def __str__(self) -> str:
        return "Configuración del centro de notificaciones"

    def save(self, *args: Any, **kwargs: Any) -> None:
        self.pk = 1
        super().save(*args, **kwargs)
