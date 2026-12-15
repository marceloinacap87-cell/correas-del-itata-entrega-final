"""Pruebas integrales del Caso 1: compra minorista desde stock de productos terminados."""

from uuid import uuid4

import pytest
from django.core.exceptions import PermissionDenied, ValidationError
from django.test import Client
from django.urls import reverse
from django.utils import timezone

from apps.catalogo.models import Material, Variante
from apps.cuentas.models import Rol, Usuario
from apps.facturacion.documentos import lineas_entrega
from apps.facturacion.facturable import es_facturable
from apps.facturacion.models import EstadoPago
from apps.flujo.bandejas import _tareas_bodega, _tareas_produccion
from apps.flujo.etapas import Etapa, etapa_de
from apps.inventario.models import (
    EstadoReserva,
    MovimientoProductoTerminado,
    Reserva,
    ReservaProductoTerminado,
    StockProductoTerminado,
    TipoMovimientoPT,
)
from apps.inventario.productos_terminados import disponible_pt, registrar_movimiento_pt
from apps.portal.estados import presentar
from apps.produccion.services import generar_orden
from apps.tienda import checkout
from apps.tienda.models import ParametrosTienda
from apps.ventas.despachos import registrar_despacho, resolver_despacho
from apps.ventas.models import (
    EstadoDespacho,
    EstadoPedido,
    MedioDespacho,
    OrigenAtencion,
    Pedido,
    ValidacionDespacho,
)

from .conftest import con_sesion

pytestmark = pytest.mark.django_db

DATOS_ENTREGA = {
    "nombre": "Carlos Comprador",
    "telefono": "912345678",
    "direccion": "Av. Libertad 450",
    "ciudad": "Chillán",
    "opcion_pago": "total",
}


def _usuario_interno(correo: str, rol: Rol) -> Usuario:
    return Usuario.objects.create_user(
        correo=correo, nombre=correo.split("@")[0].title(), password="ClaveSegura123!", rol=rol
    )


def _cargar_pt(usuario: Usuario, variante: Variante, cantidad: int) -> None:
    registrar_movimiento_pt(
        usuario=usuario,
        variante=variante,
        tipo=TipoMovimientoPT.ENTRADA_INICIAL,
        cantidad=cantidad,
        referencia="CARGA-PT-01",
        motivo="Stock inicial de cinturones terminados",
        clave=uuid4(),
    )


