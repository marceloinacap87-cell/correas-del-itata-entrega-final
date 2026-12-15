"""HU-06: manejar precios por cliente y canal (registrar con vigencia, anular futuros)."""

import uuid
from datetime import date, timedelta
from decimal import Decimal

import pytest
from django.core.exceptions import PermissionDenied, ValidationError
from django.db.models import ProtectedError
from django.urls import reverse
from django.utils import timezone

from apps.catalogo.models import CanalPrecio, PrecioCliente, Producto
from apps.catalogo.services import (
    TipoMonto,
    anular_precio,
    neto_desde,
    precio_vigente,
    registrar_precio,
    resumen_precios,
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


def test_nuevo_precio_desde_hoy_pasa_a_ser_el_vigente(jefe_comercial, producto, empresa):
    _registrar(jefe_comercial, producto)
    assert precio_vigente(producto, empresa, HOY()) == Decimal("10500")


def test_pedido_ya_registrado_conserva_su_precio(jefe_comercial, producto, empresa):
    """Criterio de HU-06: aplica el precio vigente y conserva el precio del pedido."""
    variante = producto.variantes.create(color="negro", largo_cm=100)
    pedido = registrar_pedido(
        usuario=jefe_comercial,
        cliente=empresa,
        canal=Canal.TELEFONO,
        lineas=[LineaSolicitada(variante, 50)],
        clave_operacion=uuid.uuid4(),
    ).pedido
    _registrar(jefe_comercial, producto, monto=Decimal("12000"))
    assert pedido.lineas.get().precio_neto == Decimal("10000")
    nuevo = registrar_pedido(
        usuario=jefe_comercial,
        cliente=empresa,
        canal=Canal.TELEFONO,
        lineas=[LineaSolicitada(variante, 50)],
        clave_operacion=uuid.uuid4(),
    ).pedido
    assert nuevo.lineas.get().precio_neto == Decimal("12000")


def test_precio_futuro_no_cambia_el_vigente_hasta_su_fecha(jefe_comercial, producto, empresa):
    manana = HOY() + timedelta(days=1)
    _registrar(jefe_comercial, producto, vigente_desde=manana)
    assert precio_vigente(producto, empresa, HOY()) == Decimal("10000")
    assert precio_vigente(producto, empresa, manana) == Decimal("10500")


def test_monto_con_iva_se_guarda_neto(jefe_comercial, producto):
    precio = _registrar(
        jefe_comercial,
        producto,
        canal=CanalPrecio.CONSUMIDOR,
        monto=Decimal("15000"),
        tipo_monto=TipoMonto.CON_IVA,
    )
    assert precio.precio_neto == Decimal("12605.04")
    assert neto_desde(Decimal("13000"), TipoMonto.CON_IVA) == Decimal("10924.37")
    with pytest.raises(ValidationError, match="neto o con IVA"):
        neto_desde(Decimal("1"), "otro")


def test_registro_queda_en_la_bitacora_con_el_precio_anterior(jefe_comercial, producto):
    precio = _registrar(jefe_comercial, producto)
    entrada = Bitacora.objects.get(accion="registrar_precio")
    assert entrada.entidad_id == precio.pk
    assert entrada.usuario == jefe_comercial
    assert entrada.motivo.startswith("Alza del cuero")
    assert "$10.500 neto" in entrada.motivo and "antes $10.000" in entrada.motivo
    assert precio.creado_por == jefe_comercial


def test_reintento_con_la_misma_clave_no_duplica(jefe_comercial, producto):
    clave = uuid.uuid4()
    primero = _registrar(jefe_comercial, producto, clave_operacion=clave)
    segundo = _registrar(jefe_comercial, producto, clave_operacion=clave, monto=Decimal("1"))
    assert primero == segundo
    assert Bitacora.objects.filter(accion="registrar_precio").count() == 1


@pytest.mark.parametrize(
    ("cambio", "mensaje"),
    [
        ({"motivo": "  "}, "motivo del precio"),
        ({"monto": Decimal("0")}, "mayor que cero"),
        ({"vigente_desde": date(2026, 1, 2)}, "hoy o en una fecha futura"),
    ],
)
def test_validaciones_al_registrar(jefe_comercial, producto, cambio, mensaje):
    with pytest.raises(ValidationError, match=mensaje):
        _registrar(jefe_comercial, producto, **cambio)
    assert not Bitacora.objects.exists()


def test_producto_inactivo_no_recibe_precios(jefe_comercial, producto):
    producto.activo = False
    producto.save()
    with pytest.raises(ValidationError, match="no está activo"):
        _registrar(jefe_comercial, producto)


def test_mismo_dia_duplicado_se_explica(jefe_comercial, producto):
    manana = HOY() + timedelta(days=1)
    _registrar(jefe_comercial, producto, vigente_desde=manana)
    with pytest.raises(ValidationError, match="Anúlalo primero"):
        _registrar(jefe_comercial, producto, vigente_desde=manana)
    _registrar(jefe_comercial, producto, vigente_desde=HOY())
    with pytest.raises(ValidationError, match="Elige otra fecha"):
        _registrar(jefe_comercial, producto, vigente_desde=HOY())


def test_precio_especial_valida_canal_del_cliente(jefe_comercial, producto, empresa):
    with pytest.raises(ValidationError, match="canal empresa"):
        _registrar(jefe_comercial, producto, cliente=empresa, canal=CanalPrecio.CONSUMIDOR)
    especial = _registrar(jefe_comercial, producto, cliente=empresa, monto=Decimal("9800"))
    assert precio_vigente(producto, empresa, HOY()) == Decimal("9800")
    assert "CL-01" in Bitacora.objects.get(entidad_id=especial.pk).motivo


@pytest.mark.parametrize("rol", [Rol.OPERARIO, Rol.CLIENTE_EMPRESA, Rol.CONSUMIDOR])
def test_roles_externos_no_gestionan_precios(crear_usuario, producto, rol):
    usuario = crear_usuario(rol=rol)
    with pytest.raises(PermissionDenied):
        _registrar(usuario, producto)
    with pytest.raises(PermissionDenied):
        anular_precio(usuario=usuario, precio=PrecioCliente.objects.get(), motivo="x")


def test_anular_precio_futuro(jefe_comercial, producto, empresa):
    manana = HOY() + timedelta(days=1)
    futuro = _registrar(jefe_comercial, producto, vigente_desde=manana)
    anulado = anular_precio(usuario=jefe_comercial, precio=futuro, motivo="Error de digitación")
    assert anulado.anulado and anulado.anulado_por == jefe_comercial
    assert precio_vigente(producto, empresa, manana) == Decimal("10000")
    assert Bitacora.objects.filter(accion="anular_precio", entidad_id=futuro.pk).exists()
    # Repetir la anulación no hace nada más; se puede volver a programar ese día.
    anular_precio(usuario=jefe_comercial, precio=futuro, motivo="otra vez")
    assert Bitacora.objects.filter(accion="anular_precio").count() == 1
    _registrar(jefe_comercial, producto, vigente_desde=manana, monto=Decimal("10400"))


def test_no_se_anula_un_precio_vigente_ni_sin_motivo(jefe_comercial, producto):
    vigente = PrecioCliente.objects.get()
    with pytest.raises(ValidationError, match="aún no se aplican a ningún pedido"):
        anular_precio(usuario=jefe_comercial, precio=vigente, motivo="Error")
    with pytest.raises(ValidationError, match="motivo de la anulación"):
        anular_precio(usuario=jefe_comercial, precio=vigente, motivo=" ")


def test_precios_no_se_borran(producto):
    with pytest.raises(ProtectedError):
        PrecioCliente.objects.get().delete()


def test_resumen_de_precios(jefe_comercial, producto, empresa):
    manana = HOY() + timedelta(days=5)
    _registrar(jefe_comercial, producto, vigente_desde=manana, monto=Decimal("11000"))
    _registrar(
        jefe_comercial,
        producto,
        canal=CanalPrecio.CONSUMIDOR,
        monto=Decimal("15000"),
        tipo_monto=TipoMonto.CON_IVA,
    )
    _registrar(jefe_comercial, producto, cliente=empresa, monto=Decimal("9700"))
    sin_precio = Producto.objects.create(codigo="C4-F", nombre="Fragua", ancho_cm=4)
    filas = {fila.producto.codigo: fila for fila in resumen_precios(HOY())}
    fila = filas["C4-L"]
    assert fila.empresa.precio_neto == Decimal("10000")
    assert fila.consumidor_con_iva == Decimal("15000")
    assert [precio.precio_neto for precio in fila.proximos] == [Decimal("11000")]
    assert [precio.cliente for precio in fila.especiales] == [empresa]
    assert filas[sin_precio.codigo].empresa is None


# --- Vistas


@pytest.fixture
def navegador(client, jefe_comercial, con_totp):
    """Cliente de pruebas con la sesión de administración y TOTP activo."""
    client.force_login(con_totp(jefe_comercial))
    return client


def _datos_formulario(producto, **extra):
    """Datos POST válidos del formulario de precio nuevo; `extra` los reemplaza."""
    datos = {
        "producto": producto.pk,
        "canal": CanalPrecio.EMPRESA,
        "cliente": "",
        "monto": "10500",
        "tipo_monto": TipoMonto.NETO,
        "vigente_desde": HOY().isoformat(),
        "motivo": "Alza del cuero",
        "clave_operacion": str(uuid.uuid4()),
    }
    datos.update(extra)
    return datos


@pytest.mark.parametrize("rol", [Rol.OPERARIO, Rol.CLIENTE_EMPRESA, Rol.CONSUMIDOR])
def test_vistas_de_precios_niegan_a_roles_externos(client, crear_usuario, producto, rol):
    client.force_login(crear_usuario(rol=rol))
    precio = PrecioCliente.objects.get()
    for url in (
        reverse("catalogo:precios"),
        reverse("catalogo:nuevo"),
        reverse("catalogo:anular", args=[precio.pk]),
    ):
        assert client.get(url).status_code == 403
    assert client.post(reverse("catalogo:nuevo"), _datos_formulario(producto)).status_code == 403
    assert PrecioCliente.objects.count() == 1


def test_pagina_de_precios_muestra_resumen_e_historial(navegador, producto):
    respuesta = navegador.get(reverse("catalogo:precios"))
    assert respuesta.status_code == 200
    assert respuesta.context["puede_gestionar"] is True
    assert respuesta.context["filas"][0].empresa.precio_neto == Decimal("10000")
    assert len(respuesta.context["historial"]) == 1
    assert "$10.000" in respuesta.content.decode()


def test_registrar_precio_por_formulario(navegador, producto):
    respuesta = navegador.post(reverse("catalogo:nuevo"), _datos_formulario(producto), follow=True)
    assert respuesta.redirect_chain[-1][0] == reverse("catalogo:precios")
    assert "registrado desde" in respuesta.content.decode()
    assert PrecioCliente.objects.count() == 2


def test_formulario_explica_errores_del_servicio(navegador, producto):
    ayer = (HOY() - timedelta(days=1)).isoformat()
    respuesta = navegador.post(
        reverse("catalogo:nuevo"), _datos_formulario(producto, vigente_desde=ayer)
    )
    assert "hoy o en una fecha futura" in respuesta.content.decode()
    empresa = Cliente.objects.create(razon_social="X", tipo=TipoCliente.EMPRESA)
    respuesta = navegador.post(
        reverse("catalogo:nuevo"),
        _datos_formulario(producto, cliente=empresa.pk, canal=CanalPrecio.CONSUMIDOR),
    )
    assert "canal empresa" in respuesta.content.decode()
    assert PrecioCliente.objects.count() == 1


def test_anular_por_formulario(navegador, jefe_comercial, producto):
    futuro = _registrar(jefe_comercial, producto, vigente_desde=HOY() + timedelta(days=3))
    url = reverse("catalogo:anular", args=[futuro.pk])
    assert navegador.get(url).status_code == 200
    assert "motivo" in navegador.post(url, {"motivo": ""}).content.decode().lower()
    respuesta = navegador.post(url, {"motivo": "Error de digitación"}, follow=True)
    assert "anulado" in respuesta.content.decode()
    futuro.refresh_from_db()
    assert futuro.anulado


def test_anular_un_precio_vigente_por_formulario_se_rechaza(navegador, producto):
    vigente = PrecioCliente.objects.get()
    respuesta = navegador.post(reverse("catalogo:anular", args=[vigente.pk]), {"motivo": "x"})
    contenido = respuesta.content.decode()
    assert "ya no se puede anular" in contenido
    assert 'name="motivo"' not in contenido
    vigente.refresh_from_db()
    assert not vigente.anulado


def test_filtro_por_producto(navegador, jefe_comercial, producto):
    otro = Producto.objects.create(codigo="C3-L", nombre="3 cm", ancho_cm=3)
    _registrar(jefe_comercial, otro)
    respuesta = navegador.get(reverse("catalogo:precios"), {"producto": otro.pk})
    assert [precio.producto for precio in respuesta.context["historial"]] == [otro]


def test_admin_de_django_es_solo_lectura(client, crear_usuario, con_totp, producto):
    dueno = con_totp(crear_usuario(rol=Rol.DUENO, is_staff=True, is_superuser=True))
    client.force_login(dueno)
    assert client.get(reverse("admin:catalogo_preciocliente_add")).status_code == 403
