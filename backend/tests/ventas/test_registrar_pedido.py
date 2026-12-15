"""HU-01: registrar un pedido de cualquier canal con número correlativo común (RN-01)."""

import threading
import uuid
from datetime import date
from decimal import Decimal

import pytest
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import connection, connections
from django.db.models import ProtectedError
from django.utils import timezone

from apps.catalogo.models import PrecioCliente
from apps.cuentas.models import Bitacora, Rol
from apps.facturacion.models import EstadoPago, MedioPago, Pago
from apps.ventas.models import Canal, EstadoPedido, LineaPedido, Pedido
from apps.ventas.services import LineaSolicitada, registrar_pedido

pytestmark = pytest.mark.django_db


def _registrar(usuario, cliente, variante, cantidad=50, canal=Canal.PRESENCIAL, **extra):
    """Registra un pedido de una línea por el servicio; sin clave, usa una nueva."""
    return registrar_pedido(
        usuario=usuario,
        cliente=cliente,
        canal=canal,
        lineas=extra.pop("lineas", [LineaSolicitada(variante, cantidad)]),
        clave_operacion=extra.pop("clave", uuid.uuid4()),
        **extra,
    )


def test_ca01_canales_distintos_reciben_numeros_distintos_en_la_lista_comun(
    jefe_comercial, empresa, variante
):
    presencial = _registrar(jefe_comercial, empresa, variante, canal=Canal.PRESENCIAL).pedido
    portal = _registrar(jefe_comercial, empresa, variante, canal=Canal.PORTAL).pedido
    assert presencial.numero != portal.numero
    assert set(Pedido.objects.for_user(jefe_comercial)) == {presencial, portal}


def test_numero_correlativo_comun_y_consecutivo_entre_canales(jefe_comercial, empresa, variante):
    numeros = [
        _registrar(jefe_comercial, empresa, variante, canal=canal).pedido.numero
        for canal in Canal.values
    ]
    assert numeros == list(range(numeros[0], numeros[0] + len(Canal.values)))


def test_pedido_queda_pendiente_de_revision_sin_fecha_confirmada(jefe_comercial, empresa, variante):
    pedido = _registrar(
        jefe_comercial, empresa, variante, fecha_solicitada=date(2026, 11, 30)
    ).pedido
    assert pedido.estado == EstadoPedido.PENDIENTE_REVISION
    assert pedido.fecha_comprometida is None
    assert pedido.fecha_solicitada == date(2026, 11, 30)
    assert pedido.creado_por == jefe_comercial
    assert str(pedido) == f"Pedido N° {pedido.numero}"


def test_reintento_con_la_misma_clave_no_duplica(jefe_comercial, empresa, variante):
    """RN-06: un doble envío del formulario devuelve el mismo pedido."""
    clave = uuid.uuid4()
    primero = _registrar(jefe_comercial, empresa, variante, clave=clave)
    segundo = _registrar(jefe_comercial, empresa, variante, cantidad=80, clave=clave)
    assert primero.creado and not segundo.creado
    assert segundo.pedido == primero.pedido
    assert Pedido.objects.count() == 1
    assert LineaPedido.objects.get().cantidad == 50


def test_rn08_empresa_bajo_el_minimo_se_rechaza(jefe_comercial, empresa, variante):
    with pytest.raises(ValidationError, match="mínimo para empresas es de 50"):
        _registrar(jefe_comercial, empresa, variante, cantidad=49)
    assert not Pedido.objects.exists()


def test_rn08_suma_todas_las_lineas(jefe_comercial, empresa, catalogo, variante):
    otra = catalogo["C3-L"].variantes.first()
    lineas = [LineaSolicitada(variante, 30), LineaSolicitada(otra, 20)]
    pedido = _registrar(jefe_comercial, empresa, variante, lineas=lineas).pedido
    assert pedido.lineas.count() == 2


def test_consumidor_no_tiene_minimo(jefe_comercial, consumidor, variante):
    pedido = _registrar(jefe_comercial, consumidor, variante, cantidad=1).pedido
    assert pedido.lineas.get().precio_neto == Decimal("12605.04")  # precio de canal consumidor


