"""HU-13: flujo completo de carga (validar, ver errores por fila, confirmar) contra la base."""

import io
from datetime import date, timedelta
from decimal import Decimal

import pytest
from django.core.exceptions import PermissionDenied, ValidationError
from django.core.files.uploadedfile import SimpleUploadedFile
from django.urls import reverse
from django.utils import timezone
from openpyxl import Workbook, load_workbook

from apps.catalogo.models import Material, TipoMaterial, Unidad
from apps.compras.models import DemandaHistorica
from apps.cuentas.models import Bitacora, Rol
from apps.inventario.models import MovimientoInventario
from apps.inventario.services import importar_carga, validar_carga
from apps.ventas.models import Cliente, TipoCliente
from apps.ventas.rut import formatear_rut

pytestmark = pytest.mark.django_db
HOY = date(2026, 11, 9)


def _planilla(encabezados, filas, nombre="carga.xlsx"):
    """Archivo .xlsx en memoria, como lo sube el navegador."""
    libro = Workbook()
    hoja = libro.active
    hoja.append(encabezados)
    for fila in filas:
        hoja.append(fila)
    salida = io.BytesIO()
    libro.save(salida)
    return SimpleUploadedFile(
        nombre,
        salida.getvalue(),
        content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    )


CLIENTES = ["codigo", "razon_social", "tipo", "plazo_pago_dias", "cupo_credito", "rut"]


@pytest.fixture
def material():
    """Cuero negro con 2 pieles reservadas."""
    return Material.objects.create(
        codigo="CUE-NEG",
        nombre="Cuero negro",
        tipo=TipoMaterial.CUERO,
        color="negro",
        unidad=Unidad.PIEL,
        stock_fisico=Decimal("8"),
        stock_reservado=Decimal("2"),
    )


# --- Servicio


def test_clientes_nuevos_y_actualizados(administracion):
    Cliente.objects.create(codigo="CL-01", razon_social="Antes", tipo=TipoCliente.EMPRESA)
    archivo = _planilla(
        CLIENTES,
        [
            ["CL-01", "Cadena Concepción", "empresa", 60, 8900000, formatear_rut(76_100_001)],
            ["CL-02", "Ropa de trabajo", "empresa", 60, "6.500.000", formatear_rut(76_100_002)],
        ],
    )
    resultado = validar_carga("clientes", archivo, hoy=HOY)
    assert resultado.puede_importar
    assert (resultado.nuevas, resultado.actualizadas) == (1, 1)
    importar_carga(
        usuario=administracion, tipo="clientes", registros=resultado.registros, motivo="Inicio"
    )
    assert Cliente.objects.get(codigo="CL-01").razon_social == "Cadena Concepción"
    assert Cliente.objects.get(codigo="CL-02").cupo_credito == Decimal("6500000")
    assert Bitacora.objects.get(accion="carga_clientes").motivo == "Inicio (2 filas)"


def test_rut_de_otro_cliente_es_un_error_de_fila(administracion):
    Cliente.objects.create(
        codigo="CL-09", razon_social="Otro", tipo=TipoCliente.EMPRESA, rut=formatear_rut(76_100_001)
    )
    archivo = _planilla(
        CLIENTES, [["CL-01", "Cadena", "empresa", 60, 1, formatear_rut(76_100_001)]]
    )
    resultado = validar_carga("clientes", archivo, hoy=HOY)
    assert not resultado.puede_importar
    [error] = resultado.errores
    assert (error.fila, error.columna) == (2, "rut")
    assert "CL-09" in error.mensaje


