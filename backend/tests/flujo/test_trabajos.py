"""Pruebas de HU-112: lista y ficha compartidas de trabajos, filtros y permisos."""

from datetime import date, datetime, timedelta
from decimal import Decimal
from uuid import uuid4

import pytest
from django.urls import reverse
from django.utils import timezone

from apps.cuentas.models import Rol
from apps.facturacion.models import (
    DocumentoDespacho,
    DocumentoTributario,
    EstadoDocumento,
    TipoDocumento,
)
from apps.planificacion.models import Estacion
from apps.produccion.models import (
    EstadoProduccion,
    Lote,
    OrdenTrabajo,
    RegistroAvance,
    TipoAvance,
)
from apps.ventas.models import (
    Canal,
    Despacho,
    EstadoDespacho,
    EstadoPedido,
    LineaDespacho,
    LineaPedido,
    MedioDespacho,
    Pedido,
)

pytestmark = pytest.mark.django_db


def _crear_pedido(
    cliente,
    variante,
    *,
    numero: int,
    estado: str = EstadoPedido.PENDIENTE_REVISION,
    cantidad: int = 50,
    precio: Decimal = Decimal("12345"),
    fecha_comprometida: date | None = None,
) -> tuple[Pedido, LineaPedido]:
    pedido = Pedido.objects.create(
        numero=numero,
        cliente=cliente,
        canal=Canal.PRESENCIAL,
        estado=estado,
        fecha_comprometida=fecha_comprometida,
    )
    linea = LineaPedido.objects.create(
        pedido=pedido, variante=variante, cantidad=cantidad, precio_neto=precio
    )
    return pedido, linea


def test_trabajos_lista_y_encabezado_para_jefe_comercial(client, crear_usuario, empresa, variante):
    jefe = crear_usuario(rol=Rol.JEFE_COMERCIAL)
    pedido, _ = _crear_pedido(
        empresa,
        variante,
        numero=901,
        estado=EstadoPedido.PENDIENTE_REVISION,
        fecha_comprometida=date(2026, 11, 30),
    )
    client.force_login(jefe)

    resp = client.get(reverse("flujo:trabajos"))
    assert resp.status_code == 200
    html = resp.content.decode()
    assert "Trabajos" in html
    assert f"Pedido N° {pedido.numero}" in html
    assert empresa.razon_social in html
    assert "Registro y evaluación" in html
    assert "Jefe comercial" in html
    assert "30-11-2026" in html
    assert reverse("flujo:trabajo_detalle", args=[pedido.numero]) in html


def test_operario_ve_solo_asignados_con_cliente_productos_y_sin_valores(
    client, crear_usuario, empresa, variante
):
    dueno = crear_usuario(rol=Rol.DUENO)
    operario = crear_usuario(rol=Rol.OPERARIO)
    operario_sin_estacion = crear_usuario(rol=Rol.OPERARIO)
    Estacion.objects.create(nombre="Corte", orden=1, activa=True, responsable=operario)

    asignado, linea = _crear_pedido(
        empresa,
        variante,
        numero=902,
        estado=EstadoPedido.EN_PRODUCCION,
        cantidad=40,
        precio=Decimal("98765"),
    )
    orden = OrdenTrabajo.objects.create(
        numero=902, pedido=asignado, creada_por=dueno, clave_operacion=uuid4()
    )
    Lote.objects.create(orden=orden, linea_pedido=linea, posicion=1, cantidad=40)

    no_asignado, _ = _crear_pedido(
        empresa, variante, numero=903, estado=EstadoPedido.PENDIENTE_REVISION, cantidad=20
    )

    # Operario con estación ve solo el trabajo con OT/lotes y sin valores.
    client.force_login(operario)
    resp_lista = client.get(reverse("flujo:trabajos"))
    assert resp_lista.status_code == 200
    assert f"Pedido N° {asignado.numero}" in resp_lista.content.decode()
    assert f"Pedido N° {no_asignado.numero}" not in resp_lista.content.decode()

    resp_ficha = client.get(reverse("flujo:trabajo_detalle", args=[asignado.numero]))
    assert resp_ficha.status_code == 200
    html = resp_ficha.content.decode()
    assert empresa.razon_social in html
    assert str(variante) in html
    assert "40" in html
    assert "98765" not in html
    assert "98.765" not in html
    assert "Precio neto" not in html
    assert "Ver envío" not in html

    # Operario recibe 403 en un pedido no asignado.
    assert (
        client.get(reverse("flujo:trabajo_detalle", args=[no_asignado.numero])).status_code == 403
    )

    # Operario sin estación ni avances no ve trabajos y recibe 403 en ficha.
    client.force_login(operario_sin_estacion)
    resp_vacio = client.get(reverse("flujo:trabajos"))
    assert resp_vacio.status_code == 200
    assert f"Pedido N° {asignado.numero}" not in resp_vacio.content.decode()
    assert client.get(reverse("flujo:trabajo_detalle", args=[asignado.numero])).status_code == 403