@pytest.mark.parametrize(("mes", "cupo"), [(11, 46), (9, 70), (12, 70)])
def test_hu05_respeta_cupo_del_lote_semanal(
    monkeypatch, jefe_comercial, consumidor, variante, mes, cupo
):
    hoy = date(2026, mes, 10)
    monkeypatch.setattr("apps.ventas.services.timezone.localdate", lambda *args: hoy)
    primero = _registrar(jefe_comercial, consumidor, variante, cantidad=cupo - 1).pedido
    ultimo = _registrar(jefe_comercial, consumidor, variante, cantidad=1).pedido
    assert primero.semana_consumidor == ultimo.semana_consumidor
    assert primero.semana_consumidor.weekday() == 0
    with pytest.raises(ValidationError, match="cupo para 0"):
        _registrar(jefe_comercial, consumidor, variante, cantidad=1)
    primero.estado = EstadoPedido.CANCELADO
    primero.save(update_fields=["estado"])
    nuevo = _registrar(jefe_comercial, consumidor, variante, cantidad=1).pedido
    assert nuevo.numero == ultimo.numero + 1


def test_hu05_registra_abono_y_plazo_una_vez(jefe_comercial, consumidor, variante):
    clave = uuid.uuid4()
    with pytest.raises(ValidationError, match="al menos el 50"):
        _registrar(jefe_comercial, consumidor, variante, cantidad=1, monto_abono=7499)
    primero = _registrar(
        jefe_comercial, consumidor, variante, cantidad=1, monto_abono=7500, clave=clave
    )
    repetido = _registrar(
        jefe_comercial, consumidor, variante, cantidad=1, monto_abono=7500, clave=clave
    )
    pago = Pago.objects.get(pedido=primero.pedido)
    assert (pago.monto, pago.medio, pago.estado) == (
        7500,
        MedioPago.TRANSFERENCIA,
        EstadoPago.AUTORIZADO,
    )
    assert (primero.pedido.fecha_comprometida - timezone.localdate(pago.pagado_en)).days == 7
    assert repetido.pedido == primero.pedido and not repetido.creado
    assert Bitacora.objects.filter(accion="registrar_abono").count() == 1


@pytest.mark.django_db(transaction=True)
@pytest.mark.skipif(connection.vendor != "postgresql", reason="Requiere bloqueo de filas real")
def test_hu05_dos_pedidos_compiten_por_el_ultimo_cupo(
    monkeypatch, jefe_comercial, consumidor, variante
):
    monkeypatch.setattr("apps.ventas.services.timezone.localdate", lambda *args: date(2026, 11, 10))
    _registrar(jefe_comercial, consumidor, variante, cantidad=45)
    barrera = threading.Barrier(2, timeout=10)
    rechazados: list[str] = []

    def registrar_uno() -> None:
        try:
            barrera.wait()
            _registrar(jefe_comercial, consumidor, variante, cantidad=1)
        except ValidationError as error:
            rechazados.extend(error.messages)
        finally:
            connections.close_all()

    hilos = [threading.Thread(target=registrar_uno) for _ in range(2)]
    for hilo in hilos:
        hilo.start()
    for hilo in hilos:
        hilo.join(timeout=15)
    assert not any(hilo.is_alive() for hilo in hilos)
    assert len(rechazados) == 1 and "cupo para 0" in rechazados[0]
    assert Pedido.objects.count() == 2


def test_validaciones_de_lineas(jefe_comercial, empresa, variante):
    with pytest.raises(ValidationError, match="al menos una línea"):
        _registrar(jefe_comercial, empresa, variante, lineas=[])
    with pytest.raises(ValidationError, match="mayor que cero"):
        _registrar(jefe_comercial, empresa, variante, lineas=[LineaSolicitada(variante, 0)])
    with pytest.raises(ValidationError, match="mayor que cero"):
        _registrar(
            jefe_comercial,
            empresa,
            variante,
            lineas=[LineaSolicitada(variante, 50, Decimal("-1"))],
        )
    with pytest.raises(ValidationError, match="canal no es válido"):
        _registrar(jefe_comercial, empresa, variante, canal="fax")
    variante.activa = False
    variante.save()
    with pytest.raises(ValidationError, match="no está disponible"):
        _registrar(jefe_comercial, empresa, variante)
    assert not Pedido.objects.exists()