def test_demanda_historica(administracion):
    archivo = _planilla(["periodo", "correas"], [["2024-01", 405], ["2024-02", 360]])
    resultado = validar_carga("demanda", archivo, hoy=HOY)
    importar_carga(
        usuario=administracion, tipo="demanda", registros=resultado.registros, motivo="x"
    )
    assert list(DemandaHistorica.objects.values_list("periodo", "correas")) == [
        (date(2024, 1, 1), 405),
        (date(2024, 2, 1), 360),
    ]
    assert DemandaHistorica.objects.first().cargado_por == administracion
    # Repetir un mes lo actualiza.
    archivo = _planilla(["periodo", "correas"], [["2024-01", 410]])
    resultado = validar_carga("demanda", archivo, hoy=HOY)
    assert (resultado.nuevas, resultado.actualizadas) == (0, 1)
    importar_carga(
        usuario=administracion, tipo="demanda", registros=resultado.registros, motivo="x"
    )
    assert DemandaHistorica.objects.get(periodo=date(2024, 1, 1)).correas == 410


def test_stock_inicial_con_bitacora_por_material(administracion, material):
    archivo = _planilla(["codigo", "stock_fisico"], [["CUE-NEG", 12], ["NO-EXISTE", 3]])
    resultado = validar_carga("stock", archivo, hoy=HOY)
    assert not resultado.puede_importar
    assert [(e.fila, e.columna) for e in resultado.errores] == [(3, "codigo")]
    archivo = _planilla(["codigo", "stock_fisico"], [["cue-neg", "12,5"]])
    resultado = validar_carga("stock", archivo, hoy=HOY)
    importar_carga(
        usuario=administracion, tipo="stock", registros=resultado.registros, motivo="Conteo"
    )
    material.refresh_from_db()
    assert material.stock_fisico == Decimal("12.50")
    assert "8.00 a 12.50" in Bitacora.objects.get(accion="ajustar_stock_inicial").motivo
    assert Bitacora.objects.filter(accion="carga_stock").exists()


def test_stock_menor_que_lo_reservado_se_rechaza(material):
    archivo = _planilla(["codigo", "stock_fisico"], [["CUE-NEG", 1]])
    resultado = validar_carga("stock", archivo, hoy=HOY)
    assert "reservado" in resultado.errores[0].mensaje


def test_excel_no_sobrescribe_stock_con_movimientos(administracion, material):
    inicial = _planilla(["codigo", "stock_fisico"], [[material.codigo, 9]])
    resultado = validar_carga("stock", inicial, hoy=HOY)
    importar_carga(
        usuario=administracion, tipo="stock", registros=resultado.registros, motivo="Apertura"
    )
    movimiento = MovimientoInventario.objects.get(material=material)
    assert movimiento.cantidad == 1 and movimiento.aplicado_en is not None
    posterior = _planilla(["codigo", "stock_fisico"], [[material.codigo, 10]])
    resultado = validar_carga("stock", posterior, hoy=HOY)
    assert not resultado.puede_importar
    assert "Registra un ajuste en Inventario" in resultado.errores[0].mensaje


def test_importar_es_todo_o_nada_si_la_base_cambio(administracion):
    archivo = _planilla(
        CLIENTES,
        [
            ["CL-01", "Uno", "empresa", 30, 1, formatear_rut(76_100_001)],
            ["CL-02", "Dos", "empresa", 30, 1, formatear_rut(76_100_002)],
        ],
    )
    resultado = validar_carga("clientes", archivo, hoy=HOY)
    # Entre la validación y la confirmación otro usuario usa el RUT de la fila 3.
    Cliente.objects.create(
        codigo="CL-99", razon_social="Otro", tipo=TipoCliente.EMPRESA, rut=formatear_rut(76_100_002)
    )
    with pytest.raises(ValidationError, match="vuelve a validar"):
        importar_carga(
            usuario=administracion, tipo="clientes", registros=resultado.registros, motivo="x"
        )
    assert not Cliente.objects.filter(codigo__in=["CL-01", "CL-02"]).exists()
    assert not Bitacora.objects.filter(accion="carga_clientes").exists()


def test_importar_exige_permiso_y_motivo(crear_usuario, administracion):
    registros = [{"periodo": date(2024, 1, 1), "correas": 1, "_fila": 2}]
    with pytest.raises(PermissionDenied):
        importar_carga(
            usuario=crear_usuario(rol=Rol.OPERARIO), tipo="demanda", registros=registros, motivo="x"
        )
    with pytest.raises(ValidationError, match="motivo"):
        importar_carga(usuario=administracion, tipo="demanda", registros=registros, motivo=" ")
    with pytest.raises(ValidationError, match="No hay filas"):
        importar_carga(usuario=administracion, tipo="demanda", registros=[], motivo="x")


