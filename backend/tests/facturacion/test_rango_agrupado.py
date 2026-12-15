"""Pruebas de HU-114: consulta por rango Desde/Hasta, cruce de meses y factura agrupada."""

from datetime import date, datetime
from decimal import Decimal
from uuid import uuid4

import pytest
from django.core.exceptions import ValidationError
from django.urls import reverse
from django.utils import timezone

from apps.cuentas.models import Rol
from apps.facturacion.models import (
    DocumentoDespacho,
    DocumentoTributario,
    EstadoDocumento,
    TipoDocumento,
)
from apps.facturacion.periodo import (
    despachos_facturables_rango,
    emitir_factura_periodo,
    previsualizar_seleccion_rango,
)
from apps.produccion.models import EstadoProduccion, Lote, OrdenTrabajo
from apps.ventas.models import (
    Canal,
    Cliente,
    Despacho,
    EstadoDespacho,
    EstadoPedido,
    LineaDespacho,
    LineaPedido,
    MedioDespacho,
    Pedido,
    TipoCliente,
    ValidacionDespacho,
)

pytestmark = pytest.mark.django_db


def _crear_entrega_con_guia(
    dueno,
    cliente,
    variante,
    *,
    numero_pedido: int,
    fecha_entrega: date,
    cantidad: int = 10,
    precio: Decimal = Decimal("10000"),
    folio_guia: int | None = 1001,
    validado: bool = True,
) -> tuple[Pedido, Despacho]:
    tz = timezone.get_current_timezone()
    pedido = Pedido.objects.create(
        numero=numero_pedido,
        cliente=cliente,
        canal=Canal.PRESENCIAL,
        estado=EstadoPedido.ENTREGADO,
    )
    linea = LineaPedido.objects.create(
        pedido=pedido, variante=variante, cantidad=cantidad, precio_neto=precio
    )
    orden = OrdenTrabajo.objects.create(
        numero=numero_pedido,
        pedido=pedido,
        estado=EstadoProduccion.TERMINADO,
        creada_por=dueno,
        clave_operacion=uuid4(),
    )
    lote = Lote.objects.create(
        orden=orden,
        linea_pedido=linea,
        posicion=1,
        cantidad=cantidad,
        estado=EstadoProduccion.TERMINADO,
    )
    despacho = Despacho.objects.create(
        pedido=pedido,
        fecha=fecha_entrega,
        medio=MedioDespacho.COURIER,
        bultos=1,
        estado=EstadoDespacho.ENTREGADO,
        validacion=ValidacionDespacho.RECEPCION if validado else None,
        resuelto_en=timezone.make_aware(
            datetime(fecha_entrega.year, fecha_entrega.month, fecha_entrega.day, 15, 0), tz
        ),
        clave_operacion=uuid4(),
        creado_por=dueno,
    )
    LineaDespacho.objects.create(despacho=despacho, lote=lote, cantidad=cantidad)
    if folio_guia is not None:
        DocumentoTributario.objects.create(
            despacho=despacho,
            tipo=TipoDocumento.GUIA,
            estado=EstadoDocumento.EMITIDO,
            folio=folio_guia,
            neto=int(precio * cantidad),
            iva=0,
            total=int(precio * cantidad),
            detalle={},
            ambiente="falso",
            fecha_emision=fecha_entrega,
            siguiente_envio=timezone.now(),
        )
    return pedido, despacho


def _completar_datos_tributarios(cliente: Cliente) -> None:
    cliente.rut = cliente.rut or "76100001-2"
    cliente.giro = cliente.giro or "Comercio al por mayor"
    cliente.direccion = cliente.direccion or "Av. Libertad 450"
    cliente.ciudad = cliente.ciudad or "Chillán"
    cliente.save(update_fields=["rut", "giro", "direccion", "ciudad"])


