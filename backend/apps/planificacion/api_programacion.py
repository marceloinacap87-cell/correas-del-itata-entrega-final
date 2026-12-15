"""API del Gantt del taller (HU-30, 01_DISENO §7).

`GET /api/v1/programacion/` devuelve lo mismo que calcula la plantilla `planificacion:gantt`
(`seguimiento.programacion_taller`): la carga real por estación y una barra por cada lote que el
motor de promesa programa para el saldo por fabricar, con su estado frente a la fecha
comprometida. El motor entrega el inicio (corte) y la entrega estimada de cada lote, no los
tramos por estación; por eso cada barra informa además la estación donde está hoy el trabajo
real del pedido, según los avances registrados.
"""

from datetime import date
from typing import Any

from django.http import HttpRequest, JsonResponse
from django.urls import reverse
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_safe

from apps.comun.api import api_con_permiso

from .seguimiento import FilaProgramacion, programacion_taller


def _estado(fila: FilaProgramacion, hoy: date) -> str:
    compromiso = fila.pedido.fecha
    if compromiso is not None and compromiso < hoy:
        return "atrasado"
    return "en_riesgo" if fila.en_riesgo else "en_plazo"


@require_safe
@never_cache
@api_con_permiso(
    "planificacion.configurar_taller", "No tienes permiso para ver la programación del taller."
)
def programacion(request: HttpRequest) -> JsonResponse:
    datos = programacion_taller()
    hoy = datos.hoy
    barras: list[dict[str, Any]] = []
    pedidos: list[dict[str, Any]] = []
    for fila in datos.filas:
        numero = fila.pedido.numero
        compromiso = fila.pedido.fecha
        estado = _estado(fila, hoy)
        atraso = (fila.fin - compromiso).days if compromiso else 0
        estacion = (
            {"nombre": fila.estacion.nombre, "en_curso": fila.estacion.en_curso}
            if fila.estacion
            else None
        )
        url = reverse("ventas:detalle", args=[numero])
        pedidos.append(
            {
                "numero": numero,
                "url": url,
                "inicio": fila.inicio.isoformat(),
                "entrega": fila.fin.isoformat(),
                "fecha_comprometida": compromiso.isoformat() if compromiso else None,
                "dias_atraso": max(atraso, 0),
                "estado": estado,
                "estacion": estacion,
                "correas": sum(lote.cantidad for lote in fila.lotes),
            }
        )
        for indice, lote in enumerate(fila.lotes, start=1):
            barras.append(
                {
                    "id": f"pedido-{numero}-lote-{indice}",
                    "pedido": numero,
                    "lote": indice,
                    "lotes": len(fila.lotes),
                    "producto": lote.producto,
                    "cantidad": lote.cantidad,
                    # Hora local de Santiago sin zona, como la calcula el motor.
                    "inicio": lote.inicio.replace(microsecond=0).isoformat(),
                    "entrega": lote.entrega.isoformat(),
                    "estado": estado,
                    "estacion": estacion,
                }
            )
    return JsonResponse(
        {
            "hoy": hoy.isoformat(),
            "error": datos.error,
            "limitado": datos.limitado,
            "estaciones": [
                {"nombre": nombre, "por_iniciar": pendientes, "en_curso": en_curso, "terminadas": t}
                for nombre, pendientes, en_curso, t in datos.cargas
            ],
            "pedidos": pedidos,
            "barras": barras,
            "atrasados": [
                {
                    "numero": pedido.numero,
                    "url": reverse("ventas:detalle", args=[pedido.numero]),
                    "fecha_comprometida": pedido.fecha_comprometida.isoformat(),
                }
                for pedido in datos.atrasados
                if pedido.fecha_comprometida
            ],
            "resumen": {
                "pedidos": len(pedidos),
                "en_riesgo": sum(p["estado"] == "en_riesgo" for p in pedidos),
                "atrasados": sum(p["estado"] == "atrasado" for p in pedidos),
            },
        }
    )
