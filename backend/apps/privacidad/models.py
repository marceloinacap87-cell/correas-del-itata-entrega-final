"""HU-80: política publicada y evidencia inmutable; gestión de derechos."""

import uuid
from typing import ClassVar

from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.validators import RegexValidator
from django.db import models
from django.utils import timezone


class EvidenciaQuerySet(models.QuerySet):
    def update(self, **kwargs):
        raise ValidationError("La evidencia no se modifica; crea una nueva versión.")

    def delete(self):
        raise ValidationError("La evidencia no se elimina.")


class Evidencia(models.Model):
    objects = EvidenciaQuerySet.as_manager()

    class Meta:
        abstract = True

    def save(self, *args, **kwargs):
        if not self._state.adding:
            raise ValidationError("La evidencia no se modifica.")
        return super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise ValidationError("La evidencia no se elimina.")


class Politica(Evidencia):
    """Solo versiones publicadas: los borradores se preparan fuera de esta tabla."""

    version = models.CharField(
        max_length=60,
        unique=True,
        validators=[
            RegexValidator(
                r"^[A-Za-z0-9][A-Za-z0-9._-]*$", "Usa letras, números, punto, guion o guion bajo."
            )
        ],
    )
    texto = models.TextField()
    resumen = models.CharField(max_length=200)
    huella = models.CharField(max_length=64)
    publicada_en = models.DateTimeField(auto_now_add=True)
    publicada_por = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    es_demostracion = models.BooleanField(default=False)

    class Meta:
        ordering: ClassVar = ["-pk"]

    def __str__(self):
        return self.version


class Aceptacion(Evidencia):
    usuario = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    politica = models.ForeignKey(Politica, on_delete=models.PROTECT)
    fecha = models.DateTimeField(auto_now_add=True)
    metodo = models.CharField(
        max_length=20, choices=[("correo", "Correo"), ("google", "Google"), ("cuenta", "Mi cuenta")]
    )

    class Meta:
        constraints: ClassVar = [
            models.UniqueConstraint(fields=["usuario", "politica"], name="aceptacion_version_unica")
        ]

    def __str__(self):
        return f"Aceptación {self.pk}"


class Solicitud(models.Model):
    class Tipo(models.TextChoices):
        ACCESO = "acceso", "Acceso"
        RECTIFICACION = "rectificacion", "Rectificación"
        SUPRESION = "supresion", "Supresión"
        OPOSICION = "oposicion", "Oposición"
        BLOQUEO = "bloqueo", "Bloqueo"
        PORTABILIDAD = "portabilidad", "Portabilidad"
        RETIRO = "retiro", "Retiro de consentimiento opcional"
        CIERRE = "cierre", "Cierre de cuenta"

    class Estado(models.TextChoices):
        RECIBIDA = "recibida", "Recibida"
        REVISION = "revision", "En revisión"
        RESUELTA = "resuelta", "Resuelta"
        DENEGADA = "denegada", "Denegada con fundamento"

    referencia = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)
    usuario = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="solicitudes_privacidad",
        null=True,
        blank=True,
    )
    contacto_externo = models.EmailField(blank=True)
    tipo = models.CharField(max_length=20, choices=Tipo.choices)
    detalle = models.TextField(max_length=2000)
    creada_en = models.DateTimeField(auto_now_add=True)
    vence_en = models.DateField(null=True, blank=True)
    responsable = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="derechos_asignados",
    )
    identidad_verificada_en = models.DateTimeField(null=True, blank=True)
    verificada_por = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="identidades_verificadas",
    )
    estado = models.CharField(max_length=15, choices=Estado.choices, default=Estado.RECIBIDA)
    respuesta = models.TextField(max_length=4000, blank=True)
    resuelta_en = models.DateTimeField(null=True, blank=True)
    version = models.PositiveIntegerField(default=0)

    class Meta:
        ordering: ClassVar = ["-pk"]

    def __str__(self):
        return str(self.referencia)

    @property
    def vencida(self):
        return bool(
            self.vence_en
            and self.vence_en < timezone.localdate()
            and self.estado not in (self.Estado.RESUELTA, self.Estado.DENEGADA)
        )


class Evento(Evidencia):
    solicitud = models.ForeignKey(Solicitud, on_delete=models.PROTECT, related_name="eventos")
    actor = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    fecha = models.DateTimeField(auto_now_add=True)
    estado = models.CharField(max_length=15)
    respuesta = models.TextField(blank=True)

    def __str__(self):
        return f"Evento {self.pk}"


