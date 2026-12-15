"""CA-82: cálculo con datos existentes y aprobación sin efectos duplicados."""

from datetime import timedelta
from decimal import Decimal
from uuid import uuid4

import pytest
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction
from django.test import Client
from django.urls import reverse
from django.utils import timezone

from apps.catalogo.models import LineaLista, ListaMateriales, Material
from apps.compras.disponibilidad import (
    aplicar_alternativa,
    calcular_disponibilidad,
    guardar_evaluacion,
)
from apps.compras.models import (
    AplicacionAbastecimiento,
    EstadoCompra,
    EvaluacionAbastecimiento,
    LineaCompra,
    OrdenCompra,
    Proveedor,
    ProveedorMaterial,
)
from apps.cuentas.models import Bitacora, Rol
from apps.inventario.models import EstadoReserva, Reserva
from apps.produccion.models import Lote, OrdenTrabajo
from apps.ventas.models import Canal, EstadoPedido, LineaPedido, Pedido

pytestmark = pytest.mark.django_db


@pytest.fixture
def caso(empresa, variante, crear_usuario):
    dueno = crear_usuario()
    material = Material.objects.create(
        codigo="CU-82",
        nombre="Cuero HU82",
        tipo="cuero",
        unidad="piel",
        stock_fisico=3,
        stock_reservado=2,
    )
    lista = ListaMateriales.objects.create(
        variante=variante, version=1, vigente_desde=timezone.localdate()
    )
    componente = LineaLista.objects.create(lista=lista, material=material, cantidad=Decimal("0.4"))
    proveedor = Proveedor.objects.create(nombre="Proveedor HU82", condicion_pago="Contado")
    oferta = ProveedorMaterial.objects.create(
        proveedor=proveedor,
        material=material,
        plazo_dias=3,
        plazo_peak_dias=7,
        lote_minimo=1,
        precio_neto=1000,
    )
    pedido = Pedido.objects.create(
        numero=982, cliente=empresa, canal=Canal.PORTAL, creado_por=dueno
    )
    linea = LineaPedido.objects.create(
        pedido=pedido, variante=variante, cantidad=10, precio_neto=1000
    )
    return {
        "dueno": dueno,
        "material": material,
        "componente": componente,
        "oferta": oferta,
        "pedido": pedido,
        "linea": linea,
    }


def _datos(caso):
    return calcular_disponibilidad(usuario=caso["dueno"])


def _guardar(caso):
    return guardar_evaluacion(usuario=caso["dueno"], clave=uuid4())


def _aplicar(caso, evaluacion):
    return aplicar_alternativa(
        usuario=caso["dueno"],
        evaluacion_id=evaluacion.pk,
        oferta_id=caso["oferta"].pk,
        motivo="Cubrir pedidos pendientes",
    )


def test_referencia_diez_correas_y_lectura_sin_efectos(caso):
    datos = _datos(caso)
    material = datos["materiales"][0]
    assert Decimal(material["disponible"]) == 1
    assert Decimal(material["necesidad"]) == 4
    assert Decimal(material["neto"]) == 3
    assert Decimal(material["alternativas"][0]["cantidad"]) == 3
    assert Decimal(datos["pedidos"][0]["filas"][0]["faltante_hoy"]) == 3
    assert not OrdenCompra.objects.exists()
    assert not EvaluacionAbastecimiento.objects.exists()
    caso["material"].refresh_from_db()
    assert caso["material"].stock_fisico == 3


@pytest.mark.parametrize(
    "estado",
    [
        EstadoPedido.CANCELADO,
        EstadoPedido.RECHAZADO,
        EstadoPedido.PENDIENTE_PAGO,
        EstadoPedido.ENTREGADO,
        EstadoPedido.DESPACHADO,
    ],
)
def test_excluye_pedidos_sin_demanda(caso, estado):
    caso["pedido"].estado = estado
    caso["pedido"].save()
    assert not _datos(caso)["pedidos"]


def test_reserva_propia_no_se_recalcula_con_receta_nueva(caso):
    p, m = caso["pedido"], caso["material"]
    p.estado = EstadoPedido.EN_PRODUCCION
    p.save()
    Reserva.objects.create(
        pedido=p,
        material=m,
        cantidad=4,
        consumida=2,
        distribucion={str(caso["linea"].pk): [10, "4"]},
    )
    caso["componente"].cantidad = 9
    caso["componente"].save()
    datos = _datos(caso)
    fila = datos["pedidos"][0]["filas"][0]
    assert Decimal(fila["original"]) == 4
    assert Decimal(fila["reserva"]) == 2
    assert Decimal(fila["adicional"]) == 0
    assert Decimal(fila["consumida_reserva"]) == 2
    assert Decimal(datos["materiales"][0]["neto"]) == 0


