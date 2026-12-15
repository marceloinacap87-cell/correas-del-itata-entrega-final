"""Lectura y validación de planillas de carga inicial (HU-13).

Este módulo solo lee y valida formatos: no toca la base de datos. Las reglas que dependen de lo
ya guardado (un RUT usado por otro cliente, un material inexistente) y la importación están en
`inventario.services`.

Cada error se informa con el número de fila que el usuario ve en Excel (la fila 1 son los
títulos) y la columna, para que pueda corregir la planilla y volver a validarla.
"""

import re
import unicodedata
import zipfile
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from typing import IO, Any

from openpyxl import load_workbook

from apps.ventas.rut import normalizar_rut, rut_es_valido

MAX_FILAS = 5000  # unos 49.000 registros al año en total: 5.000 filas cubren cualquier carga
MAX_BYTES = 2 * 1024 * 1024  # 2 MB
FILA_TITULOS = 1  # los errores de columnas ausentes se informan en la fila de títulos
CLAVE_FILA = "_fila"  # número de fila de Excel que acompaña a cada registro validado
# Un .xlsx es un zip: se revisa lo que ocupa descomprimido antes de abrirlo, para que un archivo
# pequeño no se infle a cientos de MB en memoria (zip bomb).
MAX_DESCOMPRIMIDO = 50 * 1024 * 1024  # 50 MB
MAX_RAZON_COMPRESION = 100  # el XML de una planilla real rara vez se comprime más de 20 a 1
# Topes de las columnas de destino: DecimalField(12, 2) y PositiveIntegerField de PostgreSQL.
MAX_DIGITOS_ENTEROS = 10
MAX_ENTERO = 2_147_483_647
# Valores de error que Excel guarda en la celda cuando una fórmula falla.
ERRORES_EXCEL = {"#N/A", "#DIV/0!", "#VALUE!", "#REF!", "#NAME?", "#NUM!", "#NULL!"}

Fila = tuple[int, dict[str, Any]]  # (número de fila en Excel, valores por columna)


class ArchivoInvalidoError(Exception):
    """El archivo no se puede leer como planilla de carga (formato, tamaño o contenido)."""


@dataclass(frozen=True)
class Columna:
    """Columna esperada en la planilla, con su ayuda para la pantalla."""

    nombre: str
    obligatoria: bool
    descripcion: str


@dataclass(frozen=True)
class TipoCarga:
    """Un tipo de carga: qué se importa y con qué columnas."""

    clave: str
    nombre: str
    descripcion: str
    columnas: tuple[Columna, ...]

    @property
    def nombres(self) -> set[str]:
        """Nombres de todas las columnas que reconoce la carga."""
        return {columna.nombre for columna in self.columnas}


@dataclass(frozen=True)
class ErrorFila:
    """Un problema de la planilla. Los que no son graves se muestran, pero no impiden importar."""

    fila: int
    columna: str
    mensaje: str
    grave: bool = True


TIPOS: dict[str, TipoCarga] = {
    "clientes": TipoCarga(
        "clientes",
        "Clientes",
        "Crea los clientes nuevos y actualiza los existentes, identificados por su código.",
        (
            Columna("codigo", True, "Código del cliente, por ejemplo CL-01 (hasta 10 caracteres)."),
            Columna("razon_social", True, "Nombre o razón social."),
            Columna("tipo", True, "empresa o consumidor."),
            Columna("plazo_pago_dias", True, "Plazo de pago pactado, en días."),
            Columna("cupo_credito", True, "Cupo de crédito en pesos, por ejemplo 8900000."),
            Columna("rut", False, "RUT con dígito verificador, por ejemplo 76.100.001-2."),
            Columna("giro", False, "Giro tributario."),
            Columna("direccion", False, "Dirección de despacho y facturación."),
            Columna("ciudad", False, "Ciudad."),
            Columna("categoria", False, "Categoría comercial A, B o C (RN-07)."),
        ),
    ),
    "demanda": TipoCarga(
        "demanda",
        "Historial de demanda mensual",
        "Correas vendidas por mes. La proyección de demanda necesita al menos 24 meses (CU-10).",
        (
            Columna("periodo", True, "Mes, como fecha o en formato AAAA-MM (por ejemplo 2024-01)."),
            Columna("correas", True, "Correas vendidas en el mes."),
        ),
    ),
    "stock": TipoCarga(
        "stock",
        "Stock inicial de materiales",
        "Fija el stock físico de cada material desde el conteo inicial (Tabla B.12).",
        (
            Columna("codigo", True, "Código del material, por ejemplo CUE-NEG."),
            Columna(
                "stock_fisico", True, "Cantidad en bodega: pieles o unidades (hasta 2 decimales)."
            ),
        ),
    ),
}


