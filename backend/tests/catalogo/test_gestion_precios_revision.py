"""HU-06, casos de la revisión: corregir un precio de hoy, reintentos, bitácora y concurrencia."""

import threading
import uuid
from datetime import date, timedelta
from decimal import Decimal

import pytest
from django.core.exceptions import ValidationError
from django.db import IntegrityError, connection, connections, transaction
from django.db.models import ProtectedError
from django.urls import reverse
from django.utils import timezone

from apps.catalogo.models import CanalPrecio, PrecioCliente, Producto
from apps.catalogo.services import (
    TipoMonto,
    anular_precio,
    pesos,
    precio_vigente,
    puede_anularse,
    registrar_precio,
)
from apps.cuentas.models import Bitacora, Rol
from apps.ventas.models import Canal, Cliente, TipoCliente
from apps.ventas.services import LineaSolicitada, registrar_pedido

pytestmark = pytest.mark.django_db
HOY = timezone.localdate


@pytest.fixture
def producto():
    """C4-L con precio general de empresa vigente desde el 1 de enero."""
    producto = Producto.objects.create(codigo="C4-L", nombre="4 cm lisa", ancho_cm=4)
    PrecioCliente.objects.create(
        producto=producto,
        canal=CanalPrecio.EMPRESA,
        precio_neto=Decimal("10000"),
        vigente_desde=date(2026, 1, 1),
    )
    return producto


@pytest.fixture
def empresa():
    """Cliente empresa CL-01, para precios especiales."""
    return Cliente.objects.create(codigo="CL-01", razon_social="Cadena", tipo=TipoCliente.EMPRESA)


@pytest.fixture
def carolina(crear_usuario):
    """Usuaria de administración del caso."""
    return crear_usuario(rol=Rol.JEFE_COMERCIAL, nombre="Carolina Riquelme")


def _registrar(usuario, producto, **cambios):
    """Registra un precio válido; `cambios` reemplaza los datos por omisión."""
    datos = {
        "usuario": usuario,
        "producto": producto,
        "canal": CanalPrecio.EMPRESA,
        "monto": Decimal("10500"),
        "tipo_monto": TipoMonto.NETO,
        "vigente_desde": HOY(),
        "motivo": "Alza del cuero",
        "clave_operacion": uuid.uuid4(),
    }
    datos.update(cambios)
    return registrar_precio(**datos)


def _pedido(usuario, cliente, producto):
    """Registra un pedido del producto, para que el precio ya se haya aplicado."""
    variante, _ = producto.variantes.get_or_create(color="negro", largo_cm=100)
    return registrar_pedido(
        usuario=usuario,
        cliente=cliente,
        canal=Canal.TELEFONO,
        lineas=[LineaSolicitada(variante, 50)],
        clave_operacion=uuid.uuid4(),
    ).pedido


def test_precio_de_hoy_mal_digitado_se_corrige_si_no_hay_pedidos(carolina, producto, empresa):
    erroneo = _registrar(carolina, producto, monto=Decimal("1050"))
    assert puede_anularse(erroneo, HOY())
    anular_precio(usuario=carolina, precio=erroneo, motivo="Faltó un cero")
    _registrar(carolina, producto, monto=Decimal("10500"))
    assert precio_vigente(producto, empresa, HOY()) == Decimal("10500")


def test_precio_de_hoy_ya_usado_en_un_pedido_no_se_anula(carolina, producto, empresa):
    hoy = _registrar(carolina, producto)
    _pedido(carolina, empresa, producto)
    assert not puede_anularse(hoy, HOY())
    with pytest.raises(ValidationError, match="aún no se aplican a ningún pedido"):
        anular_precio(usuario=carolina, precio=hoy, motivo="Error")


def test_pedidos_anteriores_al_precio_no_impiden_anularlo(carolina, producto, empresa):
    _pedido(carolina, empresa, producto)
    hoy = _registrar(carolina, producto)
    assert puede_anularse(hoy, HOY())


def test_precio_pasado_o_anulado_no_se_anula(carolina, producto):
    assert not puede_anularse(PrecioCliente.objects.get(), HOY())
    futuro = _registrar(carolina, producto, vigente_desde=HOY() + timedelta(days=2))
    anular_precio(usuario=carolina, precio=futuro, motivo="Error")
    futuro.refresh_from_db()
    assert not puede_anularse(futuro, HOY())


def test_clave_reutilizada_con_otros_datos_se_rechaza(carolina, producto):
    clave = uuid.uuid4()
    _registrar(carolina, producto, clave_operacion=clave)
    with pytest.raises(ValidationError, match="ya se usó para otro precio"):
        _registrar(carolina, producto, clave_operacion=clave, canal=CanalPrecio.CONSUMIDOR)


