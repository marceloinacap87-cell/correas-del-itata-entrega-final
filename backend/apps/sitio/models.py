"""Configuración del sitio público (HU-60): contacto, horario, portada, textos y páginas legales.

Es una fila única, como `ParametrosPlanificacion` y `ParametrosTienda`. Los textos largos usan
un formato simple y seguro (párrafos, títulos con ##, listas con -, negrita con **): se
muestran siempre escapados (`apps.sitio.formato`), nunca como HTML crudo.
"""

import re
from typing import Any, ClassVar

from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.validators import MaxValueValidator, MinValueValidator, RegexValidator
from django.db import models
from django.utils import timezone

E164 = RegexValidator(
    r"^\+[1-9]\d{7,14}$",
    "Escribe el número con código de país, por ejemplo +56 9 8957 4974.",
)
USUARIO_INSTAGRAM = RegexValidator(
    r"^[A-Za-z0-9._]{1,30}$",
    "Escribe solo el usuario de Instagram, sin @ ni espacios (letras, números, punto o _).",
)


def normalizar_telefono(valor: str) -> str:
    """Quita espacios, guiones, puntos y paréntesis: "+56 9 8957-4974" queda "+56989574974"."""
    return re.sub(r"[\s\-().]", "", valor or "")


def leer_redes(texto: str) -> list[tuple[str, str]]:
    """Lee la lista simple de redes: una por línea, "Nombre | https://dirección".

    Lanza ValidationError si una línea no tiene nombre o la dirección no es https.
    """
    redes: list[tuple[str, str]] = []
    for numero, linea in enumerate((texto or "").splitlines(), start=1):
        linea = linea.strip()
        if not linea:
            continue
        nombre, separador, url = (parte.strip() for parte in linea.partition("|"))
        if not separador or not nombre or not url:
            raise ValidationError(f"Línea {numero}: usa el formato Nombre | https://dirección.")
        if not re.fullmatch(r"https://[^\s<>\"']+", url) or len(url) > 200:
            raise ValidationError(f"Línea {numero}: la dirección debe empezar con https://.")
        redes.append((nombre[:40], url))
    return redes


