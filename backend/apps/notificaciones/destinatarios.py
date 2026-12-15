"""Destinatarios de un evento según rol responsable, área y referencias de negocio."""

from typing import Any

from django.db import models

from apps.cuentas.models import AsignacionRol, Rol, Usuario

from .catalogo import TIPOS
from .models import AREAS_POR_ROL


def _destinatarios(datos: dict[str, Any]) -> list[dict[str, Any]]:
    from apps.flujo.responsables import responsable_de
    from apps.planificacion.models import TiempoEstandar
    from apps.produccion.models import Lote
    from apps.tienda.models import EncargoTienda
    from apps.ventas.models import Pedido

    definicion = TIPOS[datos["tipo"]]
    if definicion.rol_destino is not None:
        roles = [responsable_de(definicion.rol_destino)]
    else:
        area = definicion.area
        roles = list(
            dict.fromkeys(
                [
                    Rol.DUENO,
                    *(responsable_de(rol) for rol, areas in AREAS_POR_ROL.items() if area in areas),
                ]
            )
        )
    asignaciones = AsignacionRol.objects.filter(
        rol__in=roles, revocado_en__isnull=True, usuario__is_active=True
    ).values_list("usuario_id", "rol")
    destinatarios = set(asignaciones)
    filtro = models.Q(pk__in=[])
    if not TIPOS[datos["tipo"]].interna:
        if datos.get("pedido_id"):
            pedido = Pedido.objects.get(pk=datos["pedido_id"])
            cuentas = EncargoTienda.objects.filter(pago__pedido=pedido).values("usuario_id")
            filtro |= models.Q(pk__in=cuentas)
            if pedido.canal != "tienda":
                filtro |= models.Q(rol=Rol.CLIENTE_EMPRESA, cliente_id=pedido.cliente_id)
        if datos.get("lote_id"):
            lote = Lote.objects.select_related("linea_pedido__variante").get(pk=datos["lote_id"])
            responsables = TiempoEstandar.objects.filter(
                producto_id=lote.linea_pedido.variante.producto_id, estacion__activa=True
            ).values("estacion__responsable_id")
            filtro |= models.Q(rol=Rol.OPERARIO, pk__in=responsables)
        if datos.get("cuenta_id"):
            filtro |= models.Q(pk=datos["cuenta_id"])
    destinatarios.update(
        Usuario.objects.filter(is_active=True).filter(filtro).values_list("id", "rol")
    )
    return [{"id": cuenta, "rol": rol} for cuenta, rol in sorted(destinatarios)]
