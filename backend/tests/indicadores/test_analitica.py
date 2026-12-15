from datetime import date, timedelta
from decimal import Decimal
from uuid import uuid4

import pytest
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction
from django.test import Client
from django.urls import reverse

from apps.catalogo.models import Material
from apps.compras.models import LineaCompra, OrdenCompra, Proveedor, RecepcionCompra
from apps.cuentas.models import Bitacora, Rol
from apps.cuentas.services import registrar
from apps.indicadores.analitica import tablero
from apps.indicadores.historicos import instante, registrar_ventana, revisar
from apps.indicadores.models import RevisionHistorico, VentanaSinStock
from apps.produccion.models import Lote, OrdenTrabajo
from apps.ventas.models import Despacho, LineaDespacho, LineaPedido, Pedido, ReclamoEntrega

pytestmark = pytest.mark.django_db
MES = date(2026, 9, 1)


@pytest.fixture
def datos_analisis(empresa, variante, crear_usuario):
    usuario = crear_usuario()
    pedido = Pedido.objects.create(numero=984, cliente=empresa, canal="portal", estado="entregado")
    Pedido.objects.filter(pk=pedido.pk).update(creado_en=instante(MES))
    linea = LineaPedido.objects.create(
        pedido=pedido, variante=variante, cantidad=10, precio_neto=1000, cantidad_entregada=10
    )
    orden = OrdenTrabajo.objects.create(
        numero=984, pedido=pedido, clave_operacion=uuid4(), creada_por=usuario, estado="terminado"
    )
    OrdenTrabajo.objects.filter(pk=orden.pk).update(creada_en=instante(MES))
    lote = Lote.objects.create(
        orden=orden, linea_pedido=linea, posicion=1, cantidad=10, estado="terminado"
    )
    despacho = Despacho.objects.create(
        pedido=pedido,
        fecha=MES,
        medio="retiro",
        bultos=1,
        estado="entregado",
        clave_operacion=uuid4(),
        creado_por=usuario,
        resuelto_en=instante(MES + timedelta(days=3)),
    )
    entrega = LineaDespacho.objects.create(despacho=despacho, lote=lote, cantidad=10)
    return {
        "usuario": usuario,
        "pedido": pedido,
        "linea": linea,
        "lote": lote,
        "despacho": despacho,
        "entrega": entrega,
    }


def consultar(datos, **kwargs):
    return tablero(usuario=datos["usuario"], desde=MES, hasta=MES, **kwargs)


def revision(usuario, area="ventas", **kwargs):
    return revisar(
        usuario=usuario,
        periodo=MES,
        area=area,
        estado="completo",
        fuente="Libro de registros comprobado",
        motivo="Conciliación mensual",
        disponibilidad_revisada=True,
        clave=kwargs.pop("clave", uuid4()),
        **kwargs,
    )


def test_totales_fuentes_y_cohorte(datos_analisis):
    d = consultar(datos_analisis)
    assert d["resumen"]["entregadas"] == 10
    assert d["resumen"]["neto"] == 10000
    assert d["produccion"][0]["plan"] == 10
    assert d["produccion"][0]["terminado"] == 10
    assert d["ventas"][0]["estado"] == "Observado sin revisión"
    assert d["estados"] == {"entregado": 1}


def test_ausencia_no_es_cero_sin_revision(crear_usuario):
    usuario = crear_usuario()
    d = tablero(usuario=usuario, desde=MES, hasta=MES)
    assert d["ventas"][0]["entregadas"] is None
    revision(usuario)
    d = tablero(usuario=usuario, desde=MES, hasta=MES)
    assert d["ventas"][0]["entregadas"] == 0
    assert not d["ventas"][0]["preparado"]
    for area in ("produccion", "materiales", "compras"):
        revision(usuario, area)
    assert tablero(usuario=usuario, desde=MES, hasta=MES)["ventas"][0]["preparado"]


