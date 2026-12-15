"""HU-13: validación de planillas por fila. Las pruebas se escribieron antes que el código."""

import io
from datetime import date, datetime
from decimal import Decimal

import pytest
from openpyxl import Workbook

from apps.inventario.cargas import (
    TIPOS,
    ArchivoInvalidoError,
    leer_xlsx,
    validar,
)

HOY = date(2026, 11, 9)


def _xlsx(filas, encabezados=None):
    """Planilla en memoria: la primera fila son los encabezados."""
    libro = Workbook()
    hoja = libro.active
    hoja.append(encabezados or list(filas[0].keys()) if filas else encabezados or [])
    for fila in filas:
        hoja.append(list(fila.values()))
    salida = io.BytesIO()
    libro.save(salida)
    salida.seek(0)
    salida.name = "carga.xlsx"
    return salida


def _errores_por_fila(errores):
    return {(e.fila, e.columna) for e in errores}


# --- Lectura del archivo


def test_lee_encabezados_normalizados_y_numero_de_fila_de_excel():
    archivo = _xlsx([{" Código ": "CL-01", "Razón social": "Cadena"}])
    encabezados, filas = leer_xlsx(archivo)
    assert encabezados == ["codigo", "razon_social"]
    assert filas == [(2, {"codigo": "CL-01", "razon_social": "Cadena"})]  # la fila 1 son títulos


def test_ignora_filas_vacias():
    archivo = _xlsx([{"codigo": "A"}, {"codigo": None}, {"codigo": "B"}])
    _, filas = leer_xlsx(archivo)
    assert [numero for numero, _ in filas] == [2, 4]


def test_rechaza_archivos_que_no_son_xlsx():
    falso = io.BytesIO(b"esto no es una planilla")
    falso.name = "datos.xlsx"
    with pytest.raises(ArchivoInvalidoError, match="Excel"):
        leer_xlsx(falso)
    macro = _xlsx([{"codigo": "A"}])
    macro.name = "con_macros.xlsm"
    with pytest.raises(ArchivoInvalidoError, match=".xlsx"):
        leer_xlsx(macro)


def test_rechaza_planillas_demasiado_grandes():
    archivo = _xlsx([{"codigo": f"C{i}"} for i in range(12)])
    with pytest.raises(ArchivoInvalidoError, match="10 filas"):
        leer_xlsx(archivo, max_filas=10)


def test_rechaza_planilla_sin_filas():
    with pytest.raises(ArchivoInvalidoError, match="no tiene filas"):
        leer_xlsx(_xlsx([], encabezados=["codigo"]))


# --- Clientes


def _cliente(**cambios):
    datos = {
        "codigo": "CL-01",
        "rut": "76.100.001-2",
        "razon_social": "Cadena de vestuario Concepción",
        "giro": "Vestuario",
        "direccion": "Av. Siempre Viva 1",
        "ciudad": "Concepción",
        "tipo": "Empresa",
        "plazo_pago_dias": 60,
        "cupo_credito": 8900000,
        "categoria": "a",
    }
    datos.update(cambios)
    return datos


def test_clientes_validos_se_normalizan():
    registros, errores = validar("clientes", [(2, _cliente())], hoy=HOY)
    assert errores == []
    [registro] = registros
    assert registro["codigo"] == "CL-01"
    assert registro["rut"] == "76100001-2"
    assert registro["tipo"] == "empresa"
    assert registro["categoria"] == "A"
    assert registro["cupo_credito"] == Decimal("8900000")
    assert registro["plazo_pago_dias"] == 60


@pytest.mark.parametrize(
    ("cambio", "columna", "mensaje"),
    [
        ({"codigo": ""}, "codigo", "obligatoria"),
        ({"razon_social": None}, "razon_social", "obligatoria"),
        ({"rut": "12.345.678-0"}, "rut", "RUT no es válido"),
        ({"tipo": "proveedor"}, "tipo", "empresa o consumidor"),
        ({"plazo_pago_dias": -5}, "plazo_pago_dias", "0 o más"),
        ({"plazo_pago_dias": "treinta"}, "plazo_pago_dias", "número entero"),
        ({"cupo_credito": "mucho"}, "cupo_credito", "monto"),
        ({"categoria": "Z"}, "categoria", "A, B o C"),
        ({"codigo": "X" * 11}, "codigo", "10 caracteres"),
    ],
)
def test_errores_de_cliente_por_columna(cambio, columna, mensaje):
    registros, errores = validar("clientes", [(7, _cliente(**cambio))], hoy=HOY)
    assert registros == []
    assert (7, columna) in _errores_por_fila(errores)
    assert any(mensaje in e.mensaje for e in errores if e.columna == columna)