def test_bitacora_con_miles_y_monto_con_iva(carolina, producto):
    _registrar(
        carolina,
        producto,
        canal=CanalPrecio.CONSUMIDOR,
        monto=Decimal("15000"),
        tipo_monto=TipoMonto.CON_IVA,
    )
    motivo = Bitacora.objects.get(accion="registrar_precio").motivo
    assert "$12.605 neto" in motivo
    assert "ingresado $15.000 con IVA" in motivo
    assert "antes sin precio" in motivo
    assert pesos(Decimal("15588000")) == "$15.588.000"
    assert pesos(Decimal("12605.50")) == "$12.606"


def test_precios_no_se_borran_en_masa(producto):
    with pytest.raises(ProtectedError):
        PrecioCliente.objects.all().delete()
    assert PrecioCliente.objects.count() == 1


def test_base_de_datos_rechaza_precio_cero(producto):
    with pytest.raises(IntegrityError), transaction.atomic():
        PrecioCliente.objects.create(
            producto=producto,
            canal=CanalPrecio.CONSUMIDOR,
            precio_neto=Decimal("0"),
            vigente_desde=date(2026, 2, 1),
        )


@pytest.mark.parametrize("rol", [Rol.OPERARIO, Rol.CLIENTE_EMPRESA, Rol.CONSUMIDOR])
def test_post_de_anulacion_negado_a_roles_externos(client, crear_usuario, carolina, producto, rol):
    futuro = _registrar(carolina, producto, vigente_desde=HOY() + timedelta(days=2))
    client.force_login(crear_usuario(rol=rol))
    respuesta = client.post(reverse("catalogo:anular", args=[futuro.pk]), {"motivo": "x"})
    assert respuesta.status_code == 403
    futuro.refresh_from_db()
    assert not futuro.anulado


def test_anonimo_va_al_ingreso(client, producto):
    precio = PrecioCliente.objects.get()
    for url in (
        reverse("catalogo:precios"),
        reverse("catalogo:nuevo"),
        reverse("catalogo:anular", args=[precio.pk]),
    ):
        respuesta = client.post(url, {"motivo": "x"})
        assert respuesta.status_code == 302
        assert reverse("account_login") in respuesta["Location"]


def test_vista_de_precio_ya_anulado_avisa_y_vuelve(client, con_totp, carolina, producto):
    futuro = _registrar(carolina, producto, vigente_desde=HOY() + timedelta(days=2))
    anular_precio(usuario=carolina, precio=futuro, motivo="Error")
    client.force_login(con_totp(carolina))
    respuesta = client.get(reverse("catalogo:anular", args=[futuro.pk]), follow=True)
    assert respuesta.redirect_chain[-1][0] == reverse("catalogo:precios")
    assert "ya estaba anulado" in respuesta.content.decode()
    assert Bitacora.objects.filter(accion="anular_precio").count() == 1


def _en_paralelo(cantidad, funcion):
    """Ejecuta `funcion` en `cantidad` hilos que parten a la vez; devuelve resultados y errores."""
    errores: list[BaseException] = []
    resultados: list = []
    # La barrera hace que todos los hilos partan a la vez y choquen de verdad en la base.
    barrera = threading.Barrier(cantidad)

    def correr() -> None:
        try:
            barrera.wait()
            resultados.append(funcion())
        except BaseException as error:  # noqa: BLE001
            errores.append(error)
        finally:
            connections.close_all()

    hilos = [threading.Thread(target=correr) for _ in range(cantidad)]
    for hilo in hilos:
        hilo.start()
    for hilo in hilos:
        hilo.join()
    return resultados, errores


@pytest.mark.django_db(transaction=True)
@pytest.mark.skipif(connection.vendor != "postgresql", reason="Requiere bloqueo de filas real")
def test_dos_precios_del_mismo_dia_a_la_vez_solo_uno_se_guarda(carolina, producto):
    manana = HOY() + timedelta(days=1)
    resultados, errores = _en_paralelo(
        2, lambda: _registrar(carolina, producto, vigente_desde=manana)
    )
    assert len(resultados) == 1
    assert len(errores) == 1 and isinstance(errores[0], ValidationError)
    assert PrecioCliente.objects.filter(vigente_desde=manana).count() == 1
    assert Bitacora.objects.filter(accion="registrar_precio").count() == 1


@pytest.mark.django_db(transaction=True)
@pytest.mark.skipif(connection.vendor != "postgresql", reason="Requiere bloqueo de filas real")
def test_anulaciones_simultaneas_dejan_una_sola_entrada(carolina, producto):
    futuro = _registrar(carolina, producto, vigente_desde=HOY() + timedelta(days=3))
    resultados, errores = _en_paralelo(
        4, lambda: anular_precio(usuario=carolina, precio=futuro, motivo="Error")
    )
    assert errores == []
    assert all(precio.anulado for precio in resultados)
    assert Bitacora.objects.filter(accion="anular_precio").count() == 1