def test_hu06_aplica_precio_vigente_y_lo_conserva(jefe_comercial, empresa, variante):
    pedido = _registrar(jefe_comercial, empresa, variante).pedido
    PrecioCliente.objects.filter(producto=variante.producto).update(precio_neto=Decimal("99999"))
    linea = pedido.lineas.get()
    linea.refresh_from_db()
    assert linea.precio_neto == Decimal("10000.00")
    assert linea.subtotal == Decimal("500000.00")


def test_precio_manual_reemplaza_al_vigente(jefe_comercial, empresa, variante):
    lineas = [LineaSolicitada(variante, 50, Decimal("9500"))]
    pedido = _registrar(
        jefe_comercial, empresa, variante, lineas=lineas, motivo_precio="Acuerdo"
    ).pedido
    assert pedido.lineas.get().precio_neto == Decimal("9500")


def test_sin_precio_vigente_no_registra(jefe_comercial, empresa, variante):
    PrecioCliente.objects.update(anulado_en=timezone.now())  # sin precio vigente
    with pytest.raises(ValidationError, match="No hay un precio vigente"):
        _registrar(jefe_comercial, empresa, variante)
    assert not Pedido.objects.exists()


@pytest.mark.parametrize("rol", [Rol.OPERARIO, Rol.CLIENTE_EMPRESA, Rol.CONSUMIDOR])
def test_solo_dueno_y_administracion_registran_desde_la_bandeja(
    crear_usuario, empresa, variante, rol
):
    with pytest.raises(PermissionDenied):
        _registrar(crear_usuario(rol=rol), empresa, variante)


def test_registro_queda_en_la_bitacora(jefe_comercial, empresa, variante):
    pedido = _registrar(jefe_comercial, empresa, variante, canal=Canal.WHATSAPP).pedido
    entrada = Bitacora.objects.get()
    assert (entrada.accion, entrada.entidad, entrada.entidad_id) == (
        "registrar_pedido",
        "ventas.pedido",
        pedido.pk,
    )
    assert entrada.usuario == jefe_comercial
    assert "whatsapp" in entrada.motivo


def test_pedidos_no_se_borran(jefe_comercial, empresa, variante):
    pedido = _registrar(jefe_comercial, empresa, variante).pedido
    with pytest.raises(ProtectedError):
        pedido.delete()


def test_for_user_limita_a_pedidos_propios(crear_usuario, jefe_comercial, empresa, variante):
    propio = _registrar(jefe_comercial, empresa, variante).pedido
    cliente = crear_usuario(rol=Rol.CLIENTE_EMPRESA)  # otro cliente
    dueno_de_empresa = crear_usuario(rol=Rol.CLIENTE_EMPRESA, cliente=empresa)
    assert not Pedido.objects.for_user(cliente).exists()
    assert list(Pedido.objects.for_user(dueno_de_empresa)) == [propio]
    assert not Pedido.objects.for_user(crear_usuario(rol=Rol.OPERARIO)).exists()
    assert not cliente.has_perm("ventas.ver_pedido", propio)
    assert dueno_de_empresa.has_perm("ventas.ver_pedido", propio)
    assert not dueno_de_empresa.has_perm("ventas.ver_pedido", None)


@pytest.mark.django_db(transaction=True)
@pytest.mark.skipif(connection.vendor != "postgresql", reason="Requiere bloqueo de filas real")
def test_registros_simultaneos_reciben_numeros_unicos_y_sin_huecos(
    jefe_comercial, empresa, variante
):
    """RN-01 bajo concurrencia: 10 registros a la vez, números 1..10 sin repetir."""
    errores: list[BaseException] = []
    barrera = threading.Barrier(10)

    def registrar_uno() -> None:
        try:
            barrera.wait()
            _registrar(jefe_comercial, empresa, variante)
        except BaseException as error:  # noqa: BLE001
            errores.append(error)
        finally:
            connections.close_all()

    hilos = [threading.Thread(target=registrar_uno) for _ in range(10)]
    for hilo in hilos:
        hilo.start()
    for hilo in hilos:
        hilo.join()
    assert errores == []
    assert sorted(Pedido.objects.values_list("numero", flat=True)) == list(range(1, 11))