def test_montos_con_formato_chileno_en_texto():
    registros, errores = validar("clientes", [(2, _cliente(cupo_credito="$8.900.000"))], hoy=HOY)
    assert errores == []
    assert registros[0]["cupo_credito"] == Decimal("8900000")


def test_duplicados_dentro_de_la_planilla():
    filas = [
        (2, _cliente()),
        (3, _cliente(rut="")),  # mismo código
        (4, _cliente(codigo="CL-02")),  # mismo RUT
    ]
    _, errores = validar("clientes", filas, hoy=HOY)
    assert (3, "codigo") in _errores_por_fila(errores)
    assert (4, "rut") in _errores_por_fila(errores)
    assert any("fila 2" in e.mensaje for e in errores)


def test_columna_obligatoria_ausente_se_informa_una_vez():
    filas = [(2, {"codigo": "CL-01"}), (3, {"codigo": "CL-02"})]
    _, errores = validar("clientes", filas, hoy=HOY)
    faltantes = [e for e in errores if e.fila == 1]
    assert {e.columna for e in faltantes} >= {"razon_social", "tipo"}


def test_columnas_desconocidas_se_advierten():
    _, errores = validar("clientes", [(2, {**_cliente(), "telefono": "123"})], hoy=HOY)
    assert any(e.columna == "telefono" and "no se usa" in e.mensaje for e in errores)


# --- Historial de demanda


def test_demanda_acepta_fechas_y_textos_de_mes():
    filas = [
        (2, {"periodo": datetime(2024, 1, 1), "correas": 405}),
        (3, {"periodo": "2024-02", "correas": 360.0}),
        (4, {"periodo": "03-2024", "correas": "420"}),
    ]
    registros, errores = validar("demanda", filas, hoy=HOY)
    assert errores == []
    assert [r["periodo"] for r in registros] == [
        date(2024, 1, 1),
        date(2024, 2, 1),
        date(2024, 3, 1),
    ]
    assert [r["correas"] for r in registros] == [405, 360, 420]


@pytest.mark.parametrize(
    ("fila", "columna", "mensaje"),
    [
        ({"periodo": "2027-01", "correas": 10}, "periodo", "futuro"),
        ({"periodo": "enero", "correas": 10}, "periodo", "AAAA-MM"),
        ({"periodo": "2024-13", "correas": 10}, "periodo", "AAAA-MM"),
        ({"periodo": "2024-01", "correas": -1}, "correas", "0 o más"),
        ({"periodo": "2024-01", "correas": 10.5}, "correas", "número entero"),
    ],
)
def test_errores_de_demanda(fila, columna, mensaje):
    _, errores = validar("demanda", [(5, fila)], hoy=HOY)
    assert any(e.fila == 5 and e.columna == columna and mensaje in e.mensaje for e in errores)


def test_el_mes_en_curso_se_acepta_y_no_se_repiten_meses():
    filas = [(2, {"periodo": "2026-11", "correas": 100}), (3, {"periodo": "2026-11", "correas": 9})]
    _, errores = validar("demanda", filas, hoy=HOY)
    assert [(e.fila, e.columna) for e in errores] == [(3, "periodo")]


# --- Stock inicial


def test_stock_valido_y_errores():
    filas = [
        (2, {"codigo": "cue-neg", "stock_fisico": 8}),
        (3, {"codigo": "HEB-EST", "stock_fisico": "1.000"}),
        (4, {"codigo": "REM-PAS", "stock_fisico": -3}),
        (5, {"codigo": "HIL-TIN", "stock_fisico": "2,555"}),
        (6, {"codigo": "CUE-NEG", "stock_fisico": 1}),
    ]
    registros, errores = validar("stock", filas, hoy=HOY)
    assert registros[0] == {"codigo": "CUE-NEG", "stock_fisico": Decimal("8"), "_fila": 2}
    assert registros[1]["stock_fisico"] == Decimal("1000")
    assert (4, "stock_fisico") in _errores_por_fila(errores)
    assert any(e.fila == 5 and "2 decimales" in e.mensaje for e in errores)
    assert (6, "codigo") in _errores_por_fila(errores)  # repetido


def test_tipo_desconocido():
    with pytest.raises(KeyError):
        validar("proveedores", [], hoy=HOY)


def test_cada_tipo_declara_sus_columnas():
    assert set(TIPOS) == {"clientes", "demanda", "stock"}
    for tipo in TIPOS.values():
        assert any(columna.obligatoria for columna in tipo.columnas)
        assert tipo.nombre and tipo.descripcion