# --- Vistas


@pytest.fixture
def navegador(client, administracion, con_totp):
    """Cliente con sesión de administración (con TOTP)."""
    client.force_login(con_totp(administracion))
    return client


def _validar(navegador, tipo, archivo):
    return navegador.post(reverse("cargas:inicio"), {"tipo": tipo, "archivo": archivo})


def test_hu13_muestra_errores_por_fila(navegador):
    """Criterio de HU-13: valida formatos y muestra errores por fila."""
    archivo = _planilla(
        ["periodo", "correas"], [["2024-01", 405], ["2024-13", 10], ["2099-01", -1]]
    )
    respuesta = _validar(navegador, "demanda", archivo)
    resultado = respuesta.context["resultado"]
    assert not resultado.puede_importar
    filas = {(e.fila, e.columna) for e in resultado.errores}
    assert {(3, "periodo"), (4, "periodo"), (4, "correas")} <= filas
    contenido = respuesta.content.decode()
    assert "AAAA-MM" in contenido and "mes futuro" in contenido
    assert not DemandaHistorica.objects.exists()  # validar no guarda nada


def test_flujo_completo_validar_y_confirmar(navegador):
    archivo = _planilla(["periodo", "correas"], [["2024-01", 405], ["2024-02", 360]])
    respuesta = _validar(navegador, "demanda", archivo)
    assert respuesta.context["resultado"].puede_importar
    token = respuesta.context["token"]
    confirmado = navegador.post(
        reverse("cargas:confirmar"), {"token": token, "motivo": "Historial 2024"}, follow=True
    )
    assert "2 filas importadas" in confirmado.content.decode()
    assert DemandaHistorica.objects.count() == 2
    assert confirmado.context["cargas_recientes"][0].accion_legible == (
        "Carga del historial de demanda"
    )
    # El token es de un solo uso: repetir la confirmación no vuelve a importar.
    otra_vez = navegador.post(reverse("cargas:confirmar"), {"token": token, "motivo": "x"})
    assert "ya no está vigente" in otra_vez.content.decode()
    assert Bitacora.objects.filter(accion="carga_demanda").count() == 1


def test_token_vencido_o_ajeno_no_importa(navegador):
    archivo = _planilla(["periodo", "correas"], [["2024-01", 405]])
    token = _validar(navegador, "demanda", archivo).context["token"]
    assert (
        "ya no está vigente"
        in navegador.post(
            reverse("cargas:confirmar"), {"token": "otro", "motivo": "x"}
        ).content.decode()
    )
    sesion = navegador.session
    sesion["carga_pendiente"]["validada_en"] = (timezone.now() - timedelta(hours=1)).isoformat()
    sesion.save()
    respuesta = navegador.post(reverse("cargas:confirmar"), {"token": token, "motivo": "x"})
    assert "ya no está vigente" in respuesta.content.decode()
    assert not DemandaHistorica.objects.exists()


def test_confirmar_sin_motivo_conserva_la_validacion(navegador):
    archivo = _planilla(["periodo", "correas"], [["2024-01", 405]])
    token = _validar(navegador, "demanda", archivo).context["token"]
    sin_motivo = navegador.post(reverse("cargas:confirmar"), {"token": token, "motivo": ""})
    assert "motivo" in sin_motivo.content.decode()
    assert 'id="motivo-carga"' in sin_motivo.content.decode()
    navegador.post(reverse("cargas:confirmar"), {"token": token, "motivo": "Ahora sí"})
    assert DemandaHistorica.objects.count() == 1


def test_archivo_invalido_se_explica_en_el_campo(navegador):
    falso = SimpleUploadedFile("datos.xlsx", b"no es excel")
    respuesta = _validar(navegador, "clientes", falso)
    assert "no es una planilla de Excel" in respuesta.content.decode()
    macros = _planilla(CLIENTES, [["CL-01", "X", "empresa", 1, 1, ""]], nombre="m.xlsm")
    assert ".xlsx" in _validar(navegador, "clientes", macros).content.decode()


