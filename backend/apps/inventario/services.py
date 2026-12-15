"""Servicios de inventario. En I1: la carga inicial desde planillas (HU-13, D-23).

La carga tiene dos pasos. `validar_carga` lee la planilla y revisa formatos y reglas contra la
base, sin guardar nada. `importar_carga` guarda todo o nada en una transacción y deja la carga en
la bitácora. Entre ambos pasos los registros validados viajan en la sesión (`codificar` y
`decodificar`), porque el navegador no vuelve a enviar el archivo.
"""

from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal
from typing import IO, Any
from uuid import UUID, uuid4

from django.core.exceptions import PermissionDenied, ValidationError
from django.db import IntegrityError, transaction
from django.utils import timezone

from apps.catalogo.models import Material
from apps.compras.models import DemandaHistorica
from apps.cuentas.services import registrar
from apps.ventas.models import Cliente

from .cargas import CLAVE_FILA, TIPOS, ErrorFila, leer_xlsx, validar
from .models import ConfirmacionCarga, MovimientoInventario, TipoMovimiento

ACCIONES = {
    "clientes": "carga_clientes",
    "demanda": "carga_demanda",
    "stock": "carga_stock",
}
ACCIONES_LEGIBLES = {
    "carga_clientes": "Carga de clientes",
    "carga_demanda": "Carga del historial de demanda",
    "carga_stock": "Carga del stock inicial",
}


def filas_en_texto(cantidad: int) -> str:
    """ "1 fila" o "N filas", para mensajes y la bitácora."""
    return "1 fila" if cantidad == 1 else f"{cantidad} filas"


@dataclass
class ResultadoValidacion:
    """Resultado del paso de validación, listo para la pantalla."""

    tipo: str
    nombre_archivo: str
    total_filas: int
    registros: list[dict[str, Any]]
    errores: list[ErrorFila] = field(default_factory=list)
    nuevas: int = 0
    actualizadas: int = 0
    errores_omitidos: int = 0

    @property
    def tipo_nombre(self) -> str:
        """Nombre del tipo de carga para mostrar."""
        return TIPOS[self.tipo].nombre

    @property
    def puede_importar(self) -> bool:
        """Se importa solo si no hay errores graves y quedó al menos una fila válida."""
        return bool(self.registros) and not any(error.grave for error in self.errores)


def _revisar_contra_la_base(
    tipo: str, registros: list[dict[str, Any]]
) -> tuple[list[ErrorFila], int]:
    """Reglas que dependen de lo guardado. Devuelve los errores y cuántas filas son nuevas."""
    errores: list[ErrorFila] = []
    if tipo == "clientes":
        existentes = set(
            Cliente.objects.filter(codigo__in=[r["codigo"] for r in registros]).values_list(
                "codigo", flat=True
            )
        )
        ruts = {r["rut"]: r for r in registros if r.get("rut")}
        for rut, codigo in Cliente.objects.filter(rut__in=ruts).values_list("rut", "codigo"):
            registro = ruts[rut]
            if codigo != registro["codigo"]:
                errores.append(
                    ErrorFila(
                        registro[CLAVE_FILA], "rut", f"Ese RUT ya pertenece al cliente {codigo}."
                    )
                )
        return errores, sum(1 for r in registros if r["codigo"] not in existentes)
    if tipo == "demanda":
        meses_existentes = set(
            DemandaHistorica.objects.filter(
                periodo__in=[r["periodo"] for r in registros]
            ).values_list("periodo", flat=True)
        )
        return errores, sum(1 for r in registros if r["periodo"] not in meses_existentes)
    materiales = Material.objects.in_bulk([r["codigo"] for r in registros], field_name="codigo")
    con_movimientos = set(
        MovimientoInventario.objects.filter(material_id__in=[m.pk for m in materiales.values()])
        .values_list("material_id", flat=True)
        .distinct()
    )
    for registro in registros:
        material = materiales.get(registro["codigo"])
        if material is None:
            errores.append(
                ErrorFila(registro[CLAVE_FILA], "codigo", "No existe un material con ese código.")
            )
        elif registro["stock_fisico"] < material.stock_reservado:
            errores.append(
                ErrorFila(
                    registro[CLAVE_FILA],
                    "stock_fisico",
                    f"Es menor que lo ya reservado ({material.stock_reservado}).",
                )
            )
        elif material.pk in con_movimientos and registro["stock_fisico"] != material.stock_fisico:
            errores.append(
                ErrorFila(
                    registro[CLAVE_FILA],
                    "stock_fisico",
                    "Este material ya tiene movimientos. Registra un ajuste en Inventario.",
                )
            )
    return errores, 0  # el stock solo actualiza materiales existentes


