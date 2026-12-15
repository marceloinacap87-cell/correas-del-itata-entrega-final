"""API del evaluador de pedidos (CU-04 a CU-06, 01_DISENO §7).

`POST /api/v1/pedidos/<numero>/evaluacion/` ejecuta el motor de promesa sobre la cola actual y
devuelve fecha, factor limitante, faltantes, alternativas, margen y cupo. No guarda nada: ni la
fecha sugerida, ni el estado del pedido, ni la bitácora. Guardar la fecha sigue siendo el POST de
`ventas:evaluar`, y aprobar y reservar sigue siendo `ventas:decidir_propuesta`.
"""

from decimal import Decimal
from typing import Any

from django.core.exceptions import ValidationError
from django.http import HttpRequest, JsonResponse
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_POST

from apps.comun.api import api_con_permiso, error_json
from apps.comun.montos import entero_clp
from apps.planificacion.alternativas import comparar_alternativas
from apps.planificacion.evaluacion import ESTADOS_EVALUABLES, explicar_limitante

from .credito import revisar_credito
from .models import Pedido


def _cantidad(valor: Decimal) -> str:
    """Cantidad de material sin ceros de relleno ("5.81", "12")."""
    return format(valor.normalize(), "f")


@require_POST
@never_cache
@api_con_permiso("ventas.evaluar_pedido", "No tienes permiso para evaluar pedidos.")
def evaluacion(request: HttpRequest, numero: int) -> JsonResponse:
    usuario = request.user
    pedido = (
        Pedido.objects.for_user(usuario).select_related("cliente").filter(numero=numero).first()
    )
    # Un pedido ajeno y uno inexistente responden igual, como en el resto de las vistas.
    if pedido is None or not usuario.has_perm("ventas.ver_pedido", pedido):
        return JsonResponse({"detalle": "No encontramos ese pedido."}, status=404)
    if pedido.estado not in ESTADOS_EVALUABLES:
        return JsonResponse(
            {"detalle": "Solo se pueden evaluar pedidos pendientes o ya evaluados."}, status=409
        )
    try:
        comparacion = comparar_alternativas(pedido)
    except ValidationError as error:
        return error_json(error)

    ver_costos = usuario.has_perm("cuentas.ver_costos")
    solicitada = pedido.fecha_solicitada
    faltantes = [
        {
            "codigo": fila.material.codigo,
            "nombre": fila.material.nombre,
            "unidad": fila.material.unidad,
            "faltante": _cantidad(fila.faltante),
            "a_comprar": fila.a_comprar,
        }
        for fila in comparacion.materiales.lineas
        if fila.faltante > 0
    ]
    alternativas = [
        {
            "proveedor": compra.proveedor,
            "material": compra.material,
            "cantidad": _cantidad(compra.cantidad),
            "fecha": compra.fecha.isoformat(),
            "dias_antes": (comparacion.fecha_base - compra.fecha).days,
            **({"costo_neto": entero_clp(compra.costo_neto)} if ver_costos else {}),
        }
        for compra in comparacion.compras
    ]
    datos: dict[str, Any] = {
        "numero": pedido.numero,
        "fecha_entrega": comparacion.fecha_base.isoformat(),
        "fecha_solicitada": solicitada.isoformat() if solicitada else None,
        # Propuesta guardada con "Evaluar fecha de entrega", que prellena la aprobación.
        "fecha_sugerida": pedido.fecha_sugerida.isoformat() if pedido.fecha_sugerida else None,
        "holgura_dias": (solicitada - comparacion.fecha_base).days if solicitada else None,
        "limitante": {
            "codigo": comparacion.limitante,
            "explicacion": explicar_limitante(
                comparacion.limitante, comparacion.inicio_por_carga, comparacion.nombre_recurso
            ),
        },
        "faltantes": faltantes,
        "alternativas": alternativas,
        "entrega_parcial": {
            "correas": comparacion.entrega_parcial,
            "total": comparacion.total_pendiente,
        }
        if solicitada and comparacion.fecha_base > solicitada
        else None,
        "margen": None,
        "credito": None,
    }
    if ver_costos:
        datos["margen"] = {
            "ingreso_neto": entero_clp(comparacion.ingreso_neto),
            "costo_material": entero_clp(comparacion.costo_material)
            if comparacion.costo_material is not None
            else None,
            "margen": entero_clp(comparacion.margen) if comparacion.margen is not None else None,
        }
        credito = revisar_credito(pedido)
        if credito is not None:
            datos["credito"] = {
                "cupo": entero_clp(credito.cupo),
                "comprometido": entero_clp(credito.comprometido),
                "pedido": entero_clp(credito.pedido),
                "excede": credito.excede,
            }
    return JsonResponse(datos)
