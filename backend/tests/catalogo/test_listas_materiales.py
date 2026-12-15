"""HU-08 (lista de materiales versionada) y HU-09 (materiales que exige un pedido)."""

import threading
import uuid
from decimal import Decimal
from io import StringIO

import pytest
from django.core.exceptions import PermissionDenied, ValidationError
from django.core.management import call_command
from django.db import connection, connections
from django.db.models import ProtectedError
from django.urls import reverse

from apps.catalogo.models import (
    Color,
    LineaLista,
    ListaMateriales,
    Material,
    TipoMaterial,
    Unidad,
    Variante,
)
from apps.catalogo.services import (
    ComponenteSolicitado,
    crear_version_lista,
    materiales_de_pedido,
    recetas_activas,
)
from apps.cuentas.models import Bitacora, Rol
from apps.ventas.models import Canal
from apps.ventas.services import LineaSolicitada, registrar_pedido

pytestmark = pytest.mark.django_db


@pytest.fixture
def materiales():
    """Cuero negro y café, hebilla y remaches con stock de prueba."""
    datos = [
        ("CUE-NEG", TipoMaterial.CUERO, Color.NEGRO, Unidad.PIEL, "8"),
        ("CUE-CAF", TipoMaterial.CUERO, Color.CAFE, Unidad.PIEL, "5"),
        ("HEB-EST", TipoMaterial.HEBILLA, "", Unidad.UNIDAD, "1000"),
        ("REM-PAS", TipoMaterial.REMACHE, "", Unidad.UNIDAD, "3000"),
    ]
    return {
        codigo: Material.objects.create(
            codigo=codigo,
            nombre=codigo,
            tipo=tipo,
            color=color,
            unidad=unidad,
            stock_fisico=Decimal(fisico),
        )
        for codigo, tipo, color, unidad, fisico in datos
    }


@pytest.fixture
def dueno(crear_usuario):
    """Usuario dueño, el único que cambia las listas."""
    return crear_usuario(rol=Rol.DUENO, nombre="Rodrigo Sepúlveda")


def _receta(materiales, cuero="CUE-NEG"):
    """Receta típica de una correa de 4 cm: cuero con 5 % de holgura, hebilla y 2 remaches."""
    return [
        ComponenteSolicitado(materiales[cuero], Decimal("0.0368"), Decimal("5")),
        ComponenteSolicitado(materiales["HEB-EST"], Decimal("1"), Decimal("0")),
        ComponenteSolicitado(materiales["REM-PAS"], Decimal("2"), Decimal("0")),
    ]


def _version(usuario, variante, componentes, **extra):
    """Crea una versión con un motivo y una clave nuevos, salvo que se indiquen."""
    return crear_version_lista(
        usuario=usuario,
        variante=variante,
        componentes=componentes,
        motivo=extra.pop("motivo", "Medición del rendimiento"),
        clave_operacion=extra.pop("clave", uuid.uuid4()),
        **extra,
    )


# --- HU-08: versiones


def test_primera_version_y_reemplazo(dueno, variante, materiales):
    [v1] = _version(dueno, variante, _receta(materiales))
    [v2] = _version(
        dueno,
        variante,
        [ComponenteSolicitado(materiales["CUE-NEG"], Decimal("0.0340"), Decimal("5"))],
    )
    v1.refresh_from_db()
    assert (v1.version, v1.activa) == (1, False)
    assert (v2.version, v2.activa) == (2, True)
    assert v1.lineas.count() == 3  # la versión anterior se conserva intacta
    assert v2.lineas.get().cantidad == Decimal("0.0340")
    assert recetas_activas([variante.pk])[variante.pk][0].cantidad == Decimal("0.0340")


def test_criterio_hu08_cantidad_unidad_y_version(dueno, variante, materiales):
    [lista] = _version(dueno, variante, _receta(materiales))
    linea = lista.lineas.get(material__codigo="CUE-NEG")
    assert linea.cantidad == Decimal("0.0368")
    assert linea.material.unidad == Unidad.PIEL
    assert linea.holgura_pct == Decimal("5")
    assert lista.version == 1
    assert linea.por_cien == Decimal("0.0368") * 105
    assert "v1" in str(lista) and "CUE-NEG" in str(linea)


