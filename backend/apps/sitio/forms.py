"""Formulario de la configuración del sitio (HU-60), agrupado en secciones."""

from typing import Any, ClassVar

from django import forms

from .archivos import MAX_BYTES_IMAGEN, MAX_BYTES_VIDEO, MB
from .models import E164, ConfiguracionSitio, HitoHistoria, PreguntaFrecuente, normalizar_telefono
from .services import CAMPOS_TEXTO

# (identificador, título, campos) para mostrar el formulario por secciones.
SECCIONES: list[tuple[str, str, tuple[str, ...]]] = [
    ("contacto", "Contacto", ("whatsapp", "telefono", "correo_contacto")),
    ("redes", "Redes sociales", ("instagram", "otras_redes")),
    ("ubicacion", "Ubicación y horario", ("direccion", "comuna", "region", "horario")),
    (
        "portada",
        "Portada",
        (
            "portada_titulo",
            "portada_lema",
            "portada_imagen_archivo",
            "quitar_portada_imagen",
            "portada_imagen_alt",
            "portada_video_archivo",
            "quitar_portada_video",
        ),
    ),
    (
        "nosotros",
        "Nosotros",
        (
            "nosotros_titulo",
            "nosotros_texto",
            "historia_texto",
            "nosotros_imagen_archivo",
            "quitar_nosotros_imagen",
            "nosotros_imagen_alt",
        ),
    ),
    ("pie", "Pie de página", ("pie_texto",)),
    ("legales", "Páginas legales", ("politica_privacidad", "terminos_venta")),
    ("estado", "Estado de los datos", ("es_prueba",)),
]

AYUDA_FORMATO = (
    "Formato simple: deja una línea en blanco entre párrafos, ## al inicio para un título, "
    "- para una lista y **texto** para negrita. No se acepta HTML."
)


