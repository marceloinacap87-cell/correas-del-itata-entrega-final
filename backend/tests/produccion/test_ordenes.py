"""Generación de lotes desde ventas y protección contra reintentos."""

from concurrent.futures import ThreadPoolExecutor
from decimal import Decimal
from threading import Barrier
from uuid import uuid4

import pytest
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import connection, connections, transaction
from django.test import Client
from django.urls import reverse
from django.utils import timezone

from apps.catalogo.models import LineaLista, ListaMateriales, Material, TipoMaterial, Unidad
from apps.cuentas.models import Bitacora, Rol
from apps.flujo.bandejas import por_atender
from apps.flujo.etapas import Etapa
from apps.flujo.trazabilidad import linea_de_tiempo
from apps.inventario.models import EstadoReserva, MovimientoInventario, Reserva, TipoMovimiento
from apps.inventario.reservas import reservar_materiales
from apps.notificaciones.models import Aviso, Recepcion
from apps.notificaciones.services import procesar_pendientes
from apps.planificacion.models import Estacion, TiempoEstandar
from apps.produccion.avances import registrar_avance
from apps.produccion.etiquetas import qr_lote
from apps.produccion.models import (
    Conflicto,
    Defecto,
    EstadoProduccion,
    EventoTaller,
    OrdenTrabajo,
    PlanCorte,
    RegistroAvance,
)
from apps.produccion.recepciones import lote_recibido
from apps.produccion.services import generar_orden
from apps.ventas.despachos import registrar_despacho
from apps.ventas.models import Canal, Despacho, EstadoDespacho, EstadoPedido, LineaPedido, Pedido

pytestmark = pytest.mark.django_db


@pytest.fixture
def dueno(crear_usuario, con_totp):
    return con_totp(crear_usuario(rol=Rol.DUENO))


@pytest.fixture
def pedido(dueno, empresa, variante, catalogo):
    pedido = Pedido.objects.create(
        numero=123,
        cliente=empresa,
        canal=Canal.PRESENCIAL,
        creado_por=dueno,
        estado=EstadoPedido.CONFIRMADO,
    )
    LineaPedido.objects.create(
        pedido=pedido,
        variante=variante,
        cantidad=105,
        cantidad_entregada=10,
        precio_neto=10000,
    )
    otra = catalogo["C3-L"].variantes.first()
    LineaPedido.objects.create(pedido=pedido, variante=otra, cantidad=17, precio_neto=9000)
    return pedido


def test_previsualiza_y_genera_una_orden_por_pedido(client, dueno, pedido):
    client.force_login(dueno)
    url = reverse("produccion:preparar", args=[pedido.numero])
    assert (
        "Preparar orden de trabajo"
        in client.get(reverse("ventas:detalle", args=[pedido.numero])).content.decode()
    )
    inicial = client.get(url)
    assert [lote.cantidad for lote in inicial.context["propuesta"]] == [50, 45, 17]
    datos = {"maximo": 30, "clave": str(uuid4())}
    previa = client.post(url, {**datos, "accion": "previsualizar"})
    assert [lote.cantidad for lote in previa.context["propuesta"]] == [30, 30, 30, 5, 17]
    assert not OrdenTrabajo.objects.exists()
    generada = client.post(url, {**datos, "accion": "generar"}, follow=True)
    assert "Lotes de producción" in generada.content.decode()
    orden = OrdenTrabajo.objects.get()
    client.post(url, {**datos, "accion": "generar"})
    client.post(url, {**datos, "accion": "generar", "clave": str(uuid4())})
    assert OrdenTrabajo.objects.count() == 1
    assert list(orden.lotes.values_list("cantidad", flat=True)) == [30, 30, 30, 5, 17]
    assert orden.lotes.values("codigo_qr").distinct().count() == 5
    assert Bitacora.objects.filter(accion="generar_orden_trabajo", entidad_id=orden.pk).count() == 1