def test_version_nueva_queda_en_la_bitacora(dueno, variante, materiales):
    _version(dueno, variante, _receta(materiales))
    [v2] = _version(dueno, variante, _receta(materiales), motivo="Cambio de proveedor")
    entrada = Bitacora.objects.filter(accion="nueva_version_lista").latest("id")
    assert entrada.entidad_id == v2.pk
    assert entrada.motivo.startswith("Cambio de proveedor")
    assert "v1 a v2" in entrada.motivo


def test_reintento_con_la_misma_clave_no_crea_otra_version(dueno, variante, materiales):
    clave = uuid.uuid4()
    primera = _version(dueno, variante, _receta(materiales), clave=clave)
    segunda = _version(dueno, variante, _receta(materiales), clave=clave)
    assert primera == segunda
    assert ListaMateriales.objects.count() == 1


def test_aplicar_a_todos_los_largos_del_mismo_color(dueno, variante, materiales):
    creadas = _version(dueno, variante, _receta(materiales), aplicar_a_color=True)
    assert len(creadas) == 4
    assert {lista.variante.color for lista in creadas} == {Color.NEGRO}
    assert {lista.variante.largo_cm for lista in creadas} == {90, 100, 110, 120}
    assert Bitacora.objects.filter(accion="nueva_version_lista").count() == 4


@pytest.mark.parametrize(
    ("componentes", "mensaje"),
    [
        ([], "al menos un material"),
        ("repetido", "repetido"),
        ("cuero_cafe", "cuero café"),
    ],
)
def test_validaciones_de_la_lista(dueno, variante, materiales, componentes, mensaje):
    if componentes == "repetido":
        componentes = [*_receta(materiales), _receta(materiales)[1]]
    elif componentes == "cuero_cafe":
        componentes = _receta(materiales, cuero="CUE-CAF")  # variante negra
    with pytest.raises(ValidationError, match=mensaje):
        _version(dueno, variante, componentes)
    assert not ListaMateriales.objects.exists()


def test_cantidad_y_holgura_fuera_de_rango(dueno, variante, materiales):
    malo = [ComponenteSolicitado(materiales["HEB-EST"], Decimal("0"), Decimal("150"))]
    with pytest.raises(ValidationError) as error:
        _version(dueno, variante, malo)
    assert any("mayor que cero" in m for m in error.value.messages)
    assert any("entre 0 y 100" in m for m in error.value.messages)


def test_motivo_obligatorio(dueno, variante, materiales):
    with pytest.raises(ValidationError, match="motivo"):
        _version(dueno, variante, _receta(materiales), motivo="  ")


@pytest.mark.parametrize("rol", [Rol.ADMINISTRACION, Rol.OPERARIO, Rol.CLIENTE_EMPRESA])
def test_solo_el_dueno_cambia_las_listas(crear_usuario, variante, materiales, rol):
    with pytest.raises(PermissionDenied):
        _version(crear_usuario(rol=rol), variante, _receta(materiales))


def test_listas_no_se_borran(dueno, variante, materiales):
    [lista] = _version(dueno, variante, _receta(materiales))
    with pytest.raises(ProtectedError):
        lista.delete()


def test_stock_nunca_negativo_en_la_base(materiales):
    from django.db import IntegrityError, transaction

    with pytest.raises(IntegrityError), transaction.atomic():
        Material.objects.filter(codigo="HEB-EST").update(stock_fisico=Decimal("-1"))


