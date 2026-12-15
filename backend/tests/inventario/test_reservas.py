"""HU-11 y CA-05: aprobación, reserva atómica y liberación."""

from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from decimal import Decimal
from io import StringIO
from threading import Barrier
from uuid import uuid4

import pytest
from django.core import mail
from django.core.exceptions import ValidationError
from django.core.management import call_command
from django.db import connection, connections
from django.urls import reverse
from django.utils import timezone

from apps.catalogo.models import (
    LineaLista,
    ListaMateriales,
    Material,
    TipoMaterial,
    Unidad,
)
from apps.catalogo.services import materiales_de_pedido
from apps.cuentas.models import Bitacora, Rol
from apps.inventario.models import (
    EstadoReserva,
    MovimientoInventario,
    Reserva,
    ResultadoRevision,
    RevisionMateriales,
    TipoMovimiento,
)
from apps.planificacion.models import Estacion
from apps.produccion.avances import registrar_avance
from apps.produccion.defectos import registrar_defecto
from apps.produccion.models import RegistroAvance
from apps.produccion.services import generar_orden
from apps.ventas.aprobaciones import aprobar_pedido, confirmar_propuesta
from apps.ventas.models import Canal, EstadoPedido, LineaPedido, Pedido

pytestmark = pytest.mark.django_db


@pytest.fixture
def receta(variante):
    material = Material.objects.create(
        codigo="CU-11", nombre="Cuero", tipo=TipoMaterial.CUERO, unidad=Unidad.PIEL, stock_fisico=7
    )
    lista = ListaMateriales.objects.create(
        variante=variante, version=1, vigente_desde=timezone.localdate()
    )
    LineaLista.objects.create(lista=lista, material=material, cantidad=Decimal("0.010001"))
    return lista, material


@pytest.fixture
def dueno(crear_usuario, con_totp):
    return con_totp(crear_usuario(rol=Rol.DUENO))


def _evaluado(numero, usuario, empresa, variante):
    pedido = Pedido.objects.create(
        numero=numero,
        cliente=empresa,
        creado_por=usuario,
        canal=Canal.PRESENCIAL,
        estado=EstadoPedido.EVALUADO,
        fecha_sugerida=timezone.localdate() + timedelta(days=10),
    )
    LineaPedido.objects.create(pedido=pedido, variante=variante, cantidad=50, precio_neto=10000)
    RevisionMateriales.objects.create(
        pedido=pedido,
        resultado=ResultadoRevision.VISTO_BUENO,
        detalle=[
            {
                "codigo": "CU-11",
                "necesario": "0.51",
                "disponible": "7.00",
                "faltante": "0.00",
            }
        ],
        usuario=usuario,
        rol=usuario.rol,
        clave=uuid4(),
    )
    return pedido


def test_aprobacion_y_liberacion_desde_el_detalle(
    client, dueno, administracion, con_totp, empresa, variante, receta
):
    pedido = _evaluado(1, dueno, empresa, variante)
    _, material = receta
    url = reverse("ventas:decidir_propuesta", args=[pedido.numero])
    datos = {"accion": "aprobar", "fecha": pedido.fecha_sugerida.isoformat()}
    client.force_login(con_totp(administracion))
    assert client.post(url, datos).status_code == 403
    client.force_login(dueno)
    assert client.get(url).status_code == 405
    client.post(url, datos)
    detalle = client.post(url, datos, follow=True)
    reserva = Reserva.objects.get()
    material.refresh_from_db()
    pedido.refresh_from_db()
    assert pedido.estado == EstadoPedido.APROBADO and pedido.aprobado_por == dueno
    assert material.stock_fisico == 7 and material.stock_reservado == Decimal("0.51")
    assert detalle.context["materiales_pedido"].lineas[0].requerido == reserva.cantidad
    assert Bitacora.objects.filter(accion="aprobar_pedido").count() == 1

    cierre = {"estado": EstadoPedido.RECHAZADO, "motivo": "Cliente no acepta la fecha"}
    client.post(url, cierre)
    client.post(url, cierre)
    reserva.refresh_from_db()
    material.refresh_from_db()
    assert reserva.estado == EstadoReserva.LIBERADA and material.stock_reservado == 0
    assert Bitacora.objects.filter(accion="cerrar_propuesta").count() == 1