def test_precio_manual_exige_motivo_y_queda_en_la_bitacora(jefe_comercial, empresa, variante):
    lineas = [LineaSolicitada(variante, 50, Decimal("9500"))]
    with pytest.raises(ValidationError, match="motivo del precio manual"):
        _registrar(jefe_comercial, empresa, variante, lineas=lineas)
    pedido = _registrar(
        jefe_comercial, empresa, variante, lineas=lineas, motivo_precio="Descuento por volumen"
    ).pedido
    entrada = Bitacora.objects.get(accion="precio_manual")
    assert entrada.entidad_id == pedido.pk
    assert entrada.motivo.startswith("Descuento por volumen")
    assert "$10.000 a $9.500" in entrada.motivo


def test_precio_manual_igual_al_vigente_no_exige_motivo(jefe_comercial, empresa, variante):
    lineas = [LineaSolicitada(variante, 50, Decimal("10000"))]
    _registrar(jefe_comercial, empresa, variante, lineas=lineas)
    assert not Bitacora.objects.filter(accion="precio_manual").exists()


def test_precio_cero_se_rechaza(jefe_comercial, empresa, variante):
    lineas = [LineaSolicitada(variante, 50, Decimal("0"))]
    with pytest.raises(ValidationError, match="mayor que cero"):
        _registrar(jefe_comercial, empresa, variante, lineas=lineas, motivo_precio="Regalo")


def test_precio_manual_sin_precio_vigente_se_acepta_con_motivo(jefe_comercial, empresa, variante):
    PrecioCliente.objects.update(anulado_en=timezone.now())  # sin precio vigente
    lineas = [LineaSolicitada(variante, 50, Decimal("11000"))]
    pedido = _registrar(
        jefe_comercial, empresa, variante, lineas=lineas, motivo_precio="Producto nuevo"
    ).pedido
    assert pedido.lineas.get().precio_neto == Decimal("11000")
    assert "sin precio vigente" in Bitacora.objects.get(accion="precio_manual").motivo


def test_motivo_largo_se_recorta_de_forma_visible(jefe_comercial, empresa, variante):
    lineas = [LineaSolicitada(variante, 50, Decimal("9500"))]
    _registrar(jefe_comercial, empresa, variante, lineas=lineas, motivo_precio="x" * 250)
    motivo = Bitacora.objects.get(accion="precio_manual").motivo
    assert len(motivo) == 200 and motivo.endswith("…")


@pytest.mark.django_db(transaction=True)
@pytest.mark.skipif(connection.vendor != "postgresql", reason="Requiere bloqueo de filas real")
def test_envios_simultaneos_con_la_misma_clave_crean_un_solo_pedido(
    jefe_comercial, empresa, variante
):
    """RN-06 bajo concurrencia: 8 envíos a la vez del mismo formulario."""
    clave = uuid.uuid4()
    resultados: list = []
    errores: list[BaseException] = []
    barrera = threading.Barrier(8)

    def enviar() -> None:
        try:
            barrera.wait()
            resultados.append(_registrar(jefe_comercial, empresa, variante, clave=clave))
        except BaseException as error:  # noqa: BLE001
            errores.append(error)
        finally:
            connections.close_all()

    hilos = [threading.Thread(target=enviar) for _ in range(8)]
    for hilo in hilos:
        hilo.start()
    for hilo in hilos:
        hilo.join()
    assert errores == []
    assert Pedido.objects.count() == 1
    assert sum(resultado.creado for resultado in resultados) == 1
    assert {resultado.pedido.pk for resultado in resultados} == {Pedido.objects.get().pk}
    assert Bitacora.objects.filter(accion="registrar_pedido").count() == 1