def test_exige_dueno_y_pedido_confirmado(client, dueno, pedido, crear_usuario):
    url = reverse("produccion:preparar", args=[pedido.numero])
    datos = {"accion": "generar", "maximo": 50, "clave": str(uuid4())}
    client.force_login(crear_usuario(rol=Rol.JEFE_COMERCIAL))
    assert client.get(url).status_code == 403
    assert client.post(url, datos).status_code == 403
    client.force_login(crear_usuario(rol=Rol.JEFE_PRODUCCION))
    assert client.get(reverse("produccion:bandeja")).status_code == 200
    assert client.get(url).status_code == 200
    client.force_login(dueno)
    pedido.estado = EstadoPedido.APROBADO
    pedido.save(update_fields=["estado"])
    assert "aceptar la propuesta" in client.post(url, datos).content.decode()
    assert not OrdenTrabajo.objects.exists()


def test_etiqueta_reutiliza_el_qr_y_registra_la_emision(client, dueno, pedido, monkeypatch):
    monkeypatch.setattr("apps.produccion.views.generar_pdf", lambda html: None)
    orden = generar_orden(usuario=dueno, numero_pedido=pedido.numero, maximo=50, clave=uuid4())
    lote = orden.lotes.first()
    url = reverse("produccion:etiqueta", args=[orden.numero, lote.posicion])
    client.force_login(dueno)
    assert client.get(url).status_code == 405
    original = client.post(url)
    repetida = client.post(url)
    assert original.status_code == repetida.status_code == 200
    assert original.context["qr"] == repetida.context["qr"] == qr_lote(str(lote.codigo_qr))
    otro = orden.lotes.last()
    assert qr_lote(str(otro.codigo_qr)) != original.context["qr"]
    assert pedido.cliente.razon_social not in original.content.decode()
    assert orden.lotes.count() == 3
    assert Bitacora.objects.filter(accion="emitir_etiqueta_lote", entidad_id=lote.pk).count() == 2


def test_etiqueta_pdf_permiso_y_lote_inexistente(client, dueno, pedido, crear_usuario, monkeypatch):
    monkeypatch.setattr("apps.produccion.views.generar_pdf", lambda html: b"%PDF-prueba")
    orden = generar_orden(usuario=dueno, numero_pedido=pedido.numero, maximo=50, clave=uuid4())
    url = reverse("produccion:etiqueta", args=[orden.numero, 1])
    client.force_login(crear_usuario(rol=Rol.CLIENTE_EMPRESA, cliente=pedido.cliente))
    assert client.post(url).status_code == 403
    client.force_login(dueno)
    assert client.post(reverse("produccion:etiqueta", args=[orden.numero, 999])).status_code == 404
    respuesta = client.post(url)
    assert respuesta["Content-Type"] == "application/pdf"
    assert respuesta["Content-Disposition"] == f'inline; filename="ot-{orden.numero}-lote-1.pdf"'


def test_taller_respeta_estacion_cantidades_y_reintentos(client, dueno, pedido, crear_usuario):
    operador = crear_usuario(rol=Rol.OPERARIO)
    otro = crear_usuario(rol=Rol.OPERARIO)
    corte = Estacion.objects.create(nombre="Corte", orden=1, responsable=operador)
    control = Estacion.objects.create(nombre="Control", orden=2, responsable=otro)
    orden = generar_orden(usuario=dueno, numero_pedido=pedido.numero, maximo=50, clave=uuid4())
    lote = orden.lotes.first()
    url = reverse("produccion:taller_lote", args=[lote.codigo_qr])
    client.force_login(operador)
    buscar = reverse("produccion:escanear")
    assert "wasm-unsafe-eval" in client.get(buscar)["Content-Security-Policy"]
    assert client.get(buscar, {"codigo": str(lote.codigo_qr)}).url == url
    assert "Registrar inicio" in client.get(url).content.decode()
    inicio = {"estacion": corte.pk, "tipo": "inicio", "cantidad": 50, "clave": str(uuid4())}
    client.post(url, inicio)
    client.post(url, inicio)
    assert RegistroAvance.objects.count() == 1
    assert "Registrar término" in client.get(url).content.decode()
    pedido.refresh_from_db()
    assert pedido.estado == EstadoPedido.EN_PRODUCCION
    termino = {**inicio, "tipo": "termino", "cantidad": 20, "clave": str(uuid4())}
    client.force_login(otro)
    assert client.post(url, termino).status_code == 302
    assert RegistroAvance.objects.get(clave_cliente=termino["clave"]).usuario == otro
    previo = {"estacion": control.pk, "tipo": "inicio", "cantidad": 21, "clave": str(uuid4())}
    assert "hasta 20 correas" in client.post(url, previo, follow=True).content.decode()
    client.post(url, {**previo, "cantidad": 20})
    client.post(url, {**previo, "tipo": "termino", "cantidad": 20, "clave": str(uuid4())})
    lote.refresh_from_db()
    assert lote.estado == EstadoProduccion.EN_CURSO
    client.force_login(operador)
    client.post(url, {**termino, "cantidad": 30, "clave": str(uuid4())})
    client.force_login(otro)
    client.post(url, {**previo, "cantidad": 30, "clave": str(uuid4())})
    final = {**previo, "tipo": "termino", "cantidad": 30, "clave": str(uuid4())}
    client.post(url, final)
    client.post(url, final)
    lote.refresh_from_db()
    assert lote.estado == EstadoProduccion.TERMINADO
    assert RegistroAvance.objects.count() == 7
    assert Bitacora.objects.filter(accion="registrar_avance").count() == 7