class ConfiguracionSitio(models.Model):
    """Datos públicos de la empresa que el dueño mantiene sin programar (HU-60)."""

    # Contacto
    whatsapp = models.CharField("WhatsApp", max_length=16, blank=True, validators=[E164])
    telefono = models.CharField("teléfono", max_length=16, blank=True, validators=[E164])
    correo_contacto = models.EmailField("correo de contacto", blank=True)
    instagram = models.CharField(
        "usuario de Instagram", max_length=30, blank=True, validators=[USUARIO_INSTAGRAM]
    )
    otras_redes = models.TextField(
        "otras redes",
        blank=True,
        default="",
        help_text="Una por línea: Nombre | https://dirección. Por ejemplo: Facebook | "
        "https://www.facebook.com/tu-pagina",
    )
    direccion = models.CharField(
        "dirección",
        max_length=150,
        blank=True,
        help_text="Calle y número; vacío si no atiendes en un local.",
    )
    comuna = models.CharField("comuna o ciudad", max_length=60, blank=True)
    region = models.CharField("región", max_length=60, blank=True)
    horario = models.TextField(
        "horario de atención",
        blank=True,
        default="",
        help_text="Una línea por días, por ejemplo: Lunes a sábado: 9:00 a 15:00.",
    )
    # Portada
    portada_titulo = models.CharField("título de portada", max_length=80, blank=True)
    portada_lema = models.CharField("lema de portada", max_length=200, blank=True)
    portada_video = models.FileField("video de portada", max_length=200, blank=True)
    portada_imagen = models.FileField("imagen de portada", max_length=200, blank=True)
    portada_imagen_alt = models.CharField(
        "texto alternativo de la imagen de portada", max_length=200, blank=True
    )
    # Nosotros y pie
    nosotros_titulo = models.CharField("título de Nosotros", max_length=80, blank=True)
    nosotros_texto = models.TextField("texto de Nosotros", max_length=5000, blank=True)
    historia_texto = models.TextField(
        "historia de la empresa", max_length=5000, blank=True, default=""
    )
    preguntas_umbral = models.PositiveSmallIntegerField(
        "puntaje mínimo de coincidencia",
        default=2,
        validators=[MinValueValidator(1), MaxValueValidator(30)],
    )
    nosotros_imagen = models.FileField("imagen de Nosotros", max_length=200, blank=True)
    nosotros_imagen_alt = models.CharField(
        "texto alternativo de la imagen de Nosotros", max_length=200, blank=True
    )
    pie_texto = models.CharField("texto del pie", max_length=300, blank=True)
    # Páginas legales (HU-67 las muestra)
    politica_privacidad = models.TextField("política de privacidad", max_length=20000, blank=True)
    terminos_venta = models.TextField("términos de venta", max_length=20000, blank=True)
    # Trazabilidad
    es_prueba = models.BooleanField(
        "datos de prueba",
        default=False,
        help_text="Marca que los datos aún son de ejemplo y deben confirmarse antes de publicar.",
    )
    actualizado_en = models.DateTimeField("actualizado el", default=timezone.now)
    actualizado_por = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        verbose_name="actualizado por",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="+",
    )

    class Meta:
        verbose_name = "configuración del sitio"
        verbose_name_plural = "configuración del sitio"
        constraints: ClassVar = [
            models.CheckConstraint(condition=models.Q(id=1), name="configuracion_sitio_unica"),
        ]

    def __str__(self) -> str:
        return "Configuración del sitio"

    def save(self, *args: Any, **kwargs: Any) -> None:
        """Siempre guarda la fila 1: la configuración es una fila única."""
        self.pk = 1
        super().save(*args, **kwargs)

    def clean(self) -> None:
        errores: dict[str, Any] = {}
        try:
            leer_redes(self.otras_redes)
        except ValidationError as error:
            errores["otras_redes"] = error
        if self.portada_imagen and not self.portada_imagen_alt.strip():
            errores["portada_imagen_alt"] = "Describe la imagen de portada."
        if self.nosotros_imagen and not self.nosotros_imagen_alt.strip():
            errores["nosotros_imagen_alt"] = "Describe la imagen de Nosotros."
        if errores:
            raise ValidationError(errores)

    @classmethod
    def vigente(cls) -> "ConfiguracionSitio":
        """La fila única. Si falta, la crea con los valores iniciales (respaldo de la migración)."""
        from .valores_iniciales import valores_iniciales

        configuracion, _ = cls.objects.get_or_create(pk=1, defaults=valores_iniciales())
        return configuracion


class HitoHistoria(models.Model):
    anio = models.PositiveSmallIntegerField(
        "año", validators=[MinValueValidator(1000), MaxValueValidator(9999)]
    )
    titulo = models.CharField("título", max_length=100)
    texto = models.TextField("detalle", max_length=1200, blank=True, default="")
    orden = models.PositiveSmallIntegerField(default=0)
    activo = models.BooleanField("visible en Nosotros", default=True)

    class Meta:
        ordering: ClassVar = ["orden", "anio", "pk"]

    def __str__(self) -> str:
        return f"{self.anio} · {self.titulo}"


class DestinoPregunta(models.TextChoices):
    TIENDA = "tienda", "Tienda"
    CATALOGO = "catalogo", "Catálogo"
    PEDIDOS = "pedidos", "Mis pedidos"
    MAYORISTA = "mayorista", "Solicitar cuenta mayorista"
    PORTAL = "portal", "Portal de empresas"
    CONTACTO = "contacto", "Contacto"


class PreguntaFrecuente(models.Model):
    pregunta = models.CharField(max_length=160)
    respuesta = models.TextField(max_length=1200)
    palabras_clave = models.CharField(max_length=300)
    destino = models.CharField(max_length=16, choices=DestinoPregunta.choices)
    orden = models.PositiveSmallIntegerField(default=0)
    activa = models.BooleanField(default=True)

    class Meta:
        ordering: ClassVar = ["orden", "pk"]

    def __str__(self) -> str:
        return self.pregunta


class ConsultaSinRespuesta(models.Model):
    fecha = models.DateField(unique=True)
    cantidad = models.PositiveIntegerField(default=0)

    def __str__(self) -> str:
        return f"{self.fecha}: {self.cantidad}"