def test_administracion_ve_estado_sin_acciones_importes_ni_envio(
    client, crear_usuario, con_totp, empresa, variante
):
    admin = con_totp(crear_usuario(rol=Rol.ADMINISTRACION))
    pedido, _ = _crear_pedido(
        empresa,
        variante,
        numero=904,
        estado=EstadoPedido.PENDIENTE_REVISION,
        precio=Decimal("55443"),
    )
    client.force_login(admin)

    resp = client.get(reverse("flujo:trabajo_detalle", args=[pedido.numero]))
    assert resp.status_code == 200
    html = resp.content.decode()
    assert empresa.razon_social in html
    assert "55443" not in html
    assert "55.443" not in html
    assert "Evaluar pedido" not in html
    assert "Ver envío" not in html

    # Administración sigue sin acceso directo a vistas comerciales/POST.
    assert client.get(reverse("ventas:detalle", args=[pedido.numero])).status_code == 403
    assert client.post(reverse("ventas:evaluar", args=[pedido.numero])).status_code == 403


def test_clientes_bloqueados_en_trabajos_y_conservan_portal(
    client, crear_usuario, empresa, variante
):
    cliente_usr = crear_usuario(rol=Rol.CLIENTE_EMPRESA, cliente=empresa)
    pedido, _ = _crear_pedido(empresa, variante, numero=905, estado=EstadoPedido.CONFIRMADO)
    client.force_login(cliente_usr)

    assert client.get(reverse("flujo:trabajos")).status_code == 403
    assert client.get(reverse("flujo:trabajo_detalle", args=[pedido.numero])).status_code == 403
    assert client.get(reverse("portal:mis_pedidos")).status_code == 200