def test_operario_completa_la_orden_con_avance_parcial(client, dueno, pedido, crear_usuario):
    operador = crear_usuario(rol=Rol.OPERARIO)
    corte = Estacion.objects.create(nombre="Corte", orden=1, responsable=operador)
    Estacion.objects.create(nombre="Control", orden=2)
    orden = generar_orden(usuario=dueno, numero_pedido=pedido.numero, maximo=50, clave=uuid4())
    lote = orden.lotes.first()
    url = reverse("produccion:taller_lote", args=[lote.codigo_qr])
    client.force_login(operador)
    client.post(url, {"estacion": corte.pk, "tipo": "inicio", "cantidad": 7, "clave": uuid4()})
    pagina = client.get(url)
    assert "Confirmar y completar orden" in pagina.content.decode()
    datos = {"accion": "completar_orden", "clave": pagina.context["clave_completar"]}

    respuesta = client.post(url, datos, follow=True)
    assert "Producción de la orden completada." in respuesta.content.decode()
    assert respuesta.context["clave_completar"] is None
    orden.refresh_from_db()
    assert orden.estado == EstadoProduccion.TERMINADO
    assert not orden.lotes.exclude(estado=EstadoProduccion.TERMINADO).exists()
    avances = RegistroAvance.objects.count()
    client.post(url, datos)
    assert RegistroAvance.objects.count() == avances
    pedido.refresh_from_db()
    assert pedido.estado == EstadoPedido.EN_PRODUCCION


def test_taller_muestra_estaciones_y_registra_grupos_superpuestos(
    client, dueno, pedido, crear_usuario
):
    operador = crear_usuario(rol=Rol.OPERARIO)
    otro = crear_usuario(rol=Rol.OPERARIO)
    corte = Estacion.objects.create(nombre="Corte", orden=1, responsable=operador)
    Estacion.objects.create(nombre="Control", orden=2, responsable=otro)
    orden = generar_orden(usuario=dueno, numero_pedido=pedido.numero, maximo=50, clave=uuid4())
    lote = orden.lotes.first()
    url = reverse("produccion:taller_lote", args=[lote.codigo_qr])
    client.force_login(operador)
    for texto in (
        "Corte",
        "Control",
        "Registrar inicio",
        "Registrar término",
        "Registrar trabajo ya realizado",
    ):
        assert texto in client.get(url).content.decode()
    for tipo, cantidad in (("inicio", 4), ("inicio", 5), ("termino", 6), ("trabajo_realizado", 2)):
        datos = {"estacion": corte.pk, "tipo": tipo, "cantidad": cantidad, "clave": str(uuid4())}
        assert client.post(url, datos).status_code == 302
    assert client.post(url, datos).status_code == 302
    filas = client.get(url).context["filas"]
    assert filas[0]["saldo"].en_curso == 3
    assert filas[0]["saldo"].terminadas == 8
    assert filas[1]["asignada"]
    assert RegistroAvance.objects.count() == 5