def test_consulta_por_rango_cruza_meses_y_agrupa_por_mes_calendario(
    client, crear_usuario, con_totp, empresa, variante
):
    _completar_datos_tributarios(empresa)
    dueno = con_totp(crear_usuario(rol=Rol.DUENO))
    finanzas = con_totp(crear_usuario(rol=Rol.FINANZAS))

    p_oct, d_oct = _crear_entrega_con_guia(
        dueno,
        empresa,
        variante,
        numero_pedido=960,
        fecha_entrega=date(2026, 10, 28),
        folio_guia=7001,
    )
    p_nov, d_nov = _crear_entrega_con_guia(
        dueno,
        empresa,
        variante,
        numero_pedido=961,
        fecha_entrega=date(2026, 11, 5),
        folio_guia=7002,
    )
    # Despacho sin validación de bodega (HU-107) NO debe aparecer.
    _crear_entrega_con_guia(
        dueno,
        empresa,
        variante,
        numero_pedido=962,
        fecha_entrega=date(2026, 11, 6),
        folio_guia=7003,
        validado=False,
    )

    facturables = list(despachos_facturables_rango(empresa, date(2026, 10, 25), date(2026, 11, 10)))
    assert [d.pk for d in facturables] == [d_oct.pk, d_nov.pk]

    # Vista previa en rango que cruza meses: separa en 2 grupos mensuales y explica regla SII.
    client.force_login(finanzas)
    url = reverse("factura_periodo")
    resp_get = client.get(
        url,
        {
            "modo": "rango",
            "cliente": empresa.pk,
            "desde": "2026-10-25",
            "hasta": "2026-11-10",
        },
    )
    assert resp_get.status_code == 200
    assert "fecha de entrega confirmada" in resp_get.content.decode().lower()

    resp_prev = client.post(
        url,
        {
            "modo": "rango",
            "cliente": empresa.pk,
            "desde": "2026-10-25",
            "hasta": "2026-11-10",
            "accion": "previsualizar",
            "despachos": [str(d_oct.pk), str(d_nov.pk)],
        },
    )
    assert resp_prev.status_code == 200
    html = resp_prev.content.decode()
    assert resp_prev.context["cruza_meses"] is True
    assert len(resp_prev.context["grupos_rango"]) == 2
    assert "D.L. 825" in html
    assert f"Pedido N° {p_oct.numero}" in html
    assert f"Pedido N° {p_nov.numero}" in html

    # Emitir el grupo de octubre desde la vista rango.
    grupo_oct = resp_prev.context["grupos_rango"][0]
    resp_emit = client.post(
        url,
        {
            "modo": "rango",
            "cliente": empresa.pk,
            "desde": "2026-10-25",
            "hasta": "2026-11-10",
            "accion": "emitir_grupo",
            "periodo_mes": grupo_oct.periodo.isoformat(),
            "clave": str(grupo_oct.clave),
            "despachos": [str(d_oct.pk)],
        },
    )
    assert resp_emit.status_code == 302
    # Octubre quedó facturado; noviembre sigue pendiente en el rango.
    restantes = list(despachos_facturables_rango(empresa, date(2026, 10, 25), date(2026, 11, 10)))
    assert [d.pk for d in restantes] == [d_nov.pk]


def test_factura_agrupada_multiples_pedidos_vinculos_idempotencia_y_portal(
    client, crear_usuario, con_totp, empresa, variante
):
    _completar_datos_tributarios(empresa)
    dueno = con_totp(crear_usuario(rol=Rol.DUENO))
    finanzas = con_totp(crear_usuario(rol=Rol.FINANZAS))
    otra_empresa = Cliente.objects.create(
        codigo="CL-99",
        rut="76200001-5",
        razon_social="Otra Ferretería SpA",
        giro="Comercio",
        direccion="Av. Uno 100",
        ciudad="Chillán",
        tipo=TipoCliente.EMPRESA,
    )

    p1, d1 = _crear_entrega_con_guia(
        dueno,
        empresa,
        variante,
        numero_pedido=970,
        fecha_entrega=date(2026, 11, 2),
        folio_guia=7101,
    )
    p2, d2 = _crear_entrega_con_guia(
        dueno,
        empresa,
        variante,
        numero_pedido=971,
        fecha_entrega=date(2026, 11, 4),
        folio_guia=7102,
    )
    _, d_ajeno = _crear_entrega_con_guia(
        dueno,
        otra_empresa,
        variante,
        numero_pedido=972,
        fecha_entrega=date(2026, 11, 4),
        folio_guia=7103,
    )

    # No permite mezclar cliente ajeno en previsualización.
    with pytest.raises(ValidationError):
        previsualizar_seleccion_rango(
            empresa, date(2026, 11, 1), date(2026, 11, 10), [d1.pk, d_ajeno.pk]
        )

    clave = uuid4()
    factura = emitir_factura_periodo(finanzas, empresa, date(2026, 11, 1), [d1.pk, d2.pk], clave)
    # Reintento idempotente devuelve el mismo documento sin duplicar.
    factura_reintento = emitir_factura_periodo(
        finanzas, empresa, date(2026, 11, 1), [d1.pk, d2.pk], clave
    )
    assert factura_reintento.pk == factura.pk
    assert DocumentoDespacho.objects.filter(documento=factura, es_base=True).count() == 2

    # Nuevo intento con otra clave sobre el mismo despacho falla.
    with pytest.raises(ValidationError):
        emitir_factura_periodo(finanzas, empresa, date(2026, 11, 1), [d1.pk], uuid4())

    # Simular emisión completada y comprobar visibilidad en cada pedido y en portal mayorista.
    factura.estado = EstadoDocumento.EMITIDO
    factura.folio = 8801
    factura.save(update_fields=["estado", "folio"])

    client.force_login(finanzas)
    for pedido in (p1, p2):
        r_docs = client.get(reverse("ventas:documentos", args=[pedido.numero]))
        assert r_docs.status_code == 200
        assert "8801" in r_docs.content.decode()
        r_ficha = client.get(reverse("flujo:trabajo_detalle", args=[pedido.numero]))
        assert r_ficha.status_code == 200
        assert "8801" in r_ficha.content.decode()

    # Portal mayorista: cliente dueño de la factura la ve; otra empresa no.
    usr_emp = crear_usuario(rol=Rol.CLIENTE_EMPRESA, cliente=empresa)
    client.force_login(usr_emp)
    r_portal = client.get(reverse("portal:facturas"))
    assert r_portal.status_code == 200
    assert "8801" in r_portal.content.decode()

    usr_otra = crear_usuario(rol=Rol.CLIENTE_EMPRESA, cliente=otra_empresa)
    client.force_login(usr_otra)
    r_otra = client.get(reverse("portal:facturas"))
    assert r_otra.status_code == 200
    assert "8801" not in r_otra.content.decode()