def test_devoluciones_solo_aceptadas_sin_multiplicar_entregas(datos_analisis):
    for aceptado in (True, False):
        ReclamoEntrega.objects.create(
            linea=datos_analisis["entrega"],
            tipo="devolucion",
            cantidad=2,
            motivo="Devolución",
            resultado="aceptado" if aceptado else "rechazado",
            usuario=datos_analisis["usuario"],
            clave=uuid4(),
            resuelto_en=instante(MES + timedelta(days=5)),
        )
    d = consultar(datos_analisis)
    assert d["resumen"]["entregadas"] == 10
    assert d["resumen"]["devueltas"] == 2
    assert d["resumen"]["neto"] == 8000


def test_fecha_efectiva_y_entregas_parciales(datos_analisis):
    LineaDespacho.objects.filter(pk=datos_analisis["entrega"].pk).update(cantidad=4)
    otro = Despacho.objects.create(
        pedido=datos_analisis["pedido"],
        fecha=date(2026, 10, 1),
        medio="retiro",
        bultos=1,
        estado="entregado",
        clave_operacion=uuid4(),
        creado_por=datos_analisis["usuario"],
        resuelto_en=instante(date(2026, 10, 1)),
    )
    LineaDespacho.objects.create(despacho=otro, lote=datos_analisis["lote"], cantidad=6)
    d = tablero(usuario=datos_analisis["usuario"], desde=MES, hasta=date(2026, 10, 1))
    assert [p["entregadas"] for p in d["ventas"]] == [4, 6]
    assert d["resumen"]["entregadas"] == 10


def test_filtros_excluyen_color_producto_y_no_alteran_global(datos_analisis):
    assert consultar(datos_analisis, color="cafe")["resumen"]["entregadas"] == 0
    assert consultar(datos_analisis, producto=9999)["ventas"][0]["entregadas"] is None
    assert (
        consultar(datos_analisis, producto=datos_analisis["linea"].variante.producto_id)["resumen"][
            "entregadas"
        ]
        == 10
    )


def test_entrega_sin_fecha_es_problema_no_venta(datos_analisis):
    Despacho.objects.update(resuelto_en=None)
    d = consultar(datos_analisis)
    assert d["resumen"]["entregadas"] == 0
    assert any("fecha efectiva" in p for p in d["calidad"][0]["problemas"])


def test_revision_desactualizada_por_cambio_de_registro(datos_analisis):
    r = revision(datos_analisis["usuario"])
    assert consultar(datos_analisis)["calidad"][0]["areas"][0]["estado"] == "Completo declarado"
    LineaDespacho.objects.update(cantidad=9)
    assert consultar(datos_analisis)["calidad"][0]["areas"][0]["estado"] == "Desactualizado"
    assert RevisionHistorico.objects.get(pk=r.pk).huella == r.huella


def test_revision_consistente_en_rango_multimes(datos_analisis):
    revision(datos_analisis["usuario"])
    d = tablero(usuario=datos_analisis["usuario"], desde=date(2026, 8, 1), hasta=date(2026, 10, 1))
    assert d["calidad"][1]["areas"][0]["estado"] == "Completo declarado"


def test_intervalo_sin_stock_idempotente_auditado_sin_cambiar_saldo(datos_analisis):
    m = Material.objects.create(
        codigo="CU84", nombre="Cuero", tipo="cuero", unidad="piel", stock_fisico=3
    )
    revision(datos_analisis["usuario"])
    campos = {
        "usuario": datos_analisis["usuario"],
        "material_id": m.pk,
        "inicio": MES,
        "fin": MES + timedelta(days=2),
        "fuente": "Acta de bodega",
        "motivo": "Faltó cuero",
        "clave": uuid4(),
    }
    a = registrar_ventana(**campos)
    assert registrar_ventana(**campos).pk == a.pk
    assert Bitacora.objects.filter(accion="registrar_sin_stock").count() == 1
    assert consultar(datos_analisis)["calidad"][0]["areas"][0]["estado"] == "Desactualizado"
    m.refresh_from_db()
    assert m.stock_fisico == 3
    with pytest.raises(ValidationError):
        registrar_ventana(**{**campos, "motivo": "Otro"})


