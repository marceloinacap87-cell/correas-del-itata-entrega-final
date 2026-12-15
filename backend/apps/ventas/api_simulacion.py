"""API del simulador de urgencias (CU-08, HU-26, 01_DISENO §7).

`POST /api/v1/simulaciones/` con `{"numero": <pedido>}` compara la cola habitual con un escenario
donde ese pedido tiene la prioridad más alta (`simular_urgencia`). No guarda nada: ni prioridades,
ni fechas, ni la bitácora. Devuelve los pedidos cuya fecha cambia, con su atraso, y un resumen.

Aplicar la urgencia con motivo se hace desde la página de simulación (`ventas:aplicar_urgencia`,
D-78): recalcula con la cola bloqueada y exige que la huella coincida con lo que se vio.
"""

import json
from typing import cast

from django.core.exceptions import ValidationError
from django.http import HttpRequest, JsonResponse
from django.urls import reverse
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_POST

from apps.comun.api import api_con_permiso, error_json
from apps.cuentas.models import Usuario
from apps.planificacion.evaluacion import ESTADOS_SIMULABLES, simular_urgencia

from .models import Pedido


def _numero(cuerpo: bytes) -> int | None:
    try:
        datos = json.loads(cuerpo or b"null")
    except (ValueError, UnicodeDecodeError):
        return None
    numero = datos.get("numero") if isinstance(datos, dict) else None
    # bool es subclase de int: {"numero": true} no es un pedido.
    if isinstance(numero, bool) or not isinstance(numero, int) or numero <= 0:
        return None
    return numero


@require_POST
@never_cache
@api_con_permiso("planificacion.simular_urgencias", "No tienes permiso para simular urgencias.")
def simulacion(request: HttpRequest) -> JsonResponse:
    usuario = request.user
    numero = _numero(request.body)
    if numero is None:
        return JsonResponse({"detalle": "Indica el número del pedido a simular."}, status=400)
    pedido = Pedido.objects.for_user(usuario).filter(numero=numero).first()
    # Un pedido ajeno y uno inexistente responden igual, como en el resto de las vistas.
    if pedido is None:
        return JsonResponse({"detalle": "No encontramos ese pedido."}, status=404)
    if pedido.estado not in ESTADOS_SIMULABLES:
        return JsonResponse(
            {"detalle": "Solo se pueden simular pedidos por evaluar o ya programados."},
            status=409,
        )
    try:
        impactos = simular_urgencia(usuario=cast(Usuario, usuario), numero=numero)
    except ValidationError as error:
        return error_json(error)

    afectados = [
        {
            "numero": fila.numero,
            "url": reverse("ventas:detalle", args=[fila.numero]),
            "simulado": fila.numero == numero,
            "fecha_base": fila.fecha_base.isoformat(),
            "fecha_urgente": fila.fecha_urgente.isoformat(),
            "cambio_dias": fila.cambio_dias,
            "fuera_de_fecha": fila.fuera_de_fecha,
        }
        for fila in impactos
    ]
    propio = next((fila for fila in impactos if fila.numero == numero), None)
    otros = [fila for fila in impactos if fila.numero != numero]
    return JsonResponse(
        {
            "numero": numero,
            "afectados": afectados,
            "resumen": {
                "atrasados": sum(fila.cambio_dias > 0 for fila in otros),
                "fuera_de_fecha": sum(fila.fuera_de_fecha for fila in otros),
                "adelanto_dias": -propio.cambio_dias if propio else 0,
            },
        }
    )