def test_hueco_consumido_permanece_y_no_se_suma_dos_veces(caso):
    p, m = caso["pedido"], caso["material"]
    Reserva.objects.create(
        pedido=p,
        material=m,
        cantidad=4,
        consumida=2,
        descontada=2,
        sin_cubrir=2,
        estado=EstadoReserva.CONSUMIDA,
    )
    p.estado = EstadoPedido.ENTREGADO
    p.save()
    m.stock_fisico = 0
    m.stock_reservado = 0
    m.save()
    datos = _datos(caso)
    assert not datos["pedidos"]
    assert Decimal(datos["materiales"][0]["hueco"]) == 2
    assert Decimal(datos["materiales"][0]["neto"]) == 2
    Reserva.objects.update(conciliada_cantidad=2, conciliada_en=timezone.now())
    assert not _datos(caso)["materiales"]


def test_merma_faltante_y_holgura_no_se_confunden(caso):
    Reserva.objects.create(
        pedido=caso["pedido"], material=caso["material"], cantidad=4, descontada=2
    )
    datos = _datos(caso)
    assert Decimal(datos["pedidos"][0]["filas"][0]["adicional"]) == 2
    assert Decimal(datos["materiales"][0]["neto"]) == 1


@pytest.mark.parametrize(
    "estado", [EstadoCompra.APROBADA, EstadoCompra.EMITIDA, EstadoCompra.PARCIAL]
)
def test_compras_se_netean_pero_no_son_stock_y_atrasadas_se_advierten(caso, estado):
    orden = OrdenCompra.objects.create(
        proveedor=caso["oferta"].proveedor,
        aprobado_por=caso["dueno"],
        clave_operacion=uuid4(),
        fecha_estimada=timezone.localdate() - timedelta(days=1),
        estado=estado,
    )
    LineaCompra.objects.create(
        orden=orden, material=caso["material"], cantidad=3, recibida=1, precio_neto=1000
    )
    datos = _datos(caso)
    m = datos["materiales"][0]
    assert Decimal(m["faltante"]) == 3
    assert Decimal(m["compras_pendientes"]) == 2
    assert Decimal(m["neto"]) == 1
    assert m["compras"][0]["atrasada"]
    assert m["compras"][0]["emitida"] == (estado != EstadoCompra.APROBADA)


def test_no_asigna_el_mismo_libre_a_dos_pedidos_y_compromiso_va_primero(caso):
    p = Pedido.objects.create(
        numero=983, cliente=caso["pedido"].cliente, estado=EstadoPedido.CONFIRMADO
    )
    LineaPedido.objects.create(
        pedido=p, variante=caso["linea"].variante, cantidad=10, precio_neto=1000
    )
    datos = _datos(caso)
    assert [p["numero"] for p in datos["pedidos"]] == [983, 982]
    assert [Decimal(p["filas"][0]["libre_asignado"]) for p in datos["pedidos"]] == [1, 0]
    assert Decimal(datos["materiales"][0]["neto"]) == 7


def test_lote_teorico_usa_distribucion_congelada(caso):
    Reserva.objects.create(
        pedido=caso["pedido"],
        material=caso["material"],
        cantidad=4,
        distribucion={str(caso["linea"].pk): [10, "4"]},
    )
    orden = OrdenTrabajo.objects.create(
        numero=982, pedido=caso["pedido"], creada_por=caso["dueno"], clave_operacion=uuid4()
    )
    Lote.objects.create(orden=orden, linea_pedido=caso["linea"], posicion=1, cantidad=5)
    assert Decimal(_datos(caso)["pedidos"][0]["lotes"][0]["teorico"][0]["cantidad"]) == 2


def test_sin_lista_bloquea_compra_de_evaluacion_incompleta(caso, variante):
    otra = (
        variante.producto.variantes.exclude(pk=variante.pk).first()
        if hasattr(variante.producto, "variantes")
        else None
    )
    if otra is None:
        from apps.catalogo.models import Variante

        otra = Variante.objects.exclude(pk=variante.pk).first()
    LineaPedido.objects.create(pedido=caso["pedido"], variante=otra, cantidad=1, precio_neto=1000)
    evaluacion = _guardar(caso)
    assert evaluacion.datos["errores"]
    with pytest.raises(ValidationError, match="listas"):
        _aplicar(caso, evaluacion)
    assert not OrdenCompra.objects.exists()


def test_guardar_y_aplicar_idempotentes_auditados_y_sin_recibir(caso):
    clave = uuid4()
    evaluacion = guardar_evaluacion(usuario=caso["dueno"], clave=clave)
    caso["componente"].refresh_from_db()
    assert guardar_evaluacion(usuario=caso["dueno"], clave=clave).pk == evaluacion.pk
    resultado = _aplicar(caso, evaluacion)
    assert _aplicar(caso, evaluacion).pk == resultado.pk
    assert OrdenCompra.objects.count() == 1
    assert resultado.orden.estado == EstadoCompra.APROBADA
    assert resultado.orden.lineas.get().cantidad == 3
    assert Bitacora.objects.filter(accion="aplicar_abastecimiento").exists()
    caso["material"].refresh_from_db()
    assert caso["material"].stock_fisico == 3