class ConfiguracionForm(forms.ModelForm):  # type: ignore[type-arg]
    """Campos de texto de la configuración, los archivos nuevos y el motivo del cambio."""

    portada_imagen_archivo = forms.FileField(
        label="Imagen de portada nueva",
        required=False,
        help_text=f"JPEG, PNG o WebP de hasta {MAX_BYTES_IMAGEN // MB} MB. Se usa si no hay "
        "video o mientras el video carga.",
        widget=forms.ClearableFileInput(attrs={"accept": "image/jpeg,image/png,image/webp"}),
    )
    quitar_portada_imagen = forms.BooleanField(label="Quitar la imagen de portada", required=False)
    portada_video_archivo = forms.FileField(
        label="Video de portada nuevo",
        required=False,
        help_text=f"MP4 de hasta {MAX_BYTES_VIDEO // MB} MB, sin audio, de 10 a 20 segundos. Se "
        "guarda tal cual: expórtalo ya optimizado para la web.",
        widget=forms.ClearableFileInput(attrs={"accept": "video/mp4"}),
    )
    quitar_portada_video = forms.BooleanField(label="Quitar el video de portada", required=False)
    nosotros_imagen_archivo = forms.FileField(
        label="Imagen de Nosotros nueva",
        required=False,
        help_text=f"JPEG, PNG o WebP de hasta {MAX_BYTES_IMAGEN // MB} MB.",
        widget=forms.ClearableFileInput(attrs={"accept": "image/jpeg,image/png,image/webp"}),
    )
    quitar_nosotros_imagen = forms.BooleanField(
        label="Quitar la imagen de Nosotros", required=False
    )
    motivo = forms.CharField(
        label="Motivo del cambio",
        max_length=120,
        help_text="Por ejemplo: nuevo horario de verano. Queda en la bitácora.",
    )

    class Meta:
        model = ConfiguracionSitio
        fields: ClassVar = list(CAMPOS_TEXTO)
        widgets: ClassVar = {
            "otras_redes": forms.Textarea(attrs={"rows": 3}),
            "horario": forms.Textarea(attrs={"rows": 3}),
            "nosotros_texto": forms.Textarea(attrs={"rows": 8}),
            "historia_texto": forms.Textarea(attrs={"rows": 8}),
            "politica_privacidad": forms.Textarea(attrs={"rows": 14}),
            "terminos_venta": forms.Textarea(attrs={"rows": 14}),
            "whatsapp": forms.TextInput(attrs={"inputmode": "tel", "autocomplete": "tel"}),
            "telefono": forms.TextInput(attrs={"inputmode": "tel", "autocomplete": "tel"}),
        }
        help_texts: ClassVar = {
            "whatsapp": "Con código de país, por ejemplo +56 9 8957 4974.",
            "telefono": "Con código de país, por ejemplo +56 9 8957 4974.",
            "instagram": "Solo el usuario, sin @. Por ejemplo: talabarteria_chillan.",
            "nosotros_texto": AYUDA_FORMATO,
            "historia_texto": AYUDA_FORMATO,
            "politica_privacidad": (
                "Borrador inicial. Las versiones públicas aprobadas se publican desde "
                "Gestión de privacidad; editar aquí no reemplaza una versión publicada."
            ),
            "terminos_venta": AYUDA_FORMATO,
        }

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        # Se aceptan números con espacios o guiones: se normalizan antes de validar.
        for campo in ("whatsapp", "telefono"):
            self.fields[campo].widget.attrs["placeholder"] = "+56 9 8957 4974"
            self.fields[campo].validators = []
            self.fields[campo].max_length = 25  # type: ignore[attr-defined]
            self.fields[campo].widget.attrs["maxlength"] = 25

    def _normalizar(self, campo: str) -> str:
        valor = normalizar_telefono(self.cleaned_data.get(campo, ""))
        if not valor:
            return valor
        E164(valor)
        return valor

    def clean_whatsapp(self) -> str:
        return self._normalizar("whatsapp")

    def clean_telefono(self) -> str:
        return self._normalizar("telefono")

    def clean_instagram(self) -> str:
        return str(self.cleaned_data.get("instagram", "")).strip().lstrip("@")

    def secciones(self) -> list[tuple[str, str, list[forms.BoundField]]]:
        """Las secciones del formulario con sus campos ya ligados, para la plantilla."""
        return [(ident, titulo, [self[c] for c in campos]) for ident, titulo, campos in SECCIONES]

    def archivos(self) -> dict[str, Any]:
        datos = self.cleaned_data
        return {
            "portada_imagen": datos.get("portada_imagen_archivo"),
            "portada_video": datos.get("portada_video_archivo"),
            "nosotros_imagen": datos.get("nosotros_imagen_archivo"),
        }

    def quitar(self) -> set[str]:
        datos = self.cleaned_data
        return {
            campo
            for campo in ("portada_imagen", "portada_video", "nosotros_imagen")
            if datos.get(f"quitar_{campo}")
        }


class HitoHistoriaForm(forms.ModelForm):
    motivo = forms.CharField(label="Motivo del cambio", max_length=120)

    class Meta:
        model = HitoHistoria
        fields = ("anio", "titulo", "texto", "orden", "activo")
        help_texts: ClassVar = {"texto": AYUDA_FORMATO}


class PreguntaFrecuenteForm(forms.ModelForm):
    class Meta:
        model = PreguntaFrecuente
        fields = ("pregunta", "respuesta", "palabras_clave", "destino", "orden", "activa")
        widgets: ClassVar = {"respuesta": forms.Textarea(attrs={"rows": 4})}
        help_texts: ClassVar = {
            "respuesta": "Remite a la página que informa el precio o el plazo vigente.",
            "palabras_clave": "Incluye palabras que usaría un visitante al escribir la consulta.",
        }


class UmbralPreguntasForm(forms.Form):
    preguntas_umbral = forms.IntegerField(label="Puntaje mínimo", min_value=1, max_value=30)