@pytest.mark.django_db(transaction=True)
@pytest.mark.skipif(connection.vendor != "postgresql", reason="Requiere bloqueo de filas real")
def test_dos_versiones_simultaneas_no_repiten_numero(dueno, variante, materiales):
    errores: list[BaseException] = []
    barrera = threading.Barrier(2)

    def crear() -> None:
        try:
            barrera.wait()
            _version(dueno, variante, _receta(materiales))
        except BaseException as error:  # noqa: BLE001
            errores.append(error)
        finally:
            connections.close_all()

    hilos = [threading.Thread(target=crear) for _ in range(2)]
    for hilo in hilos:
        hilo.start()
    for hilo in hilos:
        hilo.join()
    assert errores == []
    versiones = sorted(variante.listas.values_list("version", flat=True))
    assert versiones == [1, 2]
    assert variante.listas.filter(activa=True).count() == 1


# --- HU-09: materiales que exige un pedido


def _pedido(jefe_comercial, empresa, lineas):
    """Pedido de empresa con las líneas dadas como (variante, cantidad)."""
    return registrar_pedido(
        usuario=jefe_comercial,
        cliente=empresa,
        canal=Canal.TELEFONO,
        lineas=[LineaSolicitada(v, c) for v, c in lineas],
        clave_operacion=uuid.uuid4(),
    ).pedido


def test_hu09_calcula_por_producto_con_holgura_en_el_cuero(
    dueno, jefe_comercial, empresa, variante, materiales
):
    _version(dueno, variante, _receta(materiales))
    pedido = _pedido(jefe_comercial, empresa, [(variante, 150)])
    resultado = materiales_de_pedido(pedido)
    filas = {fila.material.codigo: fila for fila in resultado.lineas}
    assert filas["CUE-NEG"].requerido == Decimal("0.0368") * 150 * Decimal("1.05")  # 5,796
    assert filas["HEB-EST"].requerido == 150
    assert filas["REM-PAS"].requerido == 300
    assert filas["CUE-NEG"].faltante == 0  # 8 pieles alcanzan
    assert filas["CUE-NEG"].formato == "2g" and filas["HEB-EST"].formato == "-2g"
    assert not resultado.hay_faltantes and resultado.sin_lista == []


def test_faltante_considera_lo_reservado(dueno, jefe_comercial, empresa, variante, materiales):
    _version(dueno, variante, _receta(materiales))
    Material.objects.filter(codigo="CUE-NEG").update(stock_reservado=Decimal("5"))
    pedido = _pedido(jefe_comercial, empresa, [(variante, 150)])
    cuero = next(f for f in materiales_de_pedido(pedido).lineas if f.material.codigo == "CUE-NEG")
    assert cuero.disponible == Decimal("3")
    assert cuero.faltante == cuero.requerido - 3
    assert materiales_de_pedido(pedido).hay_faltantes


def test_lo_entregado_no_se_vuelve_a_pedir(dueno, jefe_comercial, empresa, variante, materiales):
    _version(dueno, variante, _receta(materiales))
    pedido = _pedido(jefe_comercial, empresa, [(variante, 100)])
    pedido.lineas.update(cantidad_entregada=60)
    hebillas = next(
        f for f in materiales_de_pedido(pedido).lineas if f.material.codigo == "HEB-EST"
    )
    assert hebillas.requerido == 40


def test_variante_sin_lista_se_informa(jefe_comercial, empresa, variante, materiales):
    pedido = _pedido(jefe_comercial, empresa, [(variante, 60)])
    resultado = materiales_de_pedido(pedido)
    assert resultado.lineas == []
    assert resultado.sin_lista == [str(variante)]


def test_calcular_no_cambia_el_stock(dueno, jefe_comercial, empresa, variante, materiales):
    _version(dueno, variante, _receta(materiales))
    pedido = _pedido(jefe_comercial, empresa, [(variante, 500)])
    antes = list(Material.objects.values_list("stock_fisico", "stock_reservado"))
    materiales_de_pedido(pedido)
    assert list(Material.objects.values_list("stock_fisico", "stock_reservado")) == antes


# --- Vistas


@pytest.fixture
def navegador_dueno(client, dueno, con_totp):
    """Cliente con sesión del dueño (con TOTP)."""
    client.force_login(con_totp(dueno))
    return client