def test_plantillas_de_ejemplo_validan_sin_errores(navegador):
    for tipo in ("clientes", "demanda", "stock"):
        respuesta = navegador.get(reverse("cargas:plantilla", args=[tipo]))
        assert respuesta.status_code == 200
        assert f"plantilla_{tipo}.xlsx" in respuesta["Content-Disposition"]
        hoja = load_workbook(io.BytesIO(respuesta.content)).active
        assert hoja.cell(1, 1).value in {"codigo", "periodo"}
    archivo = SimpleUploadedFile(
        "plantilla_clientes.xlsx",
        navegador.get(reverse("cargas:plantilla", args=["clientes"])).content,
    )
    assert _validar(navegador, "clientes", archivo).context["resultado"].puede_importar
    assert navegador.get(reverse("cargas:plantilla", args=["otro"])).status_code == 404


@pytest.mark.parametrize("rol", [Rol.OPERARIO, Rol.CLIENTE_EMPRESA, Rol.CONSUMIDOR])
def test_roles_externos_no_cargan_datos(client, crear_usuario, rol):
    client.force_login(crear_usuario(rol=rol))
    assert client.get(reverse("cargas:inicio")).status_code == 403
    assert client.post(reverse("cargas:confirmar"), {"token": "x"}).status_code == 403
    assert client.get(reverse("cargas:plantilla", args=["clientes"])).status_code == 403


def test_confirmar_solo_por_post(navegador):
    assert navegador.get(reverse("cargas:confirmar")).status_code == 405


def test_cargar_caso_incluye_34_meses_de_historia(monkeypatch):
    from io import StringIO

    from django.core.management import call_command

    monkeypatch.delenv("CLAVE_DEMO", raising=False)
    call_command("cargar_caso", forzar=True, stdout=StringIO())
    call_command("cargar_caso", forzar=True, stdout=StringIO())
    assert DemandaHistorica.objects.count() == 34  # ene-2024 a oct-2026 (CU-10 pide 24)
    assert DemandaHistorica.objects.get(periodo=date(2025, 9, 1)).correas == 1725
    assert not DemandaHistorica.objects.filter(periodo__gte=date(2026, 11, 1)).exists()


def test_mensajes_en_singular_con_una_fila(navegador):
    archivo = _planilla(["periodo", "correas"], [["2024-01", 405]])
    token = _validar(navegador, "demanda", archivo).context["token"]
    respuesta = navegador.post(
        reverse("cargas:confirmar"), {"token": token, "motivo": "Una"}, follow=True
    )
    assert "1 fila importada" in respuesta.content.decode()
    assert Bitacora.objects.get(accion="carga_demanda").motivo == "Una (1 fila)"


def test_advertencias_visibles_aunque_se_pueda_importar(navegador):
    archivo = _planilla(["periodo", "correas", "observacion"], [["2024-01", 405, "x"]])
    respuesta = _validar(navegador, "demanda", archivo)
    assert respuesta.context["resultado"].puede_importar
    assert "Advertencia:" in respuesta.content.decode()


def test_confirmacion_repetida_con_sesion_anterior_no_duplica(navegador):
    archivo = _planilla(["periodo", "correas"], [["2024-01", 405]])
    token = _validar(navegador, "demanda", archivo).context["token"]
    sesion_anterior = navegador.session
    assert sesion_anterior["carga_pendiente"]["token"] == token
    datos = {"token": token, "motivo": "Historial"}
    navegador.post(reverse("cargas:confirmar"), datos)
    # Simula otra petición que ya había leído la sesión antes de consumir el token.
    sesion_anterior.save()
    respuesta = navegador.post(reverse("cargas:confirmar"), datos)
    assert "Esta carga ya fue importada." in respuesta.content.decode()
    assert Bitacora.objects.filter(accion="carga_demanda").count() == 1