def test_filtros_por_cuatro_fechas_etapa_busqueda_y_sin_duplicados(
    client, crear_usuario, con_totp, empresa, variante
):
    dueno = con_totp(crear_usuario(rol=Rol.DUENO))
    operario = crear_usuario(rol=Rol.OPERARIO)
    estacion = Estacion.objects.create(
        nombre="Terminación", orden=1, activa=True, responsable=operario
    )

    tz = timezone.get_current_timezone()
    p1, l1 = _crear_pedido(
        empresa, variante, numero=910, estado=EstadoPedido.ENTREGADO, cantidad=60
    )
    Pedido.objects.filter(pk=p1.pk).update(
        creado_en=timezone.make_aware(datetime(2026, 10, 5, 10, 0), tz)
    )
    ot1 = OrdenTrabajo.objects.create(
        numero=910,
        pedido=p1,
        estado=EstadoProduccion.TERMINADO,
        creada_por=dueno,
        clave_operacion=uuid4(),
    )
    lote1 = Lote.objects.create(
        orden=ot1, linea_pedido=l1, posicion=1, cantidad=60, estado=EstadoProduccion.TERMINADO
    )
    RegistroAvance.objects.create(
        lote=lote1,
        estacion=estacion,
        usuario=operario,
        clave_cliente=uuid4(),
        tipo=TipoAvance.TERMINO,
        cantidad=60,
        ocurrido_en=timezone.make_aware(datetime(2026, 10, 12, 16, 0), tz),
    )
    # Dos entregas confirmadas en el mismo rango: NO debe duplicar filas en la lista.
    d1 = Despacho.objects.create(
        pedido=p1,
        fecha=date(2026, 10, 15),
        medio=MedioDespacho.COURIER,
        bultos=1,
        estado=EstadoDespacho.ENTREGADO,
        resuelto_en=timezone.make_aware(datetime(2026, 10, 15, 11, 0), tz),
        clave_operacion=uuid4(),
        creado_por=dueno,
    )
    d2 = Despacho.objects.create(
        pedido=p1,
        fecha=date(2026, 10, 16),
        medio=MedioDespacho.COURIER,
        bultos=1,
        estado=EstadoDespacho.ENTREGADO,
        resuelto_en=timezone.make_aware(datetime(2026, 10, 16, 11, 0), tz),
        clave_operacion=uuid4(),
        creado_por=dueno,
    )
    LineaDespacho.objects.create(despacho=d1, lote=lote1, cantidad=30)
    LineaDespacho.objects.create(despacho=d2, lote=lote1, cantidad=30)
    doc = DocumentoTributario.objects.create(
        cliente=empresa,
        periodo=date(2026, 10, 1),
        tipo=TipoDocumento.FACTURA,
        estado=EstadoDocumento.EMITIDO,
        folio=5001,
        neto=100000,
        iva=19000,
        total=119000,
        detalle={},
        ambiente="falso",
        fecha_emision=date(2026, 10, 20),
        siguiente_envio=timezone.now(),
    )
    DocumentoDespacho.objects.create(documento=doc, despacho=d1, es_base=True)
    DocumentoDespacho.objects.create(documento=doc, despacho=d2, es_base=True)

    p2, _ = _crear_pedido(empresa, variante, numero=911, estado=EstadoPedido.PENDIENTE_REVISION)
    Pedido.objects.filter(pk=p2.pk).update(
        creado_en=timezone.make_aware(datetime(2026, 11, 1, 10, 0), tz)
    )

    client.force_login(dueno)
    url = reverse("flujo:trabajos")

    # Creación
    r_crea = client.get(
        url, {"tipo_fecha": "creacion", "desde": "2026-10-05", "hasta": "2026-10-05"}
    )
    assert [f["pedido"].numero for f in r_crea.context["filas"]] == [910]

    # Finalización
    r_fin = client.get(
        url, {"tipo_fecha": "finalizacion", "desde": "2026-10-12", "hasta": "2026-10-12"}
    )
    assert [f["pedido"].numero for f in r_fin.context["filas"]] == [910]

    # Entrega confirmada (2 despachos -> 1 sola fila, sin duplicar)
    r_ent = client.get(url, {"tipo_fecha": "entrega", "desde": "2026-10-15", "hasta": "2026-10-16"})
    assert [f["pedido"].numero for f in r_ent.context["filas"]] == [910]

    # Emisión (vinculada por DocumentoDespacho -> 1 sola fila)
    r_emi = client.get(url, {"tipo_fecha": "emision", "desde": "2026-10-20", "hasta": "2026-10-20"})
    assert [f["pedido"].numero for f in r_emi.context["filas"]] == [910]

    # Etapa
    r_etapa = client.get(url, {"etapa": "evaluacion"})
    assert [f["pedido"].numero for f in r_etapa.context["filas"]] == [911]

    # Búsqueda por número
    r_busq = client.get(url, {"buscar": "911"})
    assert [f["pedido"].numero for f in r_busq.context["filas"]] == [911]

    # Rango invertido muestra error de validación
    r_err = client.get(
        url,
        {
            "tipo_fecha": "creacion",
            "desde": (date(2026, 11, 5)).isoformat(),
            "hasta": (date(2026, 11, 5) - timedelta(days=2)).isoformat(),
        },
    )
    assert r_err.status_code == 200
    assert r_err.context["filtros"].errors