def test_pagina_de_materiales(navegador_dueno, dueno, variante, materiales):
    _version(dueno, variante, _receta(materiales))
    respuesta = navegador_dueno.get(reverse("materiales:lista"))
    assert respuesta.status_code == 200
    assert len(respuesta.context["materiales"]) == 4
    [producto_c3, producto_c4] = sorted(
        respuesta.context["productos"], key=lambda p: p.producto.codigo
    )
    con_lista = [v for v in producto_c4.variantes if v.lista is not None]
    assert [v.variante for v in con_lista] == [variante]


def test_pagina_de_la_variante_y_su_historial(navegador_dueno, dueno, variante, materiales):
    _version(dueno, variante, _receta(materiales))
    _version(dueno, variante, _receta(materiales))
    respuesta = navegador_dueno.get(reverse("materiales:variante", args=[variante.pk]))
    assert respuesta.status_code == 200
    assert respuesta.context["lista_activa"].version == 2
    assert [lista.version for lista in respuesta.context["historial"]] == [2, 1]
    assert respuesta.context["puede_gestionar"] is True


def test_formulario_precargado_y_guardado(navegador_dueno, dueno, variante, materiales):
    _version(dueno, variante, _receta(materiales))
    url = reverse("materiales:nueva_version", args=[variante.pk])
    formulario = navegador_dueno.get(url)
    assert formulario.status_code == 200
    assert formulario.context["lineas"].initial[0]["material"] == materiales["CUE-NEG"]
    datos = {
        "motivo": "Nueva medición",
        "clave_operacion": str(uuid.uuid4()),
        "lineas-TOTAL_FORMS": "3",
        "lineas-INITIAL_FORMS": "0",
        "lineas-MIN_NUM_FORMS": "0",
        "lineas-MAX_NUM_FORMS": "20",
        "lineas-0-material": materiales["CUE-NEG"].pk,
        "lineas-0-cantidad": "0.0350",
        "lineas-0-holgura_pct": "5",
        "lineas-1-material": materiales["HEB-EST"].pk,
        "lineas-1-cantidad": "1",
        "lineas-1-holgura_pct": "",
    }
    respuesta = navegador_dueno.post(url, datos, follow=True)
    assert "Versión nueva guardada" in respuesta.content.decode()
    activa = variante.listas.get(activa=True)
    assert activa.version == 2
    assert activa.lineas.count() == 2


def test_formulario_explica_errores(navegador_dueno, variante, materiales):
    url = reverse("materiales:nueva_version", args=[variante.pk])
    datos = {
        "motivo": "x",
        "clave_operacion": str(uuid.uuid4()),
        "lineas-TOTAL_FORMS": "1",
        "lineas-INITIAL_FORMS": "0",
        "lineas-MIN_NUM_FORMS": "0",
        "lineas-MAX_NUM_FORMS": "20",
        "lineas-0-material": materiales["CUE-CAF"].pk,
        "lineas-0-cantidad": "0.0368",
        "lineas-0-holgura_pct": "5",
    }
    contenido = navegador_dueno.post(url, datos).content.decode()
    assert "cuero café" in contenido
    datos["lineas-0-cantidad"] = ""
    contenido = navegador_dueno.post(url, datos).content.decode()
    assert "Indica la cantidad por correa" in contenido
    assert not ListaMateriales.objects.exists()


def test_bodega_ve_pero_no_cambia_lista(client, jefe_bodega, con_totp, variante):
    client.force_login(con_totp(jefe_bodega))
    assert client.get(reverse("materiales:lista")).status_code == 200
    respuesta = client.get(reverse("materiales:variante", args=[variante.pk]))
    assert respuesta.context["puede_gestionar"] is False
    assert client.get(reverse("materiales:nueva_version", args=[variante.pk])).status_code == 403


@pytest.mark.parametrize("rol", [Rol.OPERARIO, Rol.CLIENTE_EMPRESA, Rol.CONSUMIDOR])
def test_roles_externos_no_ven_materiales(client, crear_usuario, variante, rol):
    client.force_login(crear_usuario(rol=rol))
    assert client.get(reverse("materiales:lista")).status_code == 403
    assert client.get(reverse("materiales:variante", args=[variante.pk])).status_code == 403


