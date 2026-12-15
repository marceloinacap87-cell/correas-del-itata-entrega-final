"""Servicio de la configuración del sitio (HU-60): un solo punto de escritura, con bitácora."""

from typing import Any

from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction
from django.utils import timezone

from apps.cuentas.services import MAX_MOTIVO, registrar

from .archivos import borrar_archivo, borrar_archivos, etiqueta, guardar_video, procesar_imagen
from .models import ConfiguracionSitio, normalizar_telefono

PERMISO = "sitio.configurar_sitio"
CARPETA = "sitio"

# Campos de archivo y cómo se procesa cada uno.
IMAGENES = ("portada_imagen", "nosotros_imagen")
VIDEOS = ("portada_video",)
CAMPOS_TEXTO = (
    "whatsapp",
    "telefono",
    "correo_contacto",
    "instagram",
    "otras_redes",
    "direccion",
    "comuna",
    "region",
    "horario",
    "portada_titulo",
    "portada_lema",
    "portada_imagen_alt",
    "nosotros_titulo",
    "nosotros_texto",
    "historia_texto",
    "nosotros_imagen_alt",
    "pie_texto",
    "politica_privacidad",
    "terminos_venta",
    "es_prueba",
)


def _etiqueta(campo: str) -> str:
    return etiqueta(ConfiguracionSitio, campo)


def _limpiar(campo: str, valor: Any) -> Any:
    if campo in {"whatsapp", "telefono"}:
        return normalizar_telefono(str(valor or ""))
    if campo == "instagram":
        return str(valor or "").strip().lstrip("@")
    if isinstance(valor, str):
        return valor.replace("\r\n", "\n").strip()
    return valor


def guardar_configuracion(
    *,
    usuario: Any,
    datos: dict[str, Any],
    motivo: str,
    archivos: dict[str, Any] | None = None,
    quitar: set[str] | None = None,
) -> ConfiguracionSitio:
    """Guarda los cambios de la configuración y registra en la bitácora qué cambió.

    `datos` trae los campos de texto (solo se cambian los presentes), `archivos` las imágenes
    o el video nuevos y `quitar` los archivos que se eliminan. Las imágenes se validan y
    recodifican antes de abrir la transacción; los archivos reemplazados se borran al confirmar.
    """
    if not usuario.has_perm(PERMISO):
        raise PermissionDenied("No tienes permiso para configurar el sitio.")
    motivo = (motivo or "").strip()
    if not motivo:
        raise ValidationError({"motivo": "Indica el motivo del cambio: queda en la bitácora."})
    archivos = {campo: a for campo, a in (archivos or {}).items() if a}
    quitar = set(quitar or ()) - set(archivos)
    desconocidos = (set(archivos) | quitar) - set(IMAGENES) - set(VIDEOS)
    if desconocidos:
        raise ValueError(f"Campos de archivo desconocidos: {sorted(desconocidos)}")

    nuevos: dict[str, str] = {}
    try:
        for campo, archivo in archivos.items():
            try:
                if campo in IMAGENES:
                    nuevos[campo] = procesar_imagen(archivo, CARPETA, con_miniatura=False).imagen
                else:
                    nuevos[campo] = guardar_video(archivo, CARPETA)
            except ValidationError as error:
                raise ValidationError({campo: error.messages}) from error
        with transaction.atomic():
            ConfiguracionSitio.vigente()
            configuracion = ConfiguracionSitio.objects.select_for_update().get(pk=1)
            cambiados: list[str] = []
            for campo in CAMPOS_TEXTO:
                if campo not in datos:
                    continue
                valor = _limpiar(campo, datos[campo])
                if getattr(configuracion, campo) != valor:
                    setattr(configuracion, campo, valor)
                    cambiados.append(campo)
            reemplazados: list[str] = []
            for campo in (*IMAGENES, *VIDEOS):
                anterior = getattr(configuracion, campo).name or ""
                if campo in nuevos:
                    setattr(configuracion, campo, nuevos[campo])
                elif campo in quitar and anterior:
                    setattr(configuracion, campo, "")
                else:
                    continue
                cambiados.append(campo)
                if anterior:
                    reemplazados.append(anterior)
            if not cambiados:
                for ruta in nuevos.values():
                    borrar_archivo(ruta)
                return configuracion
            configuracion.full_clean()
            configuracion.actualizado_en = timezone.now()
            configuracion.actualizado_por = usuario
            configuracion.save()
            detalle = "cambió " + ", ".join(_etiqueta(c) for c in cambiados)
            texto = f"{motivo} ({detalle})"
            if len(texto) > MAX_MOTIVO:
                texto = texto[: MAX_MOTIVO - 1] + "…"
            registrar(usuario, "configurar_sitio", configuracion, texto)
            transaction.on_commit(lambda: borrar_archivos(reemplazados))
    except Exception:
        for ruta in nuevos.values():
            borrar_archivo(ruta)
        raise
    return configuracion