# --- Lectura


def normalizar_encabezado(texto: Any) -> str:
    """'Razón social ' -> 'razon_social': sin tildes, en minúsculas y con guiones bajos."""
    sin_tildes = unicodedata.normalize("NFKD", str(texto)).encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z0-9]+", "_", sin_tildes.strip().lower()).strip("_")


def _es_vacio(valor: Any) -> bool:
    return valor is None or (isinstance(valor, str) and not valor.strip())


def _tamano(archivo: IO[bytes]) -> int:
    tamano = getattr(archivo, "size", None)
    if tamano is not None:
        return int(tamano)
    posicion = archivo.tell()
    archivo.seek(0, 2)
    tamano = archivo.tell()
    archivo.seek(posicion)
    return tamano


def _revisar_zip(archivo: IO[bytes]) -> None:
    """Rechaza el archivo si descomprimido ocupa demasiado o se comprime de forma anómala."""
    posicion = archivo.tell()
    try:
        with zipfile.ZipFile(archivo) as contenedor:
            partes = contenedor.infolist()
    except (zipfile.BadZipFile, OSError) as error:
        raise ArchivoInvalidoError("El archivo no es una planilla de Excel válida.") from error
    finally:
        archivo.seek(posicion)
    descomprimido = sum(parte.file_size for parte in partes)
    comprimido = sum(parte.compress_size for parte in partes) or 1
    if descomprimido > MAX_DESCOMPRIMIDO or descomprimido / comprimido > MAX_RAZON_COMPRESION:
        raise ArchivoInvalidoError(
            "La planilla ocupa demasiado al abrirla: guárdala de nuevo solo con los datos."
        )


def leer_xlsx(
    archivo: IO[bytes], *, max_filas: int = MAX_FILAS, max_bytes: int = MAX_BYTES
) -> tuple[list[str], list[Fila]]:
    """Encabezados normalizados y filas con datos de la primera hoja.

    Solo acepta .xlsx (no .xlsm con macros) y lee los valores ya calculados, nunca fórmulas.
    Las filas completamente vacías se omiten sin cambiar la numeración de Excel.
    """
    nombre = str(getattr(archivo, "name", "")).lower()
    if not nombre.endswith(".xlsx"):
        raise ArchivoInvalidoError("Sube una planilla de Excel con extensión .xlsx.")
    if _tamano(archivo) > max_bytes:
        raise ArchivoInvalidoError(f"La planilla pesa más de {max_bytes // (1024 * 1024)} MB.")
    _revisar_zip(archivo)
    try:
        libro = load_workbook(archivo, read_only=True, data_only=True)
    except Exception as error:  # zip dañado, XML inválido o un archivo que no es Excel
        raise ArchivoInvalidoError("El archivo no es una planilla de Excel válida.") from error
    try:
        hoja = libro.worksheets[0]
        filas_crudas = hoja.iter_rows(values_only=True)
        titulos = next(filas_crudas, None)
        if not titulos or all(_es_vacio(t) for t in titulos):
            raise ArchivoInvalidoError(
                "La planilla no tiene filas: la primera fila lleva los títulos."
            )
        encabezados = [normalizar_encabezado(t) if not _es_vacio(t) else "" for t in titulos]
        repetidos = sorted({e for e in encabezados if e and encabezados.count(e) > 1})
        if repetidos:
            raise ArchivoInvalidoError(
                f"La columna «{repetidos[0]}» aparece más de una vez en la fila de títulos."
            )
        filas: list[Fila] = []
        for numero, valores in enumerate(filas_crudas, start=FILA_TITULOS + 1):
            if all(_es_vacio(v) for v in valores):
                continue
            if len(filas) >= max_filas:
                raise ArchivoInvalidoError(f"La planilla supera las {max_filas} filas permitidas.")
            filas.append((numero, {e: v for e, v in zip(encabezados, valores, strict=False) if e}))
    finally:
        libro.close()
    if not filas:
        raise ArchivoInvalidoError("La planilla no tiene filas de datos bajo los títulos.")
    return [e for e in encabezados if e], filas


