from uuid import uuid4

import pytest
from django.utils import timezone

from apps.cuentas.models import Rol
from apps.cuentas.roles import asignar_rol, revocar_rol
from apps.cuentas.services import registrar
from apps.flujo.etapas import Etapa, etapa_de
from apps.flujo.responsables import responsable_de
from apps.produccion.models import EstadoProduccion, OrdenTrabajo
from apps.ventas.models import Canal, Despacho, EstadoDespacho, EstadoPedido, MedioDespacho, Pedido

pytestmark = pytest.mark.django_db


@pytest.mark.parametrize(
    ("estado", "avance", "etapa", "rol"),
    [
        (EstadoPedido.PENDIENTE_REVISION, None, Etapa.EVALUACION, Rol.JEFE_COMERCIAL),
        (EstadoPedido.EVALUADO, None, Etapa.MATERIALES, Rol.JEFE_BODEGA),
        (EstadoPedido.APROBADO, None, Etapa.APROBACION, Rol.DUENO),
        (EstadoPedido.CONFIRMADO, None, Etapa.ORDEN, Rol.JEFE_PRODUCCION),
        (EstadoPedido.EN_PRODUCCION, EstadoProduccion.EN_CURSO, Etapa.FABRICACION, Rol.OPERARIO),
        (EstadoPedido.EN_PRODUCCION, EstadoProduccion.TERMINADO, Etapa.RECEPCION, Rol.JEFE_BODEGA),
        (EstadoPedido.DESPACHADO, None, Etapa.ENTREGA, Rol.JEFE_COMERCIAL),
        (EstadoPedido.ENTREGADO, None, Etapa.FACTURACION, Rol.FINANZAS),
        (EstadoPedido.CANCELADO, None, None, None),
    ],
)
def test_etapa_del_pedido(empresa, crear_usuario, estado, avance, etapa, rol):
    actor = crear_usuario(rol=Rol.DUENO)
    pedido = Pedido.objects.create(
        numero=1, cliente=empresa, creado_por=actor, canal=Canal.PRESENCIAL, estado=estado
    )
    referencia = pedido.creado_en
    if avance:
        orden = OrdenTrabajo.objects.create(
            numero=1, pedido=pedido, estado=avance, creada_por=actor, clave_operacion=uuid4()
        )
        referencia = orden.creada_en
    if estado == EstadoPedido.EVALUADO:
        referencia = registrar(actor, "evaluar_pedido", pedido).creado_en
    if estado in (EstadoPedido.DESPACHADO, EstadoPedido.ENTREGADO):
        entrega = estado == EstadoPedido.ENTREGADO
        despacho = Despacho.objects.create(
            pedido=pedido,
            creado_por=actor,
            fecha=timezone.localdate(),
            medio=MedioDespacho.RETIRO,
            bultos=1,
            clave_operacion=uuid4(),
            resuelto_en=timezone.now() if entrega else None,
            estado=EstadoDespacho.ENTREGADO if entrega else EstadoDespacho.EN_TRANSITO,
        )
        referencia = (
            despacho.resuelto_en
            if entrega
            else registrar(actor, "registrar_despacho", despacho).creado_en
        )
    actual = etapa_de(pedido)
    if etapa is None:
        assert actual is None
    else:
        assert actual is not None
        assert (actual.etapa, actual.rol_responsable, actual.desde) == (etapa, rol, referencia)


def test_responsable_toma_asignaciones_vigentes_de_cuentas_activas(crear_usuario):
    dueno = crear_usuario(rol=Rol.DUENO)
    cuenta = crear_usuario(rol=Rol.JEFE_COMERCIAL)
    assert responsable_de(Rol.JEFE_BODEGA) == Rol.DUENO
    asignar_rol(dueno, cuenta, Rol.JEFE_BODEGA, "Suplencia")
    assert responsable_de(Rol.JEFE_BODEGA) == Rol.JEFE_BODEGA
    cuenta.is_active = False
    cuenta.save(update_fields=["is_active"])
    assert responsable_de(Rol.JEFE_BODEGA) == Rol.DUENO
    cuenta.is_active = True
    cuenta.save(update_fields=["is_active"])
    revocar_rol(dueno, cuenta, Rol.JEFE_BODEGA, "Fin de suplencia")
    assert responsable_de(Rol.JEFE_BODEGA) == Rol.DUENO