def test_publicar_plan_de_corte_y_consultarlo_en_taller(client, dueno, pedido, crear_usuario):
    orden = generar_orden(usuario=dueno, numero_pedido=pedido.numero, maximo=50, clave=uuid4())
    url = reverse("produccion:corte", args=[orden.numero])
    cliente_corte = crear_usuario(rol=Rol.OPERARIO)
    Estacion.objects.create(nombre="Corte", orden=1, responsable=cliente_corte)
    client.force_login(dueno)
    parametros = {
        "largo_piel_cm": 250,
        "ancho_piel_cm": 63,
        "extra_tira_cm": 12,
        "columnas_3": 20,
        "columnas_4": 15,
        "holgura_pct": "5",
    }
    previa = client.post(url, {"accion": "calcular", **parametros})
    assert len(previa.context["grupos"]) == 2
    assert all(piel is not None for _, _, piel in previa.context["grupos"])
    assert "Primera piel" in previa.content.decode()
    assert not PlanCorte.objects.exists()
    datos = {"accion": "publicar", "ficha": previa.context["ficha"]}
    assert client.post(url, datos).status_code == 302
    assert client.post(url, datos).status_code == 302
    plan = PlanCorte.objects.get()
    assert sum(plan.grupos.values_list("correas", flat=True)) == 112
    assert Bitacora.objects.filter(accion="publicar_plan_corte").count() == 1
    taller = reverse("produccion:corte_taller", args=[orden.lotes.first().codigo_qr])
    client.force_login(cliente_corte)
    assert "Plan publicado" in client.get(taller).content.decode()
    assert client.post(url, datos).status_code == 403
    client.force_login(crear_usuario(rol=Rol.OPERARIO))
    assert "Plan publicado" in client.get(taller).content.decode()


def test_defecto_descuenta_merma_una_vez_y_repone_las_descartadas(
    client, dueno, pedido, crear_usuario
):
    operario = crear_usuario(rol=Rol.OPERARIO)
    estacion = Estacion.objects.create(nombre="Corte", orden=1, responsable=operario)
    orden = generar_orden(usuario=dueno, numero_pedido=pedido.numero, maximo=50, clave=uuid4())
    lote = orden.lotes.first()
    material = Material.objects.create(
        codigo="CUE-Q",
        nombre="Cuero de prueba",
        tipo=TipoMaterial.CUERO,
        unidad=Unidad.PIEL,
        stock_fisico=8,
        stock_reservado=7,
    )
    lista = ListaMateriales.objects.create(
        variante=lote.linea_pedido.variante,
        version=1,
        vigente_desde=timezone.localdate(),
    )
    LineaLista.objects.create(lista=lista, material=material, cantidad=Decimal("0.04"))
    client.force_login(operario)
    url = reverse("produccion:taller_lote", args=[lote.codigo_qr])
    client.post(
        url, {"estacion": estacion.pk, "tipo": "inicio", "cantidad": 50, "clave": str(uuid4())}
    )
    descarte = {
        "accion": "defecto",
        "estacion": estacion.pk,
        "causa": "Corte irregular",
        "cantidad": 5,
        "resolucion": "descartar",
        "material": material.pk,
        "merma": "2",
        "clave": str(uuid4()),
    }
    respuesta = client.post(url, descarte, follow=True)
    assert "afectaría las reservas" in respuesta.content.decode()
    assert not Defecto.objects.exists() and not MovimientoInventario.objects.exists()
    datos = {**descarte, "merma": "0.50"}
    client.post(url, datos)
    client.post(url, datos)
    material.refresh_from_db()
    assert material.stock_fisico == Decimal("7.50") and material.stock_reservado == 7
    defecto = Defecto.objects.get()
    assert defecto.movimiento.tipo == TipoMovimiento.MERMA
    assert defecto.movimiento.cantidad == Decimal("-0.50")
    assert MovimientoInventario.objects.count() == 1
    assert Bitacora.objects.filter(accion="registrar_defecto", entidad_id=defecto.pk).count() == 1
    termino = {"estacion": estacion.pk, "tipo": "termino", "cantidad": 50, "clave": str(uuid4())}
    assert "hasta 45 correas" in client.post(url, termino, follow=True).content.decode()
    client.post(url, {**termino, "cantidad": 45})
    lote.refresh_from_db()
    # Las 5 descartadas se reponen: el lote sigue en curso con 5 correas por cortar.
    assert lote.estado == EstadoProduccion.EN_CURSO
    assert (
        "hasta 5 correas"
        in client.post(
            url, {**termino, "tipo": "inicio", "cantidad": 6, "clave": str(uuid4())}, follow=True
        ).content.decode()
    )
    client.post(url, {**termino, "tipo": "inicio", "cantidad": 5, "clave": str(uuid4())})
    client.post(url, {**termino, "cantidad": 5, "clave": str(uuid4())})
    lote.refresh_from_db()
    assert lote.estado == EstadoProduccion.TERMINADO