def validar_carga(tipo: str, archivo: IO[bytes], *, hoy: date) -> ResultadoValidacion:
    """Lee y valida la planilla completa, sin guardar nada.

    Lanza `ArchivoInvalidoError` si el archivo no se puede leer como planilla.
    """
    _, filas = leer_xlsx(archivo)
    registros, errores = validar(tipo, filas, hoy=hoy)
    errores_base, nuevas = _revisar_contra_la_base(tipo, registros)
    filas_con_error = {error.fila for error in errores_base}
    validos = [r for r in registros if r[CLAVE_FILA] not in filas_con_error]
    todos = sorted([*errores, *errores_base], key=lambda e: (e.fila, e.columna))
    return ResultadoValidacion(
        tipo=tipo,
        nombre_archivo=str(getattr(archivo, "name", "")),
        total_filas=len(filas),
        registros=validos,
        errores=todos,
        nuevas=nuevas,
        actualizadas=len(validos) - nuevas if tipo != "stock" else len(validos),
    )


# --- Paso intermedio: los registros viajan en la sesión como JSON


def codificar(registros: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Convierte Decimal y date a texto para guardarlos en la sesión (JSON)."""
    return [
        {
            clave: str(valor) if isinstance(valor, Decimal | date) else valor
            for clave, valor in registro.items()
        }
        for registro in registros
    ]


def decodificar(tipo: str, registros: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Inverso de `codificar`: devuelve los tipos que espera cada carga."""
    salida = []
    for registro in registros:
        registro = dict(registro)
        if tipo == "clientes":
            registro["cupo_credito"] = Decimal(registro["cupo_credito"])
        elif tipo == "demanda":
            registro["periodo"] = date.fromisoformat(registro["periodo"])
        else:
            registro["stock_fisico"] = Decimal(registro["stock_fisico"])
        salida.append(registro)
    return salida


# --- Importación


def _guardar_clientes(usuario: Any, registros: list[dict[str, Any]], motivo: str) -> None:
    """Crea o actualiza cada cliente y deja en la bitácora qué pasó con cada uno.

    Solo se asignan las columnas que trae el registro: las opcionales ausentes de la planilla
    conservan su valor (ver `cargas._validar_cliente`). El cupo de crédito es dinero, así que la
    bitácora guarda el valor anterior y el nuevo cuando cambia.
    """
    codigos = sorted(r["codigo"] for r in registros)
    existentes = {
        c.codigo: c
        for c in Cliente.objects.select_for_update().filter(codigo__in=codigos).order_by("codigo")
    }
    for registro in registros:
        cliente = existentes.get(registro["codigo"])
        nuevo = cliente is None
        if cliente is None:
            cliente = Cliente(codigo=registro["codigo"])
        cupo_anterior = cliente.cupo_credito
        for campo, valor in registro.items():
            if campo not in {"codigo", CLAVE_FILA}:
                setattr(cliente, campo, valor)
        try:
            cliente.full_clean()
        except ValidationError as error:
            # No debería ocurrir tras validar la planilla, pero si ocurre se dice en qué fila.
            raise ValidationError(
                [f"Fila {registro[CLAVE_FILA]}: {mensaje}" for mensaje in error.messages]
            ) from error
        cliente.save()
        if nuevo:
            detalle = "cliente nuevo"
        elif cliente.cupo_credito != cupo_anterior:
            detalle = f"cupo {cupo_anterior} a {cliente.cupo_credito}"
        else:
            detalle = "datos actualizados"
        registrar(usuario, "cargar_cliente", cliente, motivo=f"{motivo[:120]} ({detalle})")


def _guardar_demanda(usuario: Any, registros: list[dict[str, Any]], motivo: str) -> None:
    """Guarda cada mes; si reemplaza un valor distinto, la bitácora guarda el anterior."""
    anteriores = {
        d.periodo: d
        for d in DemandaHistorica.objects.select_for_update()
        .filter(periodo__in=[r["periodo"] for r in registros])
        .order_by("periodo")
    }
    for registro in registros:
        demanda = anteriores.get(registro["periodo"])
        if demanda is None:
            DemandaHistorica.objects.create(
                periodo=registro["periodo"], correas=registro["correas"], cargado_por=usuario
            )
            continue
        if demanda.correas == registro["correas"]:
            continue
        anterior = demanda.correas
        demanda.correas = registro["correas"]
        demanda.cargado_por = usuario
        demanda.save(update_fields=["correas", "cargado_por"])
        registrar(
            usuario,
            "reemplazar_demanda",
            demanda,
            motivo=f"{motivo[:120]} ({demanda.periodo:%Y-%m}: {anterior} a {demanda.correas})",
        )


def _guardar_stock(usuario: Any, registros: list[dict[str, Any]], motivo: str) -> None:
    """Fija el stock físico; cada cambio queda en la bitácora con el valor anterior y el nuevo.

    Desde I2 el stock cambia solo con movimientos de inventario (HU-10); esta carga es el
    punto de partida y por eso deja una entrada por material.
    """
    codigos = [r["codigo"] for r in registros]
    # Mismo orden de bloqueo que las reservas.
    materiales = {
        m.codigo: m
        for m in Material.objects.select_for_update().filter(codigo__in=codigos).order_by("pk")
    }
    for registro in registros:
        material = materiales.get(registro["codigo"])
        if material is None:
            raise ValidationError(f"Fila {registro[CLAVE_FILA]}, codigo: el material ya no existe.")
        anterior = material.stock_fisico
        # Mismos 2 decimales que la columna, para que la bitácora muestre lo que quedó guardado.
        nuevo = registro["stock_fisico"].quantize(Decimal("0.01"))
        if nuevo < material.stock_reservado:
            # Con el material ya bloqueado: una reserva hecha tras la validación no se pisa.
            raise ValidationError(
                f"Fila {registro[CLAVE_FILA]}, stock_fisico: es menor que lo ya reservado "
                f"({material.stock_reservado}). Vuelve a validar la planilla."
            )
        if nuevo == anterior:
            continue
        if MovimientoInventario.objects.filter(material=material).exists():
            raise ValidationError(
                f"Fila {registro[CLAVE_FILA]}, stock_fisico: el material ya tiene movimientos. "
                "Registra un ajuste en Inventario."
            )
        material.stock_fisico = nuevo
        material.save(update_fields=["stock_fisico"])
        MovimientoInventario.objects.create(
            material=material,
            usuario=usuario,
            tipo=TipoMovimiento.AJUSTE,
            cantidad=nuevo - anterior,
            referencia="Carga de stock inicial",
            motivo=motivo[:200],
            clave_operacion=uuid4(),
            aplicado_en=timezone.now(),
        )
        registrar(
            usuario,
            "ajustar_stock_inicial",
            material,
            motivo=f"{motivo[:120]} ({anterior} a {material.stock_fisico})",
        )


def importar_carga(
    *,
    usuario: Any,
    tipo: str,
    registros: list[dict[str, Any]],
    motivo: str,
    clave: UUID | None = None,
) -> int:
    """Guarda la carga validada: todo o nada (HU-13). Devuelve cuántas filas se importaron.

    Vuelve a revisar las reglas contra la base, porque pudo cambiar algo entre la validación y
    la confirmación (por ejemplo, otro usuario creó un cliente con el mismo RUT).
    """
    if not usuario.has_perm("inventario.cargar_datos"):
        raise PermissionDenied("No tienes permiso para cargar datos.")
    motivo = (motivo or "").strip()
    if not motivo:
        raise ValidationError("Indica el motivo de la carga: queda en la bitácora.")
    if not registros:
        raise ValidationError("No hay filas válidas para importar.")
    try:
        with transaction.atomic():
            if clave is not None:
                _, nueva = ConfirmacionCarga.objects.get_or_create(clave=clave)
                if not nueva:
                    raise ValidationError("Esta carga ya fue importada.")
            errores, _ = _revisar_contra_la_base(tipo, registros)
            if errores:
                raise ValidationError(
                    [f"Fila {e.fila}, {e.columna}: {e.mensaje}" for e in errores]
                    + ["Los datos cambiaron desde la validación: vuelve a validar la planilla."]
                )
            if tipo == "clientes":
                _guardar_clientes(usuario, registros, motivo)
            elif tipo == "demanda":
                _guardar_demanda(usuario, registros, motivo)
            else:
                _guardar_stock(usuario, registros, motivo)
            # La carga completa queda como una entrada: la "entidad" es la carga y el id, las
            # filas. Cada cliente, mes reemplazado o material tiene además su propia entrada.
            registrar(
                usuario,
                ACCIONES[tipo],
                (f"carga_{tipo}", len(registros)),
                motivo=f"{motivo[:150]} ({filas_en_texto(len(registros))})",
            )
    except IntegrityError as error:
        # Otra carga simultánea creó el mismo código, RUT o mes: no se guardó nada.
        raise ValidationError(
            "Otra carga guardó datos al mismo tiempo: vuelve a validar la planilla."
        ) from error
    return len(registros)