# --- Interpretación de valores


class _ValorInvalido(Exception):
    """Un valor no tiene el formato esperado; el mensaje explica el problema."""


def _texto(valor: Any) -> str:
    if _es_vacio(valor):
        return ""
    if isinstance(valor, float) and valor.is_integer():
        return str(int(valor))
    return str(valor).strip()


_MILES = re.compile(r"^-?\d{1,3}(\.\d{3})+$")


def _numero(valor: Any) -> Decimal:
    """Número desde una celda o un texto con formato chileno ("$8.900.000" o "2,5")."""
    if isinstance(valor, bool):
        raise _ValorInvalido("no es un número")
    if isinstance(valor, int | Decimal):
        return Decimal(valor)
    if isinstance(valor, float):
        return Decimal(str(valor))
    texto = str(valor).strip().replace("$", "").replace(" ", "")
    if "_" in texto:
        raise _ValorInvalido("no es un número")  # Decimal("1_000") se aceptaría
    if "," in texto:
        texto = texto.replace(".", "").replace(",", ".")  # 1.234,5 -> 1234.5
    elif _MILES.match(texto):
        texto = texto.replace(".", "")  # 8.900.000 -> 8900000
    try:
        numero = Decimal(texto)
    except InvalidOperation as error:
        raise _ValorInvalido("no es un número") from error
    if not numero.is_finite():  # "NaN", "sNaN" e "Infinity" son Decimal válidos, no cantidades
        raise _ValorInvalido("no es un número")
    return numero


def _cabe_en_la_columna(numero: Decimal, mensaje: str) -> Decimal:
    """Exige hasta 2 decimales y 10 dígitos enteros, como DecimalField(12, 2)."""
    # Primero el tamaño: quantize de un número enorme lanza InvalidOperation.
    if abs(numero) >= 10**MAX_DIGITOS_ENTEROS or numero != numero.quantize(Decimal("0.01")):
        raise _ValorInvalido(mensaje)
    return numero


def _monto(valor: Any) -> Decimal:
    """Monto en pesos; acepta "$8.900.000" escrito como texto."""
    try:
        numero = _numero(valor)
    except _ValorInvalido as error:
        raise _ValorInvalido("no es un monto válido") from error
    return _cabe_en_la_columna(
        numero, "no es un monto válido: admite hasta 2 decimales y 10 dígitos enteros"
    )


def _cantidad(valor: Any) -> Decimal:
    """Cantidad de material: hasta 2 decimales y 10 dígitos enteros."""
    return _cabe_en_la_columna(
        _numero(valor), "no es una cantidad válida: admite hasta 2 decimales y 10 dígitos enteros"
    )


def _entero(valor: Any) -> int:
    try:
        numero = _numero(valor)
    except _ValorInvalido as error:
        raise _ValorInvalido("debe ser un número entero") from error
    if numero != numero.to_integral_value():
        raise _ValorInvalido("debe ser un número entero")
    if abs(numero) > MAX_ENTERO:
        raise _ValorInvalido("es demasiado grande")
    return int(numero)