def test_revision_idempotencia_clave_y_rollback(datos_analisis):
    clave = uuid4()
    r = revision(datos_analisis["usuario"], clave=clave)
    assert revision(datos_analisis["usuario"], clave=clave).pk == r.pk
    with pytest.raises(ValidationError):
        revision(datos_analisis["usuario"], area="compras", clave=clave)
    with pytest.raises(ValueError), transaction.atomic():
        revision(datos_analisis["usuario"], area="materiales")
        raise ValueError("revertir")
    assert RevisionHistorico.objects.count() == 1


@pytest.mark.parametrize(
    "area,estado,periodo",
    [
        ("otro", "completo", MES),
        ("ventas", "otro", MES),
        ("ventas", "completo", date(2100, 1, 1)),
        ("ventas", "parcial", date(2026, 9, 2)),
    ],
)
def test_rechaza_revisiones_invalidas(datos_analisis, area, estado, periodo):
    with pytest.raises(ValidationError):
        revisar(
            usuario=datos_analisis["usuario"],
            periodo=periodo,
            area=area,
            estado=estado,
            fuente="Prueba",
            motivo="Prueba",
            disponibilidad_revisada=False,
            clave=uuid4(),
        )


def test_demo_nunca_preparado_y_exportacion_real_bloqueada(
    datos_analisis, settings, client, con_totp
):
    settings.ES_DEMO_LOCAL = True
    for area in RevisionHistorico.Area.values:
        revision(datos_analisis["usuario"], area)
    assert not consultar(datos_analisis)["ventas"][0]["preparado"]
    client.force_login(con_totp(datos_analisis["usuario"]))
    url = reverse("exportar_historicos")
    assert (
        client.get(
            url, {"desde": "2026-09", "hasta": "2026-09", "uso": "entrenamiento"}
        ).status_code
        == 409
    )


def test_marcados_sinteticos_no_se_mezclan_fuera_demo(datos_analisis):
    registrar(
        datos_analisis["usuario"], "importar_historico_demo", datos_analisis["pedido"], "Sintético"
    )
    assert consultar(datos_analisis)["resumen"]["entregadas"] == 0


@pytest.mark.parametrize(
    "rol", [Rol.ADMINISTRACION, Rol.OPERARIO, Rol.CLIENTE_EMPRESA, Rol.CONSUMIDOR]
)
def test_permisos_negativos_en_todas_las_salidas(datos_analisis, crear_usuario, client, rol):
    u = crear_usuario(rol=rol)
    client.force_login(u)
    for nombre in ("analisis", "exportar_historicos", "calidad_historicos"):
        assert client.get(reverse(nombre)).status_code in (403, 302)
    for nombre in ("revisar_historico", "ventana_sin_stock"):
        assert client.post(reverse(nombre), {}).status_code in (403, 302)
    with pytest.raises(PermissionDenied):
        tablero(usuario=u, desde=MES, hasta=MES)
    with pytest.raises(PermissionDenied):
        revision(u)


def test_vistas_filtros_exportacion_y_no_cache(datos_analisis, client, con_totp):
    client.force_login(con_totp(datos_analisis["usuario"]))
    filtros = {"desde": "2026-09", "hasta": "2026-09"}
    respuesta = client.get(reverse("analisis"), filtros)
    assert respuesta.status_code == 200
    assert "no-store" in respuesta.headers["Cache-Control"]
    assert "datos-analisis" in respuesta.content.decode()
    csv = client.get(reverse("exportar_historicos"), filtros).content.decode("utf-8-sig")
    assert "2026-09,todos,todos,10,0,10000" in csv
    assert datos_analisis["pedido"].cliente.razon_social not in csv
    assert (
        client.get(reverse("analisis"), {"desde": "2020-01", "hasta": "2026-09"}).status_code == 400
    )
    assert client.get(reverse("exportar_historicos"), {"desde": "mal"}).status_code == 400
    assert client.get(reverse("calidad_historicos"), filtros).status_code == 200
    assert client.get(reverse("revisar_historico")).status_code == 405
    estricto = Client(enforce_csrf_checks=True)
    estricto.force_login(datos_analisis["usuario"])
    assert estricto.post(reverse("revisar_historico"), {}).status_code == 403