def test_detalle_del_pedido_muestra_lo_que_falta(
    client, con_totp, dueno, jefe_comercial, empresa, variante, materiales
):
    _version(dueno, variante, _receta(materiales))
    pedido = _pedido(jefe_comercial, empresa, [(variante, 500)])  # 19,32 pieles; hay 8
    client.force_login(con_totp(jefe_comercial))
    respuesta = client.get(reverse("ventas:detalle", args=[pedido.numero]))
    assert respuesta.context["materiales_pedido"].hay_faltantes
    assert "Materiales que exige el pedido" in respuesta.content.decode()


def test_cargar_caso_crea_materiales_y_listas(monkeypatch):
    monkeypatch.delenv("CLAVE_DEMO", raising=False)
    call_command("cargar_caso", forzar=True, stdout=StringIO())
    call_command("cargar_caso", forzar=True, stdout=StringIO())
    assert Material.objects.count() == 7
    assert ListaMateriales.objects.filter(activa=True).count() == 48
    assert ListaMateriales.objects.count() == 48  # repetir no crea versiones nuevas
    c3 = Variante.objects.get(producto__codigo="C3-L", color=Color.MIEL, largo_cm=90)
    cuero = LineaLista.objects.get(lista__variante=c3, material__tipo=TipoMaterial.CUERO)
    assert (cuero.material.codigo, cuero.cantidad, cuero.holgura_pct) == (
        "CUE-MIE",
        Decimal("0.027548"),  # 1 / 36,3 con 6 decimales (D-21)
        Decimal("5"),
    )
    fragua = Variante.objects.filter(producto__codigo="C4-F").first()
    assert LineaLista.objects.filter(lista__variante=fragua, material__codigo="HEB-FRA").exists()
    assert Material.objects.get(codigo="HEB-FRA").tope_mensual == 200
    assert Material.objects.get(codigo="CUE-CAF").disponible == 5


# --- Revisión: precisión, pedidos cerrados, compra entera, variantes inactivas y claves


def test_seis_decimales_conservan_el_centesimo(
    dueno, jefe_comercial, empresa, variante, materiales
):
    """1/27,2 = 0,036765: 280 correas con 5 % dan 10,81 pieles (con 4 decimales salía 10,82)."""
    cuero = [ComponenteSolicitado(materiales["CUE-NEG"], Decimal("0.036765"), Decimal("5"))]
    _version(dueno, variante, cuero)
    pedido = _pedido(jefe_comercial, empresa, [(variante, 280)])
    [fila] = materiales_de_pedido(pedido).lineas
    assert round(fila.requerido, 2) == Decimal("10.81")


@pytest.mark.parametrize(
    "estado", ["en_produccion", "despachado", "entregado", "cancelado", "rechazado"]
)
def test_pedidos_que_ya_no_necesitan_material_no_se_calculan(
    dueno, jefe_comercial, empresa, variante, materiales, estado
):
    from apps.ventas.models import Pedido

    _version(dueno, variante, _receta(materiales))
    pedido = _pedido(jefe_comercial, empresa, [(variante, 500)])
    Pedido.objects.filter(pk=pedido.pk).update(estado=estado)
    pedido.refresh_from_db()
    assert materiales_de_pedido(pedido) is None


def test_cuanto_comprar_se_redondea_hacia_arriba(
    dueno, jefe_comercial, empresa, variante, materiales
):
    _version(dueno, variante, _receta(materiales))
    pedido = _pedido(jefe_comercial, empresa, [(variante, 500)])  # 19,32 pieles; hay 8
    cuero = next(f for f in materiales_de_pedido(pedido).lineas if f.material.codigo == "CUE-NEG")
    assert cuero.faltante == Decimal("0.0368") * 500 * Decimal("1.05") - 8
    assert cuero.a_comprar == 12  # 11,32 pieles se compran como 12