class Descarga(models.Model):
    """Capacidad temporal vinculada a titular; nunca guarda el archivo de datos."""

    identificador = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)
    usuario = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    vence_en = models.DateTimeField()
    usada_en = models.DateTimeField(null=True, blank=True)

    def __str__(self):
        return f"Descarga {self.pk}"


class Cierre(Evidencia):
    usuario = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    fecha = models.DateTimeField(auto_now_add=True)
    motivo_conservacion = models.CharField(max_length=200)
    huella_correo = models.CharField(max_length=64, unique=True)
    huellas_google = models.JSONField(default=list, blank=True)

    def __str__(self):
        return f"Cierre {self.pk}"


class AvisoCierre(models.Model):
    """Bandeja transaccional: borra el destinatario al confirmar el envío."""

    cierre = models.OneToOneField(Cierre, on_delete=models.PROTECT)
    destinatario = models.EmailField()
    enviado_en = models.DateTimeField(null=True, blank=True)
    intentos = models.PositiveIntegerField(default=0)

    def __str__(self):
        return f"Aviso de cierre {self.pk}"


class BloqueoRestauracion(models.Model):
    """Huellas importadas de cierres posteriores al respaldo restaurado."""

    huella_correo = models.CharField(max_length=64, unique=True)
    huellas_google = models.JSONField(default=list)

    def __str__(self):
        return f"Bloqueo de restauración {self.pk}"


class Proveedor(models.Model):
    nombre = models.CharField(max_length=120, unique=True)
    servicio = models.CharField(max_length=200)
    datos = models.TextField(help_text="Categorías, sin datos de titulares ni credenciales")
    paises = models.CharField(max_length=250, blank=True)
    contrato_y_garantias = models.TextField(blank=True)
    transferencia_evaluada = models.BooleanField(default=False)
    revisado_en = models.DateField(null=True, blank=True)
    pendiente = models.TextField(blank=True)

    def __str__(self):
        return self.nombre


class Tratamiento(models.Model):
    nombre = models.CharField(max_length=120, unique=True)
    categorias = models.TextField()
    finalidad = models.TextField()
    fundamento = models.TextField(blank=True)
    ubicacion = models.CharField(max_length=250, blank=True)
    proveedores = models.ManyToManyField(Proveedor, blank=True)
    responsable = models.CharField(max_length=120, blank=True)
    plazo_y_excepciones = models.TextField(blank=True)
    procedimiento_limpieza = models.TextField(blank=True)
    respaldo_y_restauracion = models.TextField(blank=True)
    aprobada_en = models.DateField(null=True, blank=True)
    referencia_aprobacion = models.CharField(max_length=200, blank=True)

    def __str__(self):
        return self.nombre

    def clean(self):
        if self.aprobada_en and not all(
            (
                self.fundamento,
                self.plazo_y_excepciones,
                self.responsable,
                self.referencia_aprobacion,
                self.procedimiento_limpieza,
                self.respaldo_y_restauracion,
            )
        ):
            raise ValidationError(
                "Para aprobar define fundamento, responsable, conservación, limpieza, "
                "respaldos y evidencia de revisión."
            )


class Incidente(models.Model):
    referencia = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)
    detectado_en = models.DateTimeField()
    responsable = models.CharField(max_length=120)
    categorias_afectadas = models.TextField()
    evaluacion_riesgo = models.TextField(blank=True)
    contencion = models.TextField(blank=True)
    decision_notificacion = models.TextField(
        blank=True,
        help_text="Fundamento, destinatarios y plazos; no todo incidente requiere notificación",
    )
    notificaciones_y_evidencia = models.TextField(blank=True)
    cerrado_en = models.DateTimeField(null=True, blank=True)
    es_simulacro = models.BooleanField(default=True)

    def __str__(self):
        return f"{'Simulacro' if self.es_simulacro else 'Incidente'} {self.referencia}"

    def clean(self):
        if self.cerrado_en and (
            self.cerrado_en < self.detectado_en
            or not all(
                (
                    self.evaluacion_riesgo,
                    self.contencion,
                    self.decision_notificacion,
                    self.notificaciones_y_evidencia,
                )
            )
        ):
            raise ValidationError(
                "Para cerrar registra evaluación, contención, decisión y evidencias; "
                "revisa las fechas."
            )