def test_caso_1_flujo_completo_compra_minorista_desde_stock_pt(
    variante: Variante,
) -> None:
    """Flujo completo Caso 1: stock PT → reserva → pago → bodega (sin OT) → despacho → boleta."""
    bodeguero = _usuario_interno("bodega@test.cl", Rol.JEFE_BODEGA)
    dueno = _usuario_interno("dueno@test.cl", Rol.DUENO)
    jefe_prod = _usuario_interno("prod@test.cl", Rol.JEFE_PRODUCCION)

    # 1. Bodega tiene 5 cinturones terminados disponibles.
    _cargar_pt(bodeguero, variante, 5)
    assert disponible_pt(variante.pk) == 5
    materias_primas_antes = dict(Material.objects.values_list("codigo", "stock_reservado"))

    # 2. Cliente minorista entra a la tienda y agrega 2 cinturones al carro.
    navegador = con_sesion(Client())
    resp_tienda = navegador.get(reverse("tienda:inicio"))
    assert resp_tienda.status_code == 200
    assert "Disponible (5)" in resp_tienda.content.decode()

    navegador.post(
        reverse("tienda:inicio"),
        {"accion": "agregar", "variante": variante.pk, "cantidad": 2},
        follow=True,
    )

    # 3. Checkout: detecta STOCK_PT, exige pago 100 % y reserva 2 unidades en PT.
    url_checkout = reverse("tienda:checkout")
    resp_get = navegador.get(url_checkout)
    assert resp_get.status_code == 200
    assert resp_get.context["es_stock_pt"] is True
    clave = resp_get.context["formulario"]["clave"].value()

    resp_post = navegador.post(url_checkout, {**DATOS_ENTREGA, "clave": clave})
    assert resp_post.status_code == 200

    pedido = Pedido.objects.get(clave_operacion=clave)
    assert pedido.origen_atencion == OrigenAtencion.STOCK_PT
    assert pedido.estado == EstadoPedido.PENDIENTE_PAGO
    assert pedido.semana_consumidor is None

    stock = StockProductoTerminado.objects.get(variante=variante)
    assert stock.stock_fisico == 5
    assert stock.stock_reservado == 2
    assert stock.disponible == 3
    # No se tocaron las materias primas ni se crearon reservas de MP.
    assert dict(Material.objects.values_list("codigo", "stock_reservado")) == materias_primas_antes
    assert not Reserva.objects.filter(pedido=pedido).exists()

    # 4. Autorización del pago: pedido CONFIRMADO y reserva consolidada (sin vencimiento).
    encargo = pedido.pagos.get().encargo_tienda
    checkout.resolver_pago(encargo.pk, simular="autorizar")
    pedido.refresh_from_db()
    assert pedido.estado == EstadoPedido.CONFIRMADO
    assert pedido.pagos.get().estado == EstadoPago.AUTORIZADO
    reserva_pt = ReservaProductoTerminado.objects.get(pedido=pedido)
    assert reserva_pt.estado == EstadoReserva.VIGENTE
    assert reserva_pt.vence_en is None

    # Estado visible al cliente habla de bodega, no de fabricación en taller.
    presentar(pedido)
    assert "bodega" in pedido.estado_cliente.descripcion.lower()

    # 5. Regla de negocio: NO genera orden de fabricación; va a Bodega (Etapa.PREPARACION).
    assert etapa_de(pedido).etapa == Etapa.PREPARACION  # type: ignore[union-attr]
    assert not any(f"Pedido N° {pedido.numero}" == t.titulo for t in _tareas_produccion(jefe_prod))
    assert any(
        f"Pedido N° {pedido.numero}" == t.titulo and t.etapa == Etapa.PREPARACION
        for t in _tareas_bodega()
    )
    with pytest.raises(ValidationError, match="no generan orden de trabajo"):
        generar_orden(
            usuario=dueno,
            numero_pedido=pedido.numero,
            maximo=10,
            clave=uuid4(),
        )

    # 6. Bodega despacha los 2 cinturones directamente desde stock PT.
    linea = pedido.lineas.get()
    despacho = registrar_despacho(
        usuario=dueno,
        numero=pedido.numero,
        cantidades={linea.pk: 2},
        medio=MedioDespacho.COURIER,
        bultos=1,
        guia="GUIA-CH-001",
        seguimiento="SEG-001",
        clave=uuid4(),
    )
    assert despacho.validacion == ValidacionDespacho.STOCK_PT
    pedido.refresh_from_db()
    assert pedido.estado == EstadoPedido.DESPACHADO

    stock.refresh_from_db()
    assert stock.stock_fisico == 3
    assert stock.stock_reservado == 0
    assert stock.disponible == 3
    reserva_pt.refresh_from_db()
    assert reserva_pt.estado == EstadoReserva.CONSUMIDA
    assert reserva_pt.despachada == 2
    assert MovimientoProductoTerminado.objects.filter(
        variante=variante,
        tipo=TipoMovimientoPT.SALIDA_DESPACHO,
        cantidad=-2,
    ).exists()

    # 7. Confirmación de entrega y habilitación para Boleta DTE 39.
    resolver_despacho(
        usuario=dueno,
        numero=pedido.numero,
        despacho_id=despacho.pk,
        estado=EstadoDespacho.ENTREGADO,
        motivo="",
    )
    pedido.refresh_from_db()
    despacho.refresh_from_db()
    assert pedido.estado == EstadoPedido.ENTREGADO
    assert es_facturable(despacho) is True
    lineas_dte = lineas_entrega(despacho)
    assert len(lineas_dte) == 1
    assert lineas_dte[0][1] == 2
    assert lineas_dte[0][2] == linea.precio_neto


def test_sin_stock_bloquea_compra_si_encargo_esta_desactivado(variante: Variante) -> None:
    """Regla: si no hay stock y encargo está desactivado, no promete disponibilidad inexistente."""
    params = ParametrosTienda.vigentes()
    params.permitir_encargo_sin_stock = False
    params.save(update_fields=["permitir_encargo_sin_stock"])

    with pytest.raises(ValidationError, match="Sin stock disponible suficiente"):
        checkout.cotizar({str(variante.pk): 2}, timezone.localdate())

    navegador = con_sesion(Client())
    resp = navegador.get(reverse("tienda:inicio"))
    assert "Agotado" in resp.content.decode()