def test_despacho_parcial_respeta_terminadas_y_confirma_entrega(
    client, dueno, pedido, crear_usuario, jefe_comercial, con_totp
):
    operario = crear_usuario(rol=Rol.OPERARIO)
    corte = Estacion.objects.create(nombre="Corte", orden=1, responsable=operario)
    control = Estacion.objects.create(nombre="Control", orden=2, responsable=operario)
    orden = generar_orden(usuario=dueno, numero_pedido=pedido.numero, maximo=50, clave=uuid4())
    lote = orden.lotes.first()
    for estacion, cantidad in ((corte, 50), (control, 30)):
        for tipo in ("inicio", "termino"):
            registrar_avance(
                usuario=operario,
                codigo=lote.codigo_qr,
                estacion_id=estacion.pk,
                tipo=tipo,
                cantidad=cantidad,
                clave=uuid4(),
            )
    lote_recibido(lote, usuario=dueno, conformes=30)
    url = reverse("ventas:despachos", args=[pedido.numero])
    datos = {"medio": "courier", "bultos": 1, "seguimiento": "ABC-1", "clave": str(uuid4())}
    campo = f"lote_{lote.pk}"
    client.force_login(operario)
    assert client.post(url, {**datos, campo: 1}).status_code == 403
    client.force_login(con_totp(jefe_comercial))
    assert "solo 30 correas" in client.post(url, {**datos, campo: 31}).content.decode()
    assert not Despacho.objects.exists()
    client.post(url, {**datos, campo: 20})
    client.post(url, {**datos, campo: 20})
    despacho = Despacho.objects.get()
    linea = lote.linea_pedido
    linea.refresh_from_db()
    assert linea.cantidad_entregada == 10  # lo enviado todavía no se ha entregado
    assert (
        "solo 10 correas"
        in client.post(url, {**datos, "clave": str(uuid4()), campo: 11}).content.decode()
    )
    resolver = reverse("ventas:resolver_despacho", args=[pedido.numero, despacho.pk])
    client.post(resolver, {"estado": "entregado"})
    client.post(resolver, {"estado": "entregado"})
    linea.refresh_from_db()
    pedido.refresh_from_db()
    assert linea.cantidad_entregada == 30
    assert pedido.estado == EstadoPedido.PARCIALMENTE_DESPACHADO

    client.post(url, {**datos, "clave": str(uuid4()), campo: 10})
    segundo = Despacho.objects.exclude(pk=despacho.pk).get()
    resolver = reverse("ventas:resolver_despacho", args=[pedido.numero, segundo.pk])
    client.post(resolver, {"estado": "fallido", "motivo": "El bulto volvió al taller"})
    segundo.refresh_from_db()
    assert segundo.estado == EstadoDespacho.FALLIDO
    assert client.post(url, {**datos, "clave": str(uuid4()), campo: 10}).status_code == 302
    assert Despacho.objects.count() == 3


