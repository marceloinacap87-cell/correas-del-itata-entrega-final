"""Aplicar una urgencia simulada (CU-08, HU-26; queda construido el pendiente de D-36).

La simulación (`evaluacion.simular_urgencia`) no guarda nada. Aplicarla es una decisión del dueño:

- el pedido urgente pasa a la prioridad más alta de la cola;
- si ya estaba programado, su fecha comprometida pasa a la fecha simulada; si aún se evalúa,
  la fecha simulada queda como fecha sugerida para la propuesta;
- cada pedido que la urgencia deja «Fuera de fecha» recibe como fecha comprometida la nueva fecha
  simulada; los atrasados que siguen dentro de su compromiso lo conservan;
- cada cambio queda en la bitácora con el motivo, y se avisa a los clientes cuya fecha cambia.

Se aplica exactamente lo que el dueño vio: la huella de la tabla simulada debe coincidir con la
que se recalcula al aplicar, con la cola bloqueada. Si la cola cambió, se pide volver a simular.
La clave de la operación evita aplicarla dos veces (RN-06).
"""

import hashlib
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date
from uuid import UUID

from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction
from django.db.models import Q

from apps.cuentas.models import Bitacora, Usuario
from apps.cuentas.services import registrar
from apps.ventas.models import Pedido

from .evaluacion import (
    ESTADOS_EVALUABLES,
    ESTADOS_PROGRAMADOS,
    ImpactoUrgencia,
    _armar_plan,
    comparar_urgencia,
)

ACCION = "aplicar_urgencia"
MAX_MOTIVO = 140


@dataclass(frozen=True)
class CambioUrgencia:
    numero: int
    campo: str  # "fecha_comprometida", "fecha_sugerida" o "" si conserva su fecha
    anterior: date | None
    nueva: date | None


@dataclass(frozen=True)
class ResultadoUrgencia:
    numero: int
    prioridad: int
    cambios: tuple[CambioUrgencia, ...]
    repetida: bool = False


def huella(impactos: Sequence[ImpactoUrgencia]) -> str:
    """Resumen de la tabla simulada: pedido, fecha base y fecha con urgencia."""
    texto = ";".join(
        f"{fila.numero}:{fila.fecha_base:%Y%m%d}:{fila.fecha_urgente:%Y%m%d}"
        for fila in sorted(impactos, key=lambda fila: fila.numero)
    )
    return hashlib.sha256(texto.encode()).hexdigest()[:32]


def _texto_aviso(numero: int, anterior: date | None, nueva: date, urgente: bool) -> tuple[str, str]:
    if urgente:
        return (
            f"Nueva fecha de entrega del pedido {numero}",
            f"Priorizamos tu pedido N° {numero} en el taller. La nueva fecha de entrega es el "
            f"{nueva:%d-%m-%Y}.",
        )
    desde = f" (antes {anterior:%d-%m-%Y})" if anterior else ""
    return (
        f"Cambio de fecha de entrega del pedido {numero}",
        f"Por una reprogramación del taller, la fecha de entrega de tu pedido N° {numero} pasa al "
        f"{nueva:%d-%m-%Y}{desde}. Disculpa las molestias; si necesitas conversarlo, responde "
        "este mensaje.",
    )


@transaction.atomic
def aplicar_urgencia(
    *, usuario: Usuario, numero: int, huella_vista: str, motivo: str, clave: UUID
) -> ResultadoUrgencia:
    if not usuario.has_perm("planificacion.aplicar_urgencias"):
        raise PermissionDenied
    motivo = motivo.strip()
    if not 1 <= len(motivo) <= MAX_MOTIVO:
        raise ValidationError("Indica el motivo de la urgencia (hasta 140 caracteres).")
    pedido = Pedido.objects.for_user(usuario).get(numero=numero)
    marca = f"[{clave}]"
    if Bitacora.objects.filter(
        accion=ACCION, entidad_id=pedido.pk, motivo__startswith=marca
    ).exists():
        return ResultadoUrgencia(numero, pedido.prioridad, (), repetida=True)
    # Bloquea toda la cola en orden de pk (el mismo orden de las reservas) antes de recalcular.
    bloqueados = {
        p.numero: p
        for p in Pedido.objects.select_for_update()
        .filter(Q(estado__in=ESTADOS_PROGRAMADOS) | Q(pk=pedido.pk))
        .order_by("pk")
    }
    pedido = bloqueados[numero]
    impactos, prioridad = comparar_urgencia(_armar_plan(pedido, simulacion=True), numero)
    if huella(impactos) != huella_vista:
        raise ValidationError(
            "La cola del taller cambió desde la simulación. Vuelve a simular antes de aplicarla."
        )

    from apps.ventas.cambios import _preparar_aviso  # evita la importación circular

    # La simulación compara contra la cola programada; al aplicar, la prioridad también queda sobre
    # los pedidos que todavía se evalúan, para que la urgencia siga primera cuando entren a la cola.
    abiertos = Pedido.objects.filter(estado__in=(*ESTADOS_EVALUABLES, *ESTADOS_PROGRAMADOS))
    prioridad = max(
        prioridad,
        1 + max(abiertos.exclude(pk=pedido.pk).values_list("prioridad", flat=True), default=0),
    )
    cambios = []
    pedido.prioridad = prioridad
    pedido.save(update_fields=["prioridad"])
    registrar(usuario, ACCION, pedido, f"{marca} Prioridad {prioridad}. {motivo}"[:200])
    for fila in impactos:
        afectado = bloqueados[fila.numero]
        urgente = fila.numero == numero
        if urgente and afectado.estado not in ESTADOS_PROGRAMADOS:
            campo = "fecha_sugerida"
        elif urgente or fila.fuera_de_fecha:
            campo = "fecha_comprometida"
        else:
            cambios.append(CambioUrgencia(fila.numero, "", afectado.fecha_comprometida, None))
            continue
        anterior = getattr(afectado, campo)
        cambios.append(CambioUrgencia(fila.numero, campo, anterior, fila.fecha_urgente))
        if anterior == fila.fecha_urgente:
            continue
        setattr(afectado, campo, fila.fecha_urgente)
        afectado.save(update_fields=[campo])
        detalle = f"{anterior or 'sin fecha'} → {fila.fecha_urgente}"
        registrar(
            usuario,
            "reprogramar_por_urgencia" if not urgente else "fecha_por_urgencia",
            afectado,
            f"Urgencia del pedido {numero}: {detalle}. {motivo}"[:200],
        )
        if campo == "fecha_comprometida":
            asunto, texto = _texto_aviso(fila.numero, anterior, fila.fecha_urgente, urgente)
            _preparar_aviso(usuario, afectado, asunto, texto)
    return ResultadoUrgencia(numero, prioridad, tuple(cambios))
