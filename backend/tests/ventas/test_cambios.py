"""HU-15: cambios y cancelaciones del pedido, con motivo, reservas, fechas y aviso al cliente."""

from datetime import date, timedelta
from decimal import Decimal
from io import StringIO
from uuid import uuid4

import pytest
from django.core.exceptions import PermissionDenied, ValidationError
from django.core.management import call_command
from django.urls import reverse
from django.utils import timezone

from apps.catalogo.models import Material, Variante
from apps.cuentas.models import Bitacora, Rol
from apps.inventario.models import EstadoReserva, Reserva, ResultadoRevision, RevisionMateriales
from apps.inventario.revisiones import revisar_materiales
from apps.planificacion.evaluacion import evaluar_pedido
from apps.produccion.services import generar_orden
from apps.ventas.aprobaciones import aprobar_pedido
from apps.ventas.cambios import cambiar
from apps.ventas.models import AvisoPedido, Canal, Cliente, EstadoPedido, LineaPedido, Pedido

pytestmark = pytest.mark.django_db

CORREO = "compras@example.test"


@pytest.fixture
def dueno(crear_usuario, con_totp):
    return con_totp(crear_usuario(rol=Rol.DUENO))


def _aprobar(dueno, pedido):
    evaluar_pedido(usuario=dueno, numero=pedido.numero)
    revisar_materiales(
        usuario=dueno,
        numero=pedido.numero,
        resultado=ResultadoRevision.VISTO_BUENO,
        clave=uuid4(),
    )
    pedido.refresh_from_db()
    aprobar_pedido(usuario=dueno, numero=pedido.numero, fecha=pedido.fecha_sugerida)
    pedido.refresh_from_db()
    return pedido


@pytest.fixture
def pedido(dueno, monkeypatch):
    """Pedido de CL-04 por 50 correas, aprobado y con sus materiales reservados."""
    monkeypatch.delenv("CLAVE_DEMO", raising=False)
    call_command("cargar_caso", forzar=True, stdout=StringIO())
    cliente = Cliente.objects.get(codigo="CL-04")
    cliente.correo_contacto = CORREO
    cliente.save(update_fields=["correo_contacto"])
    variante = Variante.objects.get(producto__codigo="C4-L", color="negro", largo_cm=100)
    pedido = Pedido.objects.create(
        numero=990,
        cliente=cliente,
        creado_por=dueno,
        canal=Canal.PRESENCIAL,
        fecha_solicitada=timezone.localdate() + timedelta(days=30),
        clave_operacion=uuid4(),
    )
    LineaPedido.objects.create(pedido=pedido, variante=variante, cantidad=50, precio_neto=10000)
    pedido = _aprobar(dueno, pedido)
    assert pedido.estado == EstadoPedido.APROBADO
    assert Reserva.objects.filter(pedido=pedido, estado=EstadoReserva.VIGENTE).exists()
    return pedido


def _reservado(pedido):
    return {
        r.material_id: Material.objects.get(pk=r.material_id).stock_reservado
        for r in Reserva.objects.filter(pedido=pedido)
    }


# --- Cancelación -----------------------------------------------------------------------------


def test_cancelar_libera_solo_lo_no_consumido(dueno, pedido):
    reservas = list(Reserva.objects.filter(pedido=pedido).order_by("pk"))
    consumida = reservas[0]
    # Simula un corte que ya consumió parte de la primera reserva (como liquidar_corte).
    parte = (consumida.cantidad / 2).quantize(Decimal("0.01"))
    material = Material.objects.get(pk=consumida.material_id)
    material.stock_reservado -= parte
    material.stock_fisico -= parte
    material.save(update_fields=["stock_reservado", "stock_fisico"])
    consumida.consumida = parte
    consumida.save(update_fields=["consumida"])
    antes = {
        m.pk: (m.stock_reservado, m.stock_fisico)
        for m in Material.objects.filter(pk__in=[r.material_id for r in reservas])
    }

    cambiar(dueno, pedido.numero, "cancelar", None, "Cliente desiste")

    pedido.refresh_from_db()
    assert pedido.estado == EstadoPedido.CANCELADO
    for reserva in reservas:
        nueva = Reserva.objects.get(pk=reserva.pk)
        saldo = reserva.cantidad - reserva.consumida
        assert nueva.estado == EstadoReserva.LIBERADA
        assert nueva.liberada == saldo
        assert nueva.consumida == reserva.consumida
        material = Material.objects.get(pk=reserva.material_id)
        reservado, fisico = antes[reserva.material_id]
        assert material.stock_reservado == reservado - saldo
        # El físico no vuelve: lo consumido ya salió de bodega.
        assert material.stock_fisico == fisico
    assert Reserva.objects.get(pk=consumida.pk).consumida == parte
    assert Bitacora.objects.filter(accion="cancelar_pedido", entidad_id=pedido.pk).count() == 1