def test_sincronizacion_individual_con_csrf_conflicto_y_reenvio(dueno, pedido, crear_usuario):
    operario = crear_usuario(rol=Rol.OPERARIO)
    estacion = Estacion.objects.create(nombre="Corte", orden=1, responsable=operario)
    material = Material.objects.create(
        codigo="CU-SINC",
        nombre="Cuero",
        tipo=TipoMaterial.CUERO,
        unidad=Unidad.PIEL,
        stock_fisico=7,
    )
    for linea in pedido.lineas.all():
        lista = ListaMateriales.objects.create(
            variante=linea.variante, version=1, vigente_desde=timezone.localdate()
        )
        LineaLista.objects.create(lista=lista, material=material, cantidad=Decimal("0.010001"))
    with transaction.atomic():
        reservar_materiales(Pedido.objects.select_for_update().get(pk=pedido.pk))
    LineaLista.objects.filter(material=material).update(cantidad=1)
    orden = generar_orden(usuario=dueno, numero_pedido=pedido.numero, maximo=50, clave=uuid4())
    lote = orden.lotes.first()
    navegador = Client(enforce_csrf_checks=True)
    api_lotes = reverse("taller_lotes_api")
    api_sync = reverse("taller_sincronizar_api")
    assert navegador.get(api_lotes).status_code == 401
    navegador.force_login(operario)
    foto = navegador.get(api_lotes)
    assert "no-store" in foto["Cache-Control"]
    assert foto.json()["usuario"] == operario.pk
    assert foto.json()["lotes"][0]["codigo"] == str(lote.codigo_qr)
    assert pedido.cliente.razon_social not in foto.content.decode()
    inicio = {
        "codigo": str(lote.codigo_qr),
        "estacion": estacion.pk,
        "cantidad": 10,
        "tipo": "inicio",
        "clave": str(uuid4()),
        "ts_dispositivo": "2026-11-10T13:00:00Z",
    }
    imposible = {**inicio, "tipo": "termino", "cantidad": 11, "clave": str(uuid4())}
    termino = {**imposible, "cantidad": 10, "clave": str(uuid4())}
    datos = {"usuario": operario.pk, "eventos": [inicio, imposible, termino]}
    assert navegador.post(api_sync, datos, content_type="application/json").status_code == 403
    cabeceras = {"HTTP_X_CSRFTOKEN": foto.json()["csrf"]}
    otra = navegador.post(
        api_sync, {**datos, "usuario": dueno.pk}, content_type="application/json", **cabeceras
    )
    assert otra.status_code == 403 and not EventoTaller.objects.exists()
    primera = navegador.post(api_sync, datos, content_type="application/json", **cabeceras)
    segunda = navegador.post(api_sync, datos, content_type="application/json", **cabeceras)
    assert [r["estado"] for r in primera.json()["resultados"]] == [
        "aplicado",
        "conflicto",
        "aplicado",
    ]
    assert [r["estado"] for r in segunda.json()["resultados"]] == [
        "duplicado",
        "conflicto",
        "duplicado",
    ]
    assert RegistroAvance.objects.count() == 2
    assert EventoTaller.objects.filter(ocurrido_dispositivo__isnull=False).count() == 3
    assert Conflicto.objects.count() == 1
    material.refresh_from_db()
    reserva = Reserva.objects.get()
    assert reserva.consumida == Decimal("0.10") and reserva.pendiente == Decimal("1.03")
    assert (
        material.stock_fisico == Decimal("6.90") and material.stock_reservado == reserva.pendiente
    )
    movimiento = MovimientoInventario.objects.get(tipo=TipoMovimiento.CONSUMO)
    assert movimiento.cantidad == -reserva.consumida and movimiento.usuario == operario