def test_pago_rechazado_libera_reserva_pt(variante: Variante) -> None:
    """Un pago rechazado devuelve inmediatamente las unidades reservadas al disponible de PT."""
    bodeguero = _usuario_interno("bodega2@test.cl", Rol.JEFE_BODEGA)
    _cargar_pt(bodeguero, variante, 2)

    navegador = con_sesion(Client())
    navegador.post(
        reverse("tienda:inicio"),
        {"accion": "agregar", "variante": variante.pk, "cantidad": 2},
    )
    url_checkout = reverse("tienda:checkout")
    clave = navegador.get(url_checkout).context["formulario"]["clave"].value()
    navegador.post(url_checkout, {**DATOS_ENTREGA, "clave": clave})

    assert disponible_pt(variante.pk) == 0

    pedido = Pedido.objects.get(clave_operacion=clave)
    encargo = pedido.pagos.get().encargo_tienda
    checkout.resolver_pago(encargo.pk, simular="rechazar")

    assert disponible_pt(variante.pk) == 2
    assert ReservaProductoTerminado.objects.get(pedido=pedido).estado == EstadoReserva.LIBERADA


def test_despacho_fallido_revierte_stock_pt(variante: Variante) -> None:
    """Una entrega fallida devuelve las unidades al stock físico y reservado de PT."""
    dueno = _usuario_interno("dueno2@test.cl", Rol.DUENO)
    _cargar_pt(dueno, variante, 3)

    navegador = con_sesion(Client())
    navegador.post(
        reverse("tienda:inicio"),
        {"accion": "agregar", "variante": variante.pk, "cantidad": 2},
    )
    url_checkout = reverse("tienda:checkout")
    clave = navegador.get(url_checkout).context["formulario"]["clave"].value()
    navegador.post(url_checkout, {**DATOS_ENTREGA, "clave": clave})
    pedido = Pedido.objects.get(clave_operacion=clave)
    checkout.resolver_pago(pedido.pagos.get().encargo_tienda.pk, simular="autorizar")

    linea = pedido.lineas.get()
    despacho = registrar_despacho(
        usuario=dueno,
        numero=pedido.numero,
        cantidades={linea.pk: 2},
        medio=MedioDespacho.COURIER,
        bultos=1,
        guia="GUIA-FALLA",
        seguimiento="",
        clave=uuid4(),
    )
    assert StockProductoTerminado.objects.get(variante=variante).stock_fisico == 1

    resolver_despacho(
        usuario=dueno,
        numero=pedido.numero,
        despacho_id=despacho.pk,
        estado=EstadoDespacho.FALLIDO,
        motivo="Dirección no encontrada",
    )
    stock = StockProductoTerminado.objects.get(variante=variante)
    assert stock.stock_fisico == 3
    assert stock.stock_reservado == 2
    assert stock.disponible == 1
    pedido.refresh_from_db()
    assert pedido.estado == EstadoPedido.CONFIRMADO


def test_permiso_denegado_para_mover_stock_pt(variante: Variante) -> None:
    """Un usuario sin permiso de inventario no puede cargar ni ajustar productos terminados."""
    operario = _usuario_interno("operario@test.cl", Rol.OPERARIO)
    with pytest.raises(PermissionDenied):
        _cargar_pt(operario, variante, 5)


def test_vista_bodega_productos_terminados(variante: Variante) -> None:
    """Bodega gestiona stock PT en /inventario/terminados/; Operario recibe 403."""
    bodeguero = _usuario_interno("bodega_web@test.cl", Rol.JEFE_BODEGA)
    operario = _usuario_interno("operario_web@test.cl", Rol.OPERARIO)
    url = reverse("inventario_terminados")

    cliente_op = Client()
    cliente_op.force_login(operario)
    assert cliente_op.get(url).status_code == 403

    cliente_bod = Client()
    cliente_bod.force_login(bodeguero)
    resp_get = cliente_bod.get(url)
    assert resp_get.status_code == 200
    assert "Bodega de productos terminados" in resp_get.content.decode()

    resp_post = cliente_bod.post(
        url,
        {
            "variante": variante.pk,
            "tipo": TipoMovimientoPT.ENTRADA_INICIAL,
            "cantidad": 4,
            "referencia": "INV-PT-WEB",
            "motivo": "Carga inicial por pantalla",
            "clave": str(uuid4()),
        },
        follow=True,
    )
    assert resp_post.status_code == 200
    assert disponible_pt(variante.pk) == 4
    assert "INV-PT-WEB" in resp_post.content.decode()