def test_aprobar_portal_envia_una_propuesta_al_comprador(
    dueno, empresa, variante, receta, crear_usuario, django_capture_on_commit_callbacks
):
    comprador = crear_usuario(rol=Rol.CLIENTE_EMPRESA, cliente=empresa)
    pedido = _evaluado(1, dueno, empresa, variante)
    pedido.canal = Canal.PORTAL
    pedido.creado_por = comprador
    pedido.save(update_fields=["canal", "creado_por"])
    with django_capture_on_commit_callbacks(execute=True):
        for _ in range(2):
            aprobar_pedido(usuario=dueno, numero=pedido.numero, fecha=pedido.fecha_sugerida)
    assert len(mail.outbox) == 1
    correo = mail.outbox[0]
    assert correo.to == [comprador.correo]
    assert reverse("portal:solicitud", args=[pedido.numero]) in correo.body
    assert f"{pedido.fecha_sugerida:%d-%m-%Y}" in correo.body


def test_faltante_revierte_toda_la_aprobacion(dueno, empresa, variante, receta):
    pedido = _evaluado(1, dueno, empresa, variante)
    lista, material = receta
    hebilla = Material.objects.create(
        codigo="HE-11", nombre="Hebilla", tipo=TipoMaterial.HEBILLA, unidad=Unidad.UNIDAD
    )
    LineaLista.objects.create(lista=lista, material=hebilla, cantidad=1)
    with pytest.raises(ValidationError, match="Stock insuficiente para HE-11"):
        aprobar_pedido(usuario=dueno, numero=pedido.numero, fecha=pedido.fecha_sugerida)
    material.refresh_from_db()
    pedido.refresh_from_db()
    assert material.stock_reservado == 0 and pedido.estado == EstadoPedido.EVALUADO
    assert not Reserva.objects.exists() and not Bitacora.objects.exists()


@pytest.mark.parametrize("historica", [False, True])
def test_liquidar_corte_en_varios_lotes_con_descarte(
    dueno, empresa, variante, receta, crear_usuario, historica
):
    pedido = _evaluado(1, dueno, empresa, variante)
    _, material = receta
    aprobar_pedido(usuario=dueno, numero=pedido.numero, fecha=pedido.fecha_sugerida)
    confirmar_propuesta(usuario=dueno, numero=pedido.numero)
    operario = crear_usuario(rol=Rol.OPERARIO)
    corte = Estacion.objects.create(nombre="Corte", orden=1, responsable=operario)
    control = Estacion.objects.create(nombre="Control", orden=2, responsable=operario)
    orden = generar_orden(usuario=dueno, numero_pedido=pedido.numero, maximo=25, clave=uuid4())
    primero, segundo = orden.lotes.all()
    datos = {"usuario": operario, "codigo": primero.codigo_qr, "estacion_id": corte.pk}
    registrar_avance(**datos, tipo="inicio", cantidad=25, clave=uuid4())
    if historica:
        Reserva.objects.update(distribucion={})
        orden.estacion_corte = None
        orden.save(update_fields=["estacion_corte"])
        LineaLista.objects.update(cantidad=1)
        with pytest.raises(ValidationError, match="reserva histórica"):
            registrar_avance(**datos, tipo="termino", cantidad=24, clave=uuid4())
        assert not RegistroAvance.objects.filter(tipo="termino").exists()
        assert not MovimientoInventario.objects.exists()
        LineaLista.objects.update(cantidad=Decimal("0.010001"))
    registrar_avance(**datos, tipo="termino", cantidad=24, clave=uuid4())
    descarte = {
        **datos,
        "causa": "Daño",
        "cantidad": 1,
        "resolucion": "descartar",
        "material_id": material.pk,
        "merma": Decimal("0.03"),
        "clave": uuid4(),
    }
    assert registrar_defecto(**descarte) == registrar_defecto(**descarte)
    registrar_avance(
        **{**datos, "estacion_id": control.pk}, tipo="inicio", cantidad=24, clave=uuid4()
    )
    registrar_avance(
        **{**datos, "estacion_id": control.pk}, tipo="termino", cantidad=24, clave=uuid4()
    )
    # El descarte no libera la reserva: la correa descartada vuelve a quedar por cortar.
    reserva = Reserva.objects.get()
    assert reserva.liberada == 0 and reserva.estado == EstadoReserva.VIGENTE
    primero.refresh_from_db()
    assert primero.estado != "terminado"
    datos["codigo"] = segundo.codigo_qr
    registrar_avance(**datos, tipo="inicio", cantidad=25, clave=uuid4())
    registrar_avance(**datos, tipo="termino", cantidad=25, clave=uuid4())
    # Recorte de la correa descartada: consume lo que la reserva aún guardaba para ella.
    datos["codigo"] = primero.codigo_qr
    registrar_avance(**datos, tipo="inicio", cantidad=1, clave=uuid4())
    registrar_avance(**datos, tipo="termino", cantidad=1, clave=uuid4())
    control_datos = {**datos, "estacion_id": control.pk}
    registrar_avance(**control_datos, tipo="inicio", cantidad=1, clave=uuid4())
    registrar_avance(**control_datos, tipo="termino", cantidad=1, clave=uuid4())
    primero.refresh_from_db()
    assert primero.estado == "terminado"

    reserva.refresh_from_db()
    assert reserva.consumida == Decimal("0.51") and reserva.liberada == 0
    assert reserva.sin_cubrir == 0 and reserva.faltante == 0
    assert reserva.pendiente == 0 and reserva.estado == EstadoReserva.CONSUMIDA
    material.refresh_from_db()
    # 7,00 − 0,51 cortadas (incluida la correa recortada) − 0,03 de merma.
    assert material.stock_fisico == Decimal("6.46") and material.stock_reservado == 0
    assert MovimientoInventario.objects.filter(tipo=TipoMovimiento.CONSUMO).count() == 3
    assert MovimientoInventario.objects.get(tipo=TipoMovimiento.MERMA).cantidad == Decimal("-0.03")