@pytest.mark.django_db(transaction=True)
@pytest.mark.skipif(connection.vendor != "postgresql", reason="Requiere bloqueo de filas real")
def test_despachos_simultaneos_no_exceden_el_saldo(dueno, pedido):
    estacion = Estacion.objects.create(nombre="Control", orden=1, responsable=dueno)
    orden = generar_orden(usuario=dueno, numero_pedido=pedido.numero, maximo=50, clave=uuid4())
    lote = orden.lotes.first()
    for tipo in ("inicio", "termino"):
        registrar_avance(
            usuario=dueno,
            codigo=lote.codigo_qr,
            estacion_id=estacion.pk,
            tipo=tipo,
            cantidad=30,
            clave=uuid4(),
        )
    lote_recibido(lote, usuario=dueno, conformes=30)
    barrera = Barrier(2, timeout=10)

    def enviar() -> bool:
        try:
            barrera.wait()
            registrar_despacho(
                usuario=dueno,
                numero=pedido.numero,
                cantidades={lote.pk: 20},
                medio="retiro",
                bultos=1,
                guia="",
                seguimiento="",
                clave=uuid4(),
            )
        except ValidationError as error:
            assert "solo 10 correas" in str(error)
            return False
        finally:
            connections.close_all()
        return True

    with ThreadPoolExecutor(max_workers=2) as hilos:
        resultados = [hilos.submit(enviar) for _ in range(2)]
        assert sum(futuro.result(timeout=15) for futuro in resultados) == 1
    assert Despacho.objects.get().lineas.get().cantidad == 20


@pytest.mark.django_db(transaction=True)
@pytest.mark.skipif(connection.vendor != "postgresql", reason="Requiere bloqueo de filas real")
def test_dos_confirmaciones_simultaneas_generan_una_orden(dueno, pedido):
    barrera = Barrier(2, timeout=10)

    def enviar():
        try:
            barrera.wait()
            return generar_orden(
                usuario=dueno, numero_pedido=pedido.numero, maximo=50, clave=uuid4()
            ).pk
        finally:
            connections.close_all()

    with ThreadPoolExecutor(max_workers=2) as hilos:
        envios = [hilos.submit(enviar) for _ in range(2)]
        assert len({envio.result(timeout=15) for envio in envios}) == 1
    assert OrdenTrabajo.objects.get().lotes.count() == 3


def test_jefe_produccion_genera_orden_avisa_operario_y_pasa_pedido_a_en_produccion(
    client, dueno, pedido, crear_usuario
):
    """CA-105.1, CA-105.2 y CA-105.4: bandeja de producción, generación con QR, aviso y estado."""
    jefe_prod = crear_usuario(rol=Rol.JEFE_PRODUCCION, nombre="Sofía Producción")
    jefe_com = crear_usuario(rol=Rol.JEFE_COMERCIAL)
    operario = crear_usuario(rol=Rol.OPERARIO)
    corte = Estacion.objects.create(nombre="Corte", orden=1, responsable=operario)

    material = Material.objects.create(
        codigo="CU-105",
        nombre="Cuero HU105",
        tipo=TipoMaterial.CUERO,
        unidad=Unidad.PIEL,
        stock_fisico=Decimal("20.00"),
    )
    for linea in pedido.lineas.select_related("variante__producto"):
        TiempoEstandar.objects.get_or_create(
            producto=linea.variante.producto,
            estacion=corte,
            vigente_desde=timezone.localdate(),
            defaults={"minutos_100u": Decimal("100.00")},
        )
        lista = ListaMateriales.objects.create(
            variante=linea.variante, version=1, vigente_desde=timezone.localdate()
        )
        LineaLista.objects.create(lista=lista, material=material, cantidad=Decimal("0.05"))
    with transaction.atomic():
        reservar_materiales(Pedido.objects.select_for_update().get(pk=pedido.pk))

    # CA-105.1: aparece en la bandeja del jefe de producción con enlace directo a preparar orden.
    tareas = por_atender(jefe_prod)
    assert len(tareas) == 1
    assert tareas[0].etapa == Etapa.ORDEN
    assert tareas[0].url == reverse("produccion:preparar", args=[pedido.numero])

    # Prueba negativa del jefe comercial (CA-105.5).
    with pytest.raises(PermissionDenied):
        generar_orden(
            usuario=jefe_com,
            numero_pedido=pedido.numero,
            maximo=50,
            clave=uuid4(),
        )

    # CA-105.2: el jefe de producción genera la orden y los lotes con QR desde la pantalla.
    client.force_login(jefe_prod)
    url = reverse("produccion:preparar", args=[pedido.numero])
    assert client.get(url).status_code == 200
    respuesta = client.post(
        url,
        {"accion": "generar", "maximo": 50, "clave": str(uuid4())},
        follow=True,
    )
    assert respuesta.status_code == 200
    orden = OrdenTrabajo.objects.get(pedido=pedido)
    assert orden.creada_por == jefe_prod
    assert orden.lotes.count() == 3

    # CA-105.4: el pedido pasa a En producción y se avisa a los operarios asignados.
    pedido.refresh_from_db()
    assert pedido.estado == EstadoPedido.EN_PRODUCCION
    assert por_atender(jefe_prod) == []

    procesar_pendientes(limite=20)
    avisos_lote = Aviso.objects.filter(tipo="lote_asignado", lote__orden=orden)
    assert avisos_lote.count() == 3
    assert Recepcion.objects.for_user(operario).filter(aviso__in=avisos_lote).count() == 3