@pytest.mark.parametrize("cambio", ["stock", "receta", "oferta", "pedido", "nueva_compra"])
def test_rechaza_fotografia_desactualizada(caso, cambio):
    evaluacion = _guardar(caso)
    if cambio == "stock":
        Material.objects.update(stock_fisico=4)
    elif cambio == "receta":
        LineaLista.objects.update(cantidad=Decimal("0.5"))
    elif cambio == "oferta":
        ProveedorMaterial.objects.update(precio_neto=1200)
    elif cambio == "pedido":
        LineaPedido.objects.update(cantidad=11)
    else:
        orden = OrdenCompra.objects.create(
            proveedor=caso["oferta"].proveedor,
            aprobado_por=caso["dueno"],
            clave_operacion=uuid4(),
            fecha_estimada=timezone.localdate(),
        )
        LineaCompra.objects.create(
            orden=orden, material=caso["material"], cantidad=1, precio_neto=1000
        )
    with pytest.raises(ValidationError, match="Cambió"):
        _aplicar(caso, evaluacion)
    assert not AplicacionAbastecimiento.objects.exists()


def test_aprobacion_reutiliza_limites_y_revierte_todo(caso):
    caso["material"].tope_mensual = 1
    caso["material"].save()
    evaluacion = _guardar(caso)
    with pytest.raises(ValidationError, match="tope"):
        _aplicar(caso, evaluacion)
    assert not OrdenCompra.objects.exists()
    assert not AplicacionAbastecimiento.objects.exists()


def test_rollback_de_guardado_y_aplicacion(caso):
    with pytest.raises(ValueError), transaction.atomic():
        evaluacion = _guardar(caso)
        _aplicar(caso, evaluacion)
        raise ValueError("revertir")
    assert not EvaluacionAbastecimiento.objects.exists()
    assert not OrdenCompra.objects.exists()
    assert not Bitacora.objects.filter(accion="evaluar_abastecimiento").exists()


def test_sin_proveedor_no_inventa_propuesta(caso):
    ProveedorMaterial.objects.all().delete()
    assert not _datos(caso)["materiales"][0]["alternativas"]


def test_admin_consulta_y_guarda_pero_no_aprueba(caso, jefe_bodega):
    calcular_disponibilidad(usuario=jefe_bodega)
    guardar_evaluacion(usuario=jefe_bodega, clave=uuid4())
    evaluacion = _guardar(caso)
    with pytest.raises(PermissionDenied):
        aplicar_alternativa(
            usuario=jefe_bodega,
            evaluacion_id=evaluacion.pk,
            oferta_id=caso["oferta"].pk,
            motivo="No autorizado",
        )


@pytest.mark.parametrize("rol", [Rol.OPERARIO, Rol.CLIENTE_EMPRESA, Rol.CONSUMIDOR])
def test_permisos_negativos_vistas_y_servicios(caso, crear_usuario, client, rol):
    usuario = crear_usuario(rol=rol)
    evaluacion = _guardar(caso)
    client.force_login(usuario)
    for url in [
        reverse("disponibilidad_materiales"),
        reverse("evaluacion_abastecimiento", args=[evaluacion.pk]),
    ]:
        assert client.get(url).status_code == 403
    assert (
        client.post(
            reverse("aplicar_abastecimiento", args=[evaluacion.pk]),
            {"oferta": caso["oferta"].pk, "motivo": "x"},
        ).status_code
        == 403
    )
    with pytest.raises(PermissionDenied):
        calcular_disponibilidad(usuario=usuario)


def test_pantallas_csrf_metodos_y_no_cache(caso, client, con_totp):
    client.force_login(con_totp(caso["dueno"]))
    url = reverse("disponibilidad_materiales")
    respuesta = client.get(url)
    assert respuesta.status_code == 200
    assert "no-store" in respuesta.headers["Cache-Control"]
    assert not EvaluacionAbastecimiento.objects.exists()
    respuesta = client.post(url, {"clave": str(uuid4())})
    evaluacion = EvaluacionAbastecimiento.objects.get()
    assert respuesta.status_code == 302
    assert client.get(respuesta.url).status_code == 200
    assert client.get(reverse("aplicar_abastecimiento", args=[evaluacion.pk])).status_code == 405
    estricto = Client(enforce_csrf_checks=True)
    estricto.force_login(caso["dueno"])
    assert estricto.post(url, {"clave": str(uuid4())}).status_code == 403


