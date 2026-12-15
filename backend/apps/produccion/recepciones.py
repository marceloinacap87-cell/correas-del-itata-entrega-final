"""Recepción de producto terminado en Bodega por lote (HU-106, T16.9 y T16.10)."""

from collections.abc import Iterable
from uuid import NAMESPACE_URL, UUID, uuid4, uuid5

from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction
from django.db.models import Sum

from apps.cuentas.models import Rol, Usuario
from apps.cuentas.services import MAX_MOTIVO, registrar
from apps.planificacion.models import Estacion

from .models import (
    Defecto,
    EstadoProduccion,
    Lote,
    MotivoDiferenciaRecepcion,
    RecepcionLote,
    RegistroAvance,
    ResolucionDefecto,
    TipoAvance,
)


def terminadas_por_lote(lotes: Iterable[Lote]) -> dict[int, int]:
    """Correas terminadas en la última estación activa para cada lote, sin N+1."""
    lista = list(lotes)
    if not lista:
        return {}
    lote_ids = [lote.pk for lote in lista]
    ultima_estacion = (
        Estacion.objects.filter(activa=True).order_by("-orden").values_list("pk", flat=True).first()
    )
    avances: dict[int, int] = {}
    if ultima_estacion is not None:
        for fila in (
            RegistroAvance.objects.filter(
                lote_id__in=lote_ids,
                estacion_id=ultima_estacion,
                tipo=TipoAvance.TERMINO,
            )
            .values("lote_id")
            .annotate(total=Sum("cantidad"))
        ):
            avances[fila["lote_id"]] = int(fila["total"] or 0)
    resultado: dict[int, int] = {}
    for lote in lista:
        if lote.pk in avances:
            resultado[lote.pk] = min(avances[lote.pk], lote.cantidad)
        elif lote.estado == EstadoProduccion.TERMINADO:
            resultado[lote.pk] = lote.cantidad
        else:
            resultado[lote.pk] = 0
    return resultado


def terminadas_lote(lote: Lote) -> int:
    """Cantidad de correas terminadas en taller para un lote."""
    return terminadas_por_lote([lote]).get(lote.pk, 0)


def recibidas_por_lote(lotes: Iterable[Lote]) -> dict[int, int]:
    """Cantidad neta recibida conforme en Bodega por lote, en una sola consulta."""
    lista = list(lotes)
    if not lista:
        return {}
    lote_ids = [lote.pk for lote in lista]
    sumas = {
        fila["lote_id"]: max(0, int(fila["total"] or 0))
        for fila in RecepcionLote.objects.filter(lote_id__in=lote_ids)
        .values("lote_id")
        .annotate(total=Sum("conformes"))
    }
    return {lote.pk: sumas.get(lote.pk, 0) for lote in lista}


def recibidas_conformes(lote: Lote) -> int:
    """Total acumulado de correas recibidas conformes en Bodega para un lote (CA-106.3)."""
    total = RecepcionLote.objects.filter(lote=lote).aggregate(total=Sum("conformes", default=0))[
        "total"
    ]
    return max(0, int(total or 0))


def _estacion_recepcion(lote: Lote) -> Estacion:
    ultima = Estacion.objects.filter(activa=True).order_by("-orden").first()
    if ultima is not None:
        return ultima
    cualquiera = Estacion.objects.order_by("-orden").first()
    if cualquiera is not None:
        return cualquiera
    estacion, _ = Estacion.objects.get_or_create(
        nombre="Control de término",
        defaults={"orden": 99, "activa": True},
    )
    return estacion