def test_proveedor_pondera_parciales_sin_mezclar_unidades(datos_analisis):
    m = Material.objects.create(codigo="CU84", nombre="Cuero", tipo="cuero", unidad="piel")
    proveedor = Proveedor.objects.create(nombre="Proveedor prueba", condicion_pago="Contado")
    o = OrdenCompra.objects.create(
        proveedor=proveedor,
        aprobado_por=datos_analisis["usuario"],
        fecha_estimada=MES + timedelta(days=5),
        clave_operacion=uuid4(),
    )
    OrdenCompra.objects.filter(pk=o.pk).update(creada_en=instante(MES))
    linea = LineaCompra.objects.create(orden=o, material=m, cantidad=10, precio_neto=1000)
    for cantidad, dias in [(2, 4), (8, 9)]:
        r = RecepcionCompra.objects.create(
            linea=linea,
            usuario=datos_analisis["usuario"],
            aceptada=cantidad,
            rechazada=0,
            clave_operacion=uuid4(),
        )
        RecepcionCompra.objects.filter(pk=r.pk).update(
            creada_en=instante(MES + timedelta(days=dias))
        )
    grupo = consultar(datos_analisis)["proveedores"][0]
    assert grupo["real"] == Decimal("8.00")
    assert grupo["esperado"] == 5


def test_consulta_acotada_sin_n_mensual(datos_analisis, django_assert_max_num_queries):
    with django_assert_max_num_queries(36):
        d = tablero(
            usuario=datos_analisis["usuario"], desde=date(2024, 10, 1), hasta=date(2026, 10, 1)
        )
    assert len(d["ventas"]) == 25


def test_consumo_incluye_reserva_libre_diferido_y_merma(datos_analisis):
    from django.utils import timezone

    from apps.inventario.models import MovimientoInventario, Reserva
    from apps.planificacion.models import Estacion
    from apps.produccion.models import Defecto, RegistroAvance

    material = Material.objects.create(codigo="CU84", nombre="Cuero", tipo="cuero", unidad="piel")
    reserva = Reserva.objects.create(pedido=datos_analisis["pedido"], material=material, cantidad=4)
    estacion = Estacion.objects.create(nombre="Corte", orden=1)
    avance = RegistroAvance.objects.create(
        lote=datos_analisis["lote"],
        estacion=estacion,
        usuario=datos_analisis["usuario"],
        clave_cliente=uuid4(),
        tipo="termino",
        cantidad=10,
        ocurrido_en=instante(MES),
    )
    for referencia, cantidad in [
        (f"Avance de corte {avance.pk}", -2),
        (f"Avance de corte {avance.pk} (stock libre)", -1),
        (f"Consumo diferido · reserva {reserva.pk} · recepción", Decimal("-0.5")),
    ]:
        MovimientoInventario.objects.create(
            material=material,
            usuario=datos_analisis["usuario"],
            tipo="consumo",
            cantidad=cantidad,
            referencia=referencia,
            clave_operacion=uuid4(),
            aplicado_en=timezone.now(),
        )
    merma = MovimientoInventario.objects.create(
        material=material,
        usuario=datos_analisis["usuario"],
        tipo="merma",
        cantidad=Decimal("-0.25"),
        referencia="Defecto",
        clave_operacion=uuid4(),
        aplicado_en=timezone.now(),
    )
    Defecto.objects.create(
        lote=datos_analisis["lote"],
        estacion=estacion,
        usuario=datos_analisis["usuario"],
        clave_cliente=uuid4(),
        causa="Falla",
        cantidad=1,
        resolucion="descartar",
        movimiento=merma,
    )
    fila = consultar(datos_analisis)["consumos"][0]
    assert fila["plan"] == 4
    assert fila["consumo"] == Decimal("3.5")
    assert fila["merma"] == Decimal("0.25")