def test_clave_ajena_y_oferta_manipulada(caso, jefe_bodega):
    clave = uuid4()
    evaluacion = guardar_evaluacion(usuario=caso["dueno"], clave=clave)
    with pytest.raises(ValidationError, match="clave"):
        guardar_evaluacion(usuario=jefe_bodega, clave=clave)
    with pytest.raises(ValidationError, match="alternativa"):
        aplicar_alternativa(
            usuario=caso["dueno"], evaluacion_id=evaluacion.pk, oferta_id=99999, motivo="x"
        )
    with pytest.raises(ValidationError, match="motivo"):
        aplicar_alternativa(
            usuario=caso["dueno"],
            evaluacion_id=evaluacion.pk,
            oferta_id=caso["oferta"].pk,
            motivo="",
        )


def test_vistas_aprobar_errores_no_existentes_y_motivo(caso, client, con_totp):
    client.force_login(con_totp(caso["dueno"]))
    evaluacion = _guardar(caso)
    url = reverse("aplicar_abastecimiento", args=[evaluacion.pk])
    assert client.post(url, {"oferta": caso["oferta"].pk}).status_code == 302
    assert not OrdenCompra.objects.exists()
    respuesta = client.post(url, {"oferta": 99999, "motivo": "Revisar"}, follow=True)
    assert "no pertenece" in respuesta.content.decode()
    assert (
        client.post(
            reverse("aplicar_abastecimiento", args=[99999]),
            {"oferta": caso["oferta"].pk, "motivo": "Revisar"},
        ).status_code
        == 404
    )
    assert (
        client.post(url, {"oferta": caso["oferta"].pk, "motivo": "Compra necesaria"}).status_code
        == 302
    )
    assert OrdenCompra.objects.count() == 1


def test_vista_guardar_clave_ajena_muestra_error(caso, jefe_bodega, client, con_totp):
    evaluacion = _guardar(caso)
    client.force_login(con_totp(jefe_bodega))
    respuesta = client.post(reverse("disponibilidad_materiales"), {"clave": evaluacion.clave})
    assert respuesta.status_code == 200
    assert "pertenece a otra" in respuesta.content.decode()


def test_no_puede_cambiar_decision_aplicada(caso):
    evaluacion = _guardar(caso)
    _aplicar(caso, evaluacion)
    with pytest.raises(ValidationError, match="otra decisión"):
        aplicar_alternativa(
            usuario=caso["dueno"],
            evaluacion_id=evaluacion.pk,
            oferta_id=caso["oferta"].pk,
            motivo="Cambiar motivo",
        )


def test_holgura_y_entrega_parcial_en_pedido_sin_reserva(caso):
    caso["linea"].cantidad_entregada = 5
    caso["linea"].save()
    caso["componente"].holgura_pct = 5
    caso["componente"].save()
    datos = _datos(caso)
    assert Decimal(datos["materiales"][0]["necesidad"]) == Decimal("2.10")


def test_peak_multiplo_y_compra_cubierta_sin_otra_sugerencia(caso):
    from apps.planificacion.models import ParametrosPlanificacion

    ParametrosPlanificacion.objects.filter(pk=1).update(meses_peak=",".join(map(str, range(1, 13))))
    caso["oferta"].lote_minimo = 2
    caso["oferta"].save()
    alternativa = _datos(caso)["materiales"][0]["alternativas"][0]
    assert alternativa["plazo"] == 7
    assert Decimal(alternativa["cantidad"]) == 4
    evaluacion = _guardar(caso)
    _aplicar(caso, evaluacion)
    assert not _datos(caso)["materiales"][0]["alternativas"]


def test_pedido_nuevo_sin_reserva_lote_teorico_y_linea_entregada(caso):
    orden = OrdenTrabajo.objects.create(
        numero=982, pedido=caso["pedido"], creada_por=caso["dueno"], clave_operacion=uuid4()
    )
    Lote.objects.create(orden=orden, linea_pedido=caso["linea"], posicion=1, cantidad=5)
    assert Decimal(_datos(caso)["pedidos"][0]["lotes"][0]["teorico"][0]["cantidad"]) == 2
    caso["linea"].cantidad_entregada = 10
    caso["linea"].save()
    assert not _datos(caso)["materiales"]


def test_treinta_pedidos_sin_consultas_por_pedido(caso, django_assert_max_num_queries):
    pedidos = Pedido.objects.bulk_create(
        [Pedido(numero=1000 + i, cliente=caso["pedido"].cliente) for i in range(29)]
    )
    LineaPedido.objects.bulk_create(
        [
            LineaPedido(
                pedido=pedido, variante=caso["linea"].variante, cantidad=10, precio_neto=1000
            )
            for pedido in pedidos
        ]
    )
    with django_assert_max_num_queries(16):
        datos = _datos(caso)
    assert len(datos["pedidos"]) == 30
    assert Decimal(datos["materiales"][0]["necesidad"]) == 120