def test_detalle_muestra_cuanto_comprar(
    client, con_totp, dueno, jefe_comercial, empresa, variante, materiales
):
    _version(dueno, variante, _receta(materiales))
    pedido = _pedido(jefe_comercial, empresa, [(variante, 500)])
    client.force_login(con_totp(jefe_comercial))
    contenido = client.get(reverse("ventas:detalle", args=[pedido.numero])).content.decode()
    assert "Comprar 12 pieles" in contenido


def test_variante_inactiva_no_recibe_lista(dueno, variante, materiales):
    variante.activa = False
    variante.save()
    with pytest.raises(ValidationError, match="no está activa"):
        _version(dueno, variante, _receta(materiales))
    hermanas = _version(
        dueno,
        Variante.objects.get(producto=variante.producto, color=Color.NEGRO, largo_cm=90),
        _receta(materiales),
        aplicar_a_color=True,
    )
    assert variante not in [lista.variante for lista in hermanas]  # la inactiva queda fuera


def test_clave_de_otra_variante_se_rechaza(dueno, variante, materiales):
    clave = uuid.uuid4()
    _version(dueno, variante, _receta(materiales), clave=clave)
    otra = Variante.objects.get(producto=variante.producto, color=Color.CAFE, largo_cm=100)
    with pytest.raises(ValidationError, match="otra variante"):
        _version(dueno, otra, _receta(materiales, cuero="CUE-CAF"), clave=clave)


def test_reservado_nunca_supera_fisico_en_la_base(materiales):
    from django.db import IntegrityError, transaction

    with pytest.raises(IntegrityError), transaction.atomic():
        Material.objects.filter(codigo="CUE-NEG").update(stock_reservado=Decimal("9"))


def test_repetir_la_carga_no_pisa_el_stock(monkeypatch):
    monkeypatch.delenv("CLAVE_DEMO", raising=False)
    call_command("cargar_caso", forzar=True, stdout=StringIO())
    Material.objects.filter(codigo="CUE-NEG").update(stock_fisico=Decimal("3"))
    call_command("cargar_caso", forzar=True, stdout=StringIO())
    assert Material.objects.get(codigo="CUE-NEG").stock_fisico == 3


def test_pantallas_con_consultas_acotadas(
    navegador_dueno, django_assert_max_num_queries, monkeypatch
):
    """Tras la carga del caso (48 variantes), ninguna pantalla crece con los datos."""
    monkeypatch.delenv("CLAVE_DEMO", raising=False)
    call_command("cargar_caso", forzar=True, stdout=StringIO())
    variante_caso = Variante.objects.first()
    from apps.ventas.models import Pedido

    pedido = Pedido.objects.order_by("numero").first()
    with django_assert_max_num_queries(10):
        navegador_dueno.get(reverse("materiales:lista"))
    with django_assert_max_num_queries(10):
        navegador_dueno.get(reverse("materiales:variante", args=[variante_caso.pk]))
    # Incluye consultas fijas para lo cortado, roles del encabezado y etapa actual (HU-108).
    with django_assert_max_num_queries(16):
        navegador_dueno.get(reverse("ventas:detalle", args=[pedido.numero]))


@pytest.mark.django_db(transaction=True)
@pytest.mark.skipif(connection.vendor != "postgresql", reason="Requiere bloqueo de filas real")
def test_envios_simultaneos_con_la_misma_clave_crean_una_version(dueno, variante, materiales):
    clave = uuid.uuid4()
    resultados: list = []
    errores: list[BaseException] = []
    barrera = threading.Barrier(4)

    def enviar() -> None:
        try:
            barrera.wait()
            resultados.append(_version(dueno, variante, _receta(materiales), clave=clave))
        except BaseException as error:  # noqa: BLE001
            errores.append(error)
        finally:
            connections.close_all()

    hilos = [threading.Thread(target=enviar) for _ in range(4)]
    for hilo in hilos:
        hilo.start()
    for hilo in hilos:
        hilo.join()
    assert errores == []
    assert ListaMateriales.objects.count() == 1
    assert Bitacora.objects.filter(accion="nueva_version_lista").count() == 1