def test_cancelar_dos_veces_no_libera_de_nuevo(dueno, pedido):
    cambiar(dueno, pedido.numero, "cancelar", None, "Cliente desiste")
    despues = _reservado(pedido)
    cambiar(dueno, pedido.numero, "cancelar", None, "Cliente desiste")
    assert _reservado(pedido) == despues
    assert Bitacora.objects.filter(accion="cancelar_pedido", entidad_id=pedido.pk).count() == 1


# --- Motivo obligatorio ----------------------------------------------------------------------


@pytest.mark.parametrize("accion", ["cancelar", "fecha", "cantidad"])
def test_motivo_obligatorio(dueno, pedido, accion):
    linea = pedido.lineas.get()
    with pytest.raises(ValidationError, match="motivo"):
        cambiar(
            dueno,
            pedido.numero,
            accion,
            timezone.localdate() + timedelta(days=40),
            "   ",
            linea=linea.pk,
            cantidad=60,
        )
    pedido.refresh_from_db()
    assert pedido.estado == EstadoPedido.APROBADO
    assert Reserva.objects.filter(pedido=pedido, estado=EstadoReserva.VIGENTE).exists()


def test_formulario_sin_motivo_no_registra(client, dueno, pedido):
    client.force_login(dueno)
    respuesta = client.post(reverse("ventas:cambios", args=[pedido.numero]), {"accion": "cancelar"})
    assert respuesta.status_code == 200
    pedido.refresh_from_db()
    assert pedido.estado == EstadoPedido.APROBADO


# --- Cambio de fecha -------------------------------------------------------------------------


def test_cambiar_fecha_libera_y_recalcula(dueno, pedido):
    centinela = date(2030, 1, 1)
    Pedido.objects.filter(pk=pedido.pk).update(fecha_sugerida=centinela)
    nueva = timezone.localdate() + timedelta(days=45)

    cambiar(dueno, pedido.numero, "fecha", nueva, "Cliente pide más plazo")

    pedido.refresh_from_db()
    assert pedido.estado == EstadoPedido.EVALUADO
    assert pedido.fecha_solicitada == nueva
    assert pedido.fecha_comprometida is None and pedido.aprobado_por is None
    assert pedido.fecha_sugerida is not None and pedido.fecha_sugerida != centinela
    # La fecha sugerida es la que calcula el motor con la nueva fecha solicitada.
    recalculada = evaluar_pedido(usuario=dueno, numero=pedido.numero).fecha_entrega
    assert pedido.fecha_sugerida == recalculada
    assert not Reserva.objects.filter(pedido=pedido, estado=EstadoReserva.VIGENTE).exists()
    assert set(_reservado(pedido).values()) == {Decimal(0)}
    fila = Bitacora.objects.get(accion="cambiar_fecha_pedido", entidad_id=pedido.pk)
    assert "Cliente pide más plazo" in fila.motivo and str(nueva) in fila.motivo


def test_cambiar_fecha_con_orden_de_trabajo_se_rechaza(dueno, pedido):
    Pedido.objects.filter(pk=pedido.pk).update(estado=EstadoPedido.CONFIRMADO)
    generar_orden(usuario=dueno, numero_pedido=pedido.numero, maximo=50, clave=uuid4())
    with pytest.raises(ValidationError, match="producción programada"):
        cambiar(dueno, pedido.numero, "fecha", timezone.localdate() + timedelta(days=40), "X")


# --- Cambio de cantidad ----------------------------------------------------------------------


