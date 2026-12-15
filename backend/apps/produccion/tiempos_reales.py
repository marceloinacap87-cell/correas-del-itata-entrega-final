"""Agrupa avances en tandas cerradas para medir tiempos observados."""

from collections import defaultdict
from dataclasses import dataclass
from datetime import datetime, timedelta
from decimal import Decimal

from django.db.models import QuerySet
from django.utils import timezone

from .models import Defecto, EventoTaller, RegistroAvance, ResolucionDefecto, TipoAvance


@dataclass(frozen=True)
class Tanda:
    lote_id: int
    estacion_id: int
    usuario_id: int
    inicio: datetime
    fin: datetime
    minutos: Decimal
    cantidad: int
    descartadas: int


def tandas(avances: QuerySet[RegistroAvance], defectos: QuerySet[Defecto]) -> list[Tanda]:
    entradas = list(avances.order_by("ocurrido_en", "pk"))
    descartes = list(defectos.filter(resolucion=ResolucionDefecto.DESCARTAR))
    eventos: list[RegistroAvance | Defecto] = [*entradas, *descartes]
    claves = [fila.clave_cliente for fila in eventos]
    dispositivo = dict(
        EventoTaller.objects.filter(
            clave_cliente__in=claves, ocurrido_dispositivo__isnull=False
        ).values_list("clave_cliente", "ocurrido_dispositivo")
    )
    eventos.sort(key=lambda fila: (fila.ocurrido_en, fila.pk))
    abiertos: dict[tuple[int, int], tuple[datetime, int, int, int, int]] = {}
    cerradas = []
    for fila in eventos:
        clave = (fila.lote_id, fila.estacion_id)
        fecha = dispositivo.get(fila.clave_cliente) or fila.ocurrido_en
        if isinstance(fila, RegistroAvance) and fila.tipo == TipoAvance.INICIO:
            abiertos[clave] = fecha, fila.cantidad, fila.cantidad, 0, fila.usuario_id
        elif clave in abiertos:
            inicio, cantidad, pendientes, perdidas, usuario_id = abiertos[clave]
            pendientes -= fila.cantidad
            perdidas += fila.cantidad if isinstance(fila, Defecto) else 0
            if pendientes > 0:
                abiertos[clave] = inicio, cantidad, pendientes, perdidas, usuario_id
            else:
                del abiertos[clave]
                # Una tanda que cruza un día contiene una pausa sin medida fiable.
                if (
                    pendientes == 0
                    and fecha > inicio
                    and timezone.localdate(fecha) == timezone.localdate(inicio)
                ):
                    microsegundos = (fecha - inicio) // timedelta(microseconds=1)
                    cerradas.append(
                        Tanda(
                            *clave,
                            usuario_id,
                            inicio,
                            fecha,
                            Decimal(microsegundos) / 60_000_000,
                            cantidad,
                            perdidas,
                        )
                    )
    return cerradas


def minutos_observados(filas: list[Tanda], *, por_persona: bool = False) -> dict[int, Decimal]:
    """Une intervalos solapados por estación o persona."""
    agrupadas: dict[int, list[tuple[datetime, datetime]]] = defaultdict(list)
    for fila in filas:
        agrupadas[fila.usuario_id if por_persona else fila.estacion_id].append(
            (fila.inicio, fila.fin)
        )
    resultado = {}
    for estacion, intervalos in agrupadas.items():
        orden = sorted(intervalos)
        inicio, fin = orden[0]
        minutos = Decimal(0)
        for siguiente_inicio, siguiente_fin in orden[1:]:
            if siguiente_inicio > fin:
                minutos += Decimal(str((fin - inicio).total_seconds())) / 60
                inicio, fin = siguiente_inicio, siguiente_fin
            else:
                fin = max(fin, siguiente_fin)
        resultado[estacion] = minutos + Decimal(str((fin - inicio).total_seconds())) / 60
    return resultado