def _mes(valor: Any) -> date:
    """Primer día del mes desde una fecha o un texto AAAA-MM, AAAA/MM, MM-AAAA o MM/AAAA."""
    if isinstance(valor, datetime):
        return date(valor.year, valor.month, 1)
    if isinstance(valor, date):
        return date(valor.year, valor.month, 1)
    texto = _texto(valor)
    for patron, orden in ((r"^(\d{4})[-/](\d{1,2})$", "am"), (r"^(\d{1,2})[-/](\d{4})$", "ma")):
        coincide = re.match(patron, texto)
        if coincide:
            primero, segundo = (int(g) for g in coincide.groups())
            ano, mes = (primero, segundo) if orden == "am" else (segundo, primero)
            try:
                return date(ano, mes, 1)
            except ValueError:  # mes 13 o año 0: se informa con el formato esperado
                break
    raise _ValorInvalido("usa el formato AAAA-MM, por ejemplo 2024-01")


# --- Validación por tipo


class _Revision:
    """Acumula los errores de una fila y convierte valores sin cortar la revisión."""

    def __init__(
        self, numero: int, fila: dict[str, Any], ausentes: set[str], presentes: set[str]
    ) -> None:
        self.numero = numero
        self.fila = fila
        self.ausentes = ausentes
        self.presentes = presentes  # columnas que trae la planilla, aunque esta celda esté vacía
        self.errores: list[ErrorFila] = []

    def error(self, columna: str, mensaje: str) -> None:
        self.errores.append(ErrorFila(self.numero, columna, mensaje))

    def valor(
        self,
        columna: str,
        convertir: Callable[[Any], Any] = _texto,
        *,
        obligatoria: bool = False,
        largo: int | None = None,
    ) -> Any:
        """Valor convertido de la columna, o None si falta o es inválido (y queda el error)."""
        if columna in self.ausentes:
            return None  # la columna completa falta: ya se informó una vez en la fila de títulos
        crudo = self.fila.get(columna)
        if _es_vacio(crudo):
            if obligatoria:
                self.error(columna, f"La columna «{columna}» es obligatoria.")
            return None
        if isinstance(crudo, str) and crudo.strip().upper() in ERRORES_EXCEL:
            self.error(columna, f"La celda tiene el error de Excel {crudo.strip()}: corrígela.")
            return None
        try:
            convertido = convertir(crudo)
        except _ValorInvalido as error:
            self.error(columna, f"«{_texto(crudo)}» {error}.")
            return None
        if largo is not None and len(str(convertido)) > largo:
            self.error(columna, f"Admite hasta {largo} caracteres.")
            return None
        return convertido


def _validar_cliente(revision: _Revision) -> dict[str, Any] | None:
    codigo = revision.valor("codigo", lambda v: _texto(v).upper(), obligatoria=True, largo=10)
    razon = revision.valor("razon_social", obligatoria=True, largo=150)
    tipo = revision.valor("tipo", lambda v: _texto(v).lower(), obligatoria=True)
    if tipo is not None and tipo not in {"empresa", "consumidor"}:
        revision.error("tipo", "Debe ser empresa o consumidor.")
    plazo = revision.valor("plazo_pago_dias", _entero, obligatoria=True)
    if plazo is not None and plazo < 0:
        revision.error("plazo_pago_dias", "Debe ser 0 o más.")
    cupo = revision.valor("cupo_credito", _monto, obligatoria=True)
    if cupo is not None and cupo < 0:
        revision.error("cupo_credito", "Debe ser 0 o más.")
    rut = revision.valor("rut")
    if rut and not rut_es_valido(rut):
        revision.error("rut", "El RUT no es válido: revisa el número y el dígito verificador.")
    categoria = revision.valor("categoria", lambda v: _texto(v).upper()) or ""
    if categoria not in {"", "A", "B", "C"}:
        revision.error("categoria", "Debe ser A, B o C, o quedar vacía.")
    giro = revision.valor("giro", largo=150) or ""
    direccion = revision.valor("direccion", largo=200) or ""
    ciudad = revision.valor("ciudad", largo=80) or ""
    if revision.errores:
        return None
    registro = {
        "codigo": codigo,
        "razon_social": razon,
        "tipo": tipo,
        "plazo_pago_dias": plazo,
        "cupo_credito": cupo,
    }
    opcionales = {
        "rut": normalizar_rut(rut) if rut else None,
        "categoria": categoria,
        "giro": giro,
        "direccion": direccion,
        "ciudad": ciudad,
    }
    # Una columna opcional que la planilla no trae no se toca: actualizar un cliente con las
    # cinco columnas obligatorias no le borra el RUT ni la categoría. Si la columna está y la
    # celda está vacía, el campo queda vacío.
    registro.update({k: v for k, v in opcionales.items() if k in revision.presentes})
    return registro