def test_cambiar_cantidad_reevalua_y_avisa_una_vez(
    client, dueno, pedido, mailoutbox, django_capture_on_commit_callbacks
):
    linea = pedido.lineas.get()
    reservas_antes = {r.material_id: r.cantidad for r in Reserva.objects.filter(pedido=pedido)}
    client.force_login(dueno)
    url = reverse("ventas:cambios", args=[pedido.numero])
    datos = {"accion": "cantidad", "linea": linea.pk, "cantidad": 60, "motivo": "Suman 10"}
    assert f'value="{linea.pk}"' in client.get(url).content.decode()
    for _ in range(2):
        with django_capture_on_commit_callbacks(execute=True):
            assert client.post(url, datos).status_code == 302

    linea.refresh_from_db()
    pedido.refresh_from_db()
    assert linea.cantidad == 60
    assert pedido.estado == EstadoPedido.EVALUADO
    assert pedido.fecha_comprometida is None and pedido.fecha_sugerida is not None
    assert not Reserva.objects.filter(pedido=pedido, estado=EstadoReserva.VIGENTE).exists()
    assert not RevisionMateriales.objects.filter(pedido=pedido, invalidada_en__isnull=True).exists()
    fila = Bitacora.objects.get(accion="cambiar_cantidad_pedido", entidad_id=pedido.pk)
    assert "50 → 60" in fila.motivo and "Suman 10" in fila.motivo
    aviso = AvisoPedido.objects.get(pedido=pedido)
    assert aviso.destino == CORREO
    assert aviso.creado_en is not None and aviso.enviado_en is not None
    assert aviso.estado == "enviado"
    assert len(mailoutbox) == 1 and mailoutbox[0].to == [CORREO]

    # Al aprobar la nueva fecha se vuelve a reservar con la cantidad nueva.
    pedido = _aprobar(dueno, pedido)
    nuevas = {
        r.material_id: r.cantidad
        for r in Reserva.objects.filter(pedido=pedido, estado=EstadoReserva.VIGENTE)
    }
    assert nuevas.keys() == reservas_antes.keys()
    assert all(nuevas[m] > reservas_antes[m] for m in nuevas)


def test_cantidad_respeta_minimo_de_empresa(dueno, pedido):
    linea = pedido.lineas.get()
    with pytest.raises(ValidationError, match="mínimo"):
        cambiar(dueno, pedido.numero, "cantidad", None, "Baja", linea=linea.pk, cantidad=20)
    linea.refresh_from_db()
    assert linea.cantidad == 50
    assert Reserva.objects.filter(pedido=pedido, estado=EstadoReserva.VIGENTE).exists()


def test_cantidad_exige_linea_del_pedido(dueno, pedido):
    with pytest.raises(ValidationError, match="línea"):
        cambiar(dueno, pedido.numero, "cantidad", None, "Sube", linea=None, cantidad=60)


def test_cantidad_con_orden_de_trabajo_se_rechaza(client, dueno, pedido):
    Pedido.objects.filter(pk=pedido.pk).update(estado=EstadoPedido.CONFIRMADO)
    generar_orden(usuario=dueno, numero_pedido=pedido.numero, maximo=50, clave=uuid4())
    linea = pedido.lineas.get()
    client.force_login(dueno)
    respuesta = client.post(
        reverse("ventas:cambios", args=[pedido.numero]),
        {"accion": "cantidad", "linea": linea.pk, "cantidad": 60, "motivo": "Suman 10"},
    )
    assert respuesta.status_code == 200
    assert "producción programada" in respuesta.content.decode()
    linea.refresh_from_db()
    assert linea.cantidad == 50
    assert not AvisoPedido.objects.exists()


# --- Permisos --------------------------------------------------------------------------------


@pytest.mark.parametrize("rol", [Rol.JEFE_COMERCIAL, Rol.OPERARIO])
def test_rol_sin_permiso_no_cambia_pedido(client, crear_usuario, con_totp, pedido, rol):
    usuario = con_totp(crear_usuario(rol=rol))
    client.force_login(usuario)
    url = reverse("ventas:cambios", args=[pedido.numero])
    assert client.get(url).status_code == 403
    assert client.post(url, {"accion": "cancelar", "motivo": "Intento"}).status_code == 403
    with pytest.raises(PermissionDenied):
        cambiar(usuario, pedido.numero, "cancelar", None, "Intento")
    pedido.refresh_from_db()
    assert pedido.estado == EstadoPedido.APROBADO
    assert not Bitacora.objects.filter(accion="cancelar_pedido").exists()