def test_vistas_registros_validos_e_invalidos(datos_analisis, client, con_totp):
    client.force_login(con_totp(datos_analisis["usuario"]))
    campos = {
        "periodo": "2026-09",
        "area": "ventas",
        "estado": "completo",
        "fuente": "Registro",
        "motivo": "Revisión",
        "clave": str(uuid4()),
    }
    assert client.post(reverse("revisar_historico"), campos).status_code == 302
    assert RevisionHistorico.objects.count() == 1
    respuesta = client.post(
        reverse("revisar_historico"), {**campos, "area": "compras"}, follow=True
    )
    assert "otra revisión" in respuesta.content.decode()
    assert client.post(reverse("revisar_historico"), {}, follow=True).status_code == 200
    material = Material.objects.create(codigo="CU84", nombre="Cuero", tipo="cuero", unidad="piel")
    ventana = {
        "material": material.pk,
        "inicio": "2026-09-01",
        "fin": "2026-09-02",
        "fuente": "Registro",
        "motivo": "Faltante",
        "clave": str(uuid4()),
    }
    assert client.post(reverse("ventana_sin_stock"), ventana).status_code == 302
    assert VentanaSinStock.objects.count() == 1
    assert (
        client.post(
            reverse("ventana_sin_stock"), {**ventana, "fin": "2026-08-01"}, follow=True
        ).status_code
        == 200
    )
    assert client.post(reverse("ventana_sin_stock"), {}, follow=True).status_code == 200


def test_mes_actual_nunca_completo_y_revision_necesita_evidencia(datos_analisis):
    from django.utils import timezone

    campos = {
        "usuario": datos_analisis["usuario"],
        "periodo": timezone.localdate().replace(day=1),
        "area": "ventas",
        "estado": "completo",
        "fuente": "Acta",
        "motivo": "Comprobar",
        "disponibilidad_revisada": True,
        "clave": uuid4(),
    }
    with pytest.raises(ValidationError, match="actual"):
        revisar(**campos)
    with pytest.raises(ValidationError, match="fuente"):
        revisar(**{**campos, "periodo": MES, "fuente": ""})
    assert (
        tablero(
            usuario=datos_analisis["usuario"], desde=campos["periodo"], hasta=campos["periodo"]
        )["ventas"][0]["estado"]
        == "Mes en curso"
    )


def test_exportacion_real_permite_solo_meses_preparados(crear_usuario, client, con_totp):
    usuario = con_totp(crear_usuario())
    for area in RevisionHistorico.Area.values:
        revision(usuario, area)
    client.force_login(usuario)
    respuesta = client.get(
        reverse("exportar_historicos"),
        {"desde": "2026-08", "hasta": "2026-09", "uso": "entrenamiento"},
    )
    assert respuesta.status_code == 200
    assert "huella_ventas" in respuesta.content.decode()
    assert "2026-09,todos,todos,0,0" in respuesta.content.decode()
    assert "2026-08,todos" not in respuesta.content.decode()


def test_devolucion_filtrada_no_se_asigna_a_otro_color(datos_analisis):
    ReclamoEntrega.objects.create(
        linea=datos_analisis["entrega"],
        tipo="devolucion",
        cantidad=2,
        motivo="Devolución",
        resultado="aceptado",
        usuario=datos_analisis["usuario"],
        clave=uuid4(),
        resuelto_en=instante(MES),
    )
    assert consultar(datos_analisis, color="cafe")["resumen"]["devueltas"] == 0