def _validar_demanda(revision: _Revision, hoy: date) -> dict[str, Any] | None:
    periodo = revision.valor("periodo", _mes, obligatoria=True)
    if periodo is not None and periodo > date(hoy.year, hoy.month, 1):
        revision.error("periodo", f"{periodo:%Y-%m} es un mes futuro: el historial es pasado.")
    correas = revision.valor("correas", _entero, obligatoria=True)
    if correas is not None and correas < 0:
        revision.error("correas", "Debe ser 0 o más.")
    if revision.errores:
        return None
    return {"periodo": periodo, "correas": correas}


def _validar_stock(revision: _Revision) -> dict[str, Any] | None:
    codigo = revision.valor("codigo", lambda v: _texto(v).upper(), obligatoria=True, largo=20)
    stock = revision.valor("stock_fisico", _cantidad, obligatoria=True)
    if stock is not None and stock < 0:
        revision.error("stock_fisico", "Debe ser 0 o más.")
    if revision.errores:
        return None
    return {"codigo": codigo, "stock_fisico": stock}


# Columnas que no pueden repetirse dentro de una misma planilla.
_UNICAS = {"clientes": ("codigo", "rut"), "demanda": ("periodo",), "stock": ("codigo",)}


def validar(
    tipo: str, filas: Iterable[Fila], *, hoy: date
) -> tuple[list[dict[str, Any]], list[ErrorFila]]:
    """Registros normalizados de las filas válidas y todos los errores encontrados.

    Revisa las columnas (obligatorias ausentes, desconocidas), cada fila y los valores repetidos
    dentro de la planilla. `hoy` decide qué meses son futuros en el historial.
    """
    definicion = TIPOS[tipo]
    filas = list(filas)
    presentes: set[str] = set().union(*(fila.keys() for _, fila in filas)) if filas else set()
    errores: list[ErrorFila] = []
    ausentes = {c.nombre for c in definicion.columnas if c.obligatoria} - presentes
    for columna in sorted(ausentes):
        errores.append(
            ErrorFila(FILA_TITULOS, columna, f"Falta la columna obligatoria «{columna}».")
        )
    for columna in sorted(presentes - definicion.nombres):
        errores.append(
            ErrorFila(
                FILA_TITULOS,
                columna,
                f"La columna «{columna}» no se usa en esta carga y se ignora.",
                grave=False,
            )
        )
    registros: list[dict[str, Any]] = []
    vistos: dict[tuple[str, Any], int] = {}
    for numero, fila in filas:
        revision = _Revision(numero, fila, ausentes, presentes)
        if tipo == "clientes":
            registro = _validar_cliente(revision)
        elif tipo == "demanda":
            registro = _validar_demanda(revision, hoy)
        else:
            registro = _validar_stock(revision)
        if registro is not None:
            for columna in _UNICAS[tipo]:
                valor = registro.get(columna)
                if not valor:
                    continue
                anterior = vistos.get((columna, valor))
                if anterior is not None:
                    revision.error(columna, f"Repetido: ya está en la fila {anterior}.")
                    registro = None
                    break
            if registro is not None:
                for columna in _UNICAS[tipo]:
                    if registro.get(columna):
                        vistos[(columna, registro[columna])] = numero
                # La fila acompaña al registro para informar los errores que dependen de la base.
                registro[CLAVE_FILA] = numero
                registros.append(registro)
        errores.extend(revision.errores)
    return registros, errores