def recibir_lote(
    *,
    usuario: Usuario,
    lote_id: int,
    conformes: int,
    diferencia: int = 0,
    motivo_diferencia: str = "",
    motivo: str = "",
    corrige_id: int | None = None,
    clave: UUID,
) -> RecepcionLote:
    """Registra una recepción (o corrección con motivo) de correas terminadas en Bodega (HU-106)."""
    if not getattr(usuario, "is_active", False) or not usuario.has_perm("produccion.recibir_lote"):
        raise PermissionDenied("No tienes permiso para recibir producto terminado en bodega.")

    motivo_limpio = (motivo or "").strip()[:MAX_MOTIVO]
    motivo_dif = (motivo_diferencia or "").strip()
    if motivo_dif and motivo_dif not in MotivoDiferenciaRecepcion.values:
        raise ValidationError("El motivo de la diferencia debe ser faltante o defecto.")

    with transaction.atomic():
        lote = Lote.objects.select_for_update().select_related("orden__pedido").get(pk=lote_id)
        existente = RecepcionLote.objects.filter(clave=clave).first()
        if existente is not None:
            if (
                existente.lote_id != lote.pk
                or existente.conformes != conformes
                or existente.diferencia != diferencia
                or existente.motivo_diferencia != motivo_dif
                or existente.corrige_id != corrige_id
            ):
                raise ValidationError("Esta clave ya fue utilizada en otra recepción de lote.")
            return existente

        corrige: RecepcionLote | None = None
        if corrige_id is not None:
            corrige = RecepcionLote.objects.filter(pk=corrige_id, lote=lote).first()
            if corrige is None:
                raise ValidationError("La recepción a corregir no pertenece a este lote.")
            if not motivo_limpio:
                raise ValidationError("Indica el motivo de la corrección de la recepción.")
            if conformes == 0 and diferencia == 0:
                raise ValidationError("La corrección debe ajustar las conformes o la diferencia.")
        else:
            if conformes < 0 or diferencia < 0 or (conformes == 0 and diferencia == 0):
                raise ValidationError(
                    "Indica una cantidad recibida conforme o una diferencia positiva."
                )
            if diferencia > 0 and not motivo_dif:
                raise ValidationError(
                    "Indica si la diferencia corresponde a un faltante o a un defecto."
                )
            if diferencia == 0:
                motivo_dif = ""

        terminadas = terminadas_lote(lote)
        if terminadas <= 0:
            raise ValidationError("El lote aún no tiene correas terminadas para recibir en bodega.")

        acumulado = RecepcionLote.objects.filter(lote=lote).aggregate(
            conf=Sum("conformes", default=0),
            dif=Sum("diferencia", default=0),
        )
        nuevo_conf = int(acumulado["conf"] or 0) + conformes
        nuevo_dif = int(acumulado["dif"] or 0) + diferencia
        if nuevo_conf < 0 or nuevo_dif < 0:
            raise ValidationError("El saldo acumulado de la recepción no puede quedar negativo.")
        if nuevo_conf + nuevo_dif > terminadas:
            raise ValidationError(
                f"La recepción supera las {terminadas} correas terminadas del lote."
            )

        defecto: Defecto | None = None
        if diferencia > 0 and motivo_dif == MotivoDiferenciaRecepcion.DEFECTO:
            estacion = _estacion_recepcion(lote)
            causa = (motivo_limpio or "Defecto detectado al recibir en bodega")[:50]
            defecto = Defecto.objects.create(
                lote=lote,
                estacion=estacion,
                usuario=usuario,
                clave_cliente=uuid5(NAMESPACE_URL, f"recepcion-defecto:{clave}"),
                causa=causa,
                cantidad=diferencia,
                resolucion=ResolucionDefecto.REPARAR,
            )
            registrar(
                usuario,
                "registrar_defecto",
                defecto,
                f"{causa} · recepción bodega · {diferencia} correas"[:MAX_MOTIVO],
            )

        recepcion = RecepcionLote.objects.create(
            lote=lote,
            usuario=usuario,
            rol=getattr(usuario, "rol", "") or "",
            conformes=conformes,
            diferencia=diferencia,
            motivo_diferencia=motivo_dif,
            defecto=defecto,
            motivo=motivo_limpio,
            corrige=corrige,
            clave=clave,
        )
        resumen = f"{conformes} conformes"
        if diferencia:
            etiqueta = (
                MotivoDiferenciaRecepcion(motivo_dif).label.lower() if motivo_dif else "diferencia"
            )
            resumen = f"{resumen}, {diferencia} con {etiqueta}"
        if corrige is not None:
            resumen = f"Corrección #{corrige.pk} ({resumen}): {motivo_limpio}"
        elif motivo_limpio:
            resumen = f"{resumen}. {motivo_limpio}"
        registrar(usuario, "recibir_lote", lote, motivo=resumen[:MAX_MOTIVO])
        return recepcion


def lote_recibido(
    lote: Lote,
    *,
    usuario: Usuario | None = None,
    conformes: int | None = None,
) -> RecepcionLote:
    """Fábrica para registrar la recepción conforme de un lote terminado en pruebas (T16.10)."""
    if usuario is None:
        usuario = (
            Usuario.objects.filter(rol__in=(Rol.JEFE_BODEGA, Rol.DUENO), is_active=True)
            .order_by("pk")
            .first()
            or lote.orden.creada_por
        )
    cantidad = conformes if conformes is not None else (terminadas_lote(lote) or lote.cantidad)
    return RecepcionLote.objects.create(
        lote=lote,
        usuario=usuario,
        rol=getattr(usuario, "rol", "") or Rol.JEFE_BODEGA,
        conformes=cantidad,
        diferencia=0,
        clave=uuid4(),
    )