def test_reserva_incompleta_bloquea_a_produccion_y_permite_excepcion_del_dueno_con_motivo(
    client, dueno, pedido, crear_usuario
):
    """CA-105.3: sin reserva completa se bloquea salvo excepción del dueño con motivo auditado."""
    jefe_prod = crear_usuario(rol=Rol.JEFE_PRODUCCION)
    material = Material.objects.create(
        codigo="CU-105-F",
        nombre="Cuero faltante HU105",
        tipo=TipoMaterial.CUERO,
        unidad=Unidad.PIEL,
        stock_fisico=Decimal("10.00"),
        stock_reservado=Decimal("4.00"),
    )
    # Reserva con merma descontada sin conciliar -> reserva incompleta.
    Reserva.objects.create(
        pedido=pedido,
        material=material,
        cantidad=Decimal("5.00"),
        descontada=Decimal("1.00"),
        estado=EstadoReserva.VIGENTE,
    )

    # El jefe de producción no puede generar la orden, ni siquiera pidiendo excepción.
    with pytest.raises(ValidationError, match="reserva de materiales completa"):
        generar_orden(
            usuario=jefe_prod,
            numero_pedido=pedido.numero,
            maximo=50,
            clave=uuid4(),
        )
    with pytest.raises(PermissionDenied, match="Solo el dueño"):
        generar_orden(
            usuario=jefe_prod,
            numero_pedido=pedido.numero,
            maximo=50,
            clave=uuid4(),
            sin_reserva_completa=True,
            motivo="Intento sin permiso",
        )

    # El dueño tampoco puede sin activar la excepción y dar motivo.
    with pytest.raises(ValidationError, match="reserva de materiales completa"):
        generar_orden(
            usuario=dueno,
            numero_pedido=pedido.numero,
            maximo=50,
            clave=uuid4(),
        )
    with pytest.raises(ValidationError, match="motivo para generar"):
        generar_orden(
            usuario=dueno,
            numero_pedido=pedido.numero,
            maximo=50,
            clave=uuid4(),
            sin_reserva_completa=True,
            motivo="   ",
        )
    assert not OrdenTrabajo.objects.exists()

    # Desde la vista POST, el dueño autoriza la excepción con motivo -> queda en bitácora.
    client.force_login(dueno)
    url = reverse("produccion:preparar", args=[pedido.numero])
    html = client.get(url).content.decode()
    assert "no cuenta con la reserva completa" in html
    assert 'name="sin_reserva_completa"' in html

    client.post(
        url,
        {
            "accion": "generar",
            "maximo": 50,
            "clave": str(uuid4()),
            "sin_reserva_completa": "true",
            "motivo": "Cuero de reposición llega hoy en la tarde",
        },
    )
    orden = OrdenTrabajo.objects.get(pedido=pedido)
    entrada = Bitacora.objects.get(accion="generar_orden_sin_reserva", entidad_id=orden.pk)
    assert entrada.usuario == dueno
    assert entrada.rol == Rol.DUENO
    assert "Cuero de reposición" in entrada.motivo

    hitos = {h.clave: h for h in linea_de_tiempo(pedido, dueno)}
    assert "excepción sin reserva completa" in hitos["ordenes"].detalle