def test_cuero_cafe_del_caso_incluye_holgura_rn04(dueno, monkeypatch):
    monkeypatch.delenv("CLAVE_DEMO", raising=False)
    call_command("cargar_caso", forzar=True, stdout=StringIO())
    pedidos = Pedido.objects.filter(
        lineas__variante__color="cafe",
    ).distinct()
    cantidades = {}
    for linea in LineaPedido.objects.filter(pedido__in=pedidos, variante__color="cafe"):
        cantidades[linea.variante_id] = cantidades.get(linea.variante_id, 0) + linea.cantidad
    assert sum(cantidades.values()) == 280
    pedido = Pedido.objects.create(
        numero=999, cliente=pedidos.first().cliente, creado_por=dueno, canal=Canal.PRESENCIAL
    )
    LineaPedido.objects.bulk_create(
        LineaPedido(pedido=pedido, variante_id=clave, cantidad=cantidad, precio_neto=10000)
        for clave, cantidad in cantidades.items()
    )
    resultado = materiales_de_pedido(pedido)
    cuero = next(fila for fila in resultado.lineas if fila.material.codigo == "CUE-CAF")
    assert cuero.faltante.quantize(Decimal("0.01")) == Decimal("5.81")


@pytest.mark.django_db(transaction=True)
@pytest.mark.skipif(connection.vendor != "postgresql", reason="Requiere bloqueo de filas real")
def test_ca05_veinte_aprobaciones_simultaneas(dueno, empresa, variante, receta):
    _, material = receta
    pedidos = [_evaluado(numero, dueno, empresa, variante) for numero in range(1, 21)]
    barrera = Barrier(20, timeout=15)

    def aprobar(pedido):
        try:
            barrera.wait()
            aprobar_pedido(usuario=dueno, numero=pedido.numero, fecha=pedido.fecha_sugerida)
        except ValidationError as error:
            assert "Stock insuficiente" in str(error)
            return False
        finally:
            connections.close_all()
        return True

    with ThreadPoolExecutor(max_workers=20) as hilos:
        assert sum(hilos.map(aprobar, pedidos, timeout=30)) == 13
    material.refresh_from_db()
    assert material.stock_reservado == Decimal("6.63") and material.disponible == Decimal("0.37")
    assert Reserva.objects.count() == 13
