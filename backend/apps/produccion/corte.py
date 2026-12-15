"""Cálculo y publicación de un plan de corte para una orden."""

from dataclasses import asdict, dataclass
from decimal import Decimal
from uuid import UUID

from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction

from apps.cuentas.models import Usuario
from apps.cuentas.services import registrar
from motores.corte import GrupoCorte, LineaCorte, ParametrosCorte, sugerir_corte

from .models import ColumnaCorte, GrupoPlanCorte, OrdenTrabajo, PlanCorte

# Correas de 4 cm por piel que el dueño declara obtener hoy (Informe 2, Anexo A, 26-11-2026).
# Es una estimación sin medición: la pantalla lo dice. No hay línea base para 3 cm.
REFERENCIA_TALLER = {4: Decimal("28.6")}


@dataclass(frozen=True)
class AhorroCuero:
    ancho_cm: int
    color: str
    correas: int
    referencia: Decimal
    correas_por_piel: Decimal
    pieles_taller: Decimal
    pieles_plan: Decimal
    ahorro_pieles: Decimal
    ahorro_pct: Decimal
    precio_piel: Decimal | None
    ahorro_pesos: Decimal | None


@dataclass(frozen=True)
class FranjaPiel:
    y: int
    largo_a: int
    largo_b: int | None
    fin: int


@dataclass(frozen=True)
class DibujoPiel:
    largo: int
    ancho: int
    franjas: tuple[FranjaPiel, ...]
    alto_columna: int
    uso_pct: Decimal


def _precios_cuero() -> dict[str, Decimal]:
    """Precio neto por piel del proveedor principal, por color (Tabla B.12)."""
    from apps.catalogo.models import TipoMaterial
    from apps.compras.models import ProveedorMaterial

    precios: dict[str, Decimal] = {}
    for color, precio in ProveedorMaterial.objects.filter(
        material__tipo=TipoMaterial.CUERO, es_respaldo=False
    ).values_list("material__color", "precio_neto"):
        if color not in precios or precio < precios[color]:
            precios[color] = precio
    return precios


def ahorro_cuero(grupos) -> list[AhorroCuero]:  # type: ignore[no-untyped-def]
    """Compara las pieles del plan con las que el taller usa hoy para las mismas correas."""
    precios = _precios_cuero()
    resultado = []
    for grupo in grupos:
        referencia = REFERENCIA_TALLER.get(grupo.ancho_cm)
        if referencia is None or not grupo.correas_por_piel:
            continue
        taller = Decimal(grupo.correas) / referencia
        plan = Decimal(grupo.correas) / Decimal(grupo.correas_por_piel)
        ahorro = taller - plan
        precio = precios.get(grupo.color)
        resultado.append(
            AhorroCuero(
                grupo.ancho_cm,
                grupo.color,
                grupo.correas,
                referencia,
                Decimal(grupo.correas_por_piel),
                taller,
                plan,
                ahorro,
                ahorro * 100 / taller,
                precio,
                (ahorro * precio).quantize(Decimal(1)) if precio is not None else None,
            )
        )
    return resultado


def dibujo_piel(grupo, columnas, dimensiones) -> DibujoPiel | None:  # type: ignore[no-untyped-def]
    """Primera piel del grupo: qué tiras van en cada columna y cuánto largo sobra."""
    if not dimensiones:
        return None
    largo = int(dimensiones["largo_piel_cm"])
    ancho = int(dimensiones["ancho_piel_cm"])
    capacidad = int(dimensiones.get(f"columnas_{grupo.ancho_cm}", 0) or 0)
    if capacidad <= 0:
        return None
    franjas: list[FranjaPiel] = []
    for columna in columnas:
        for _ in range(columna.cantidad):
            if len(franjas) == capacidad:
                break
            fin = columna.largo_a_cm + (columna.largo_b_cm or 0)
            franjas.append(
                FranjaPiel(
                    len(franjas) * grupo.ancho_cm, columna.largo_a_cm, columna.largo_b_cm, fin
                )
            )
    usado = sum(f.fin for f in franjas) * grupo.ancho_cm
    return DibujoPiel(
        largo,
        ancho,
        tuple(franjas),
        grupo.ancho_cm,
        Decimal(usado * 100) / (largo * ancho),
    )


@dataclass(frozen=True)
class PropuestaCorte:
    grupos: tuple[GrupoCorte, ...]
    pieles_estimadas: Decimal
    retazo_pct: Decimal


def calcular_corte(orden: OrdenTrabajo, parametros: ParametrosCorte) -> PropuestaCorte:
    lineas = (
        LineaCorte(
            lote.linea_pedido.variante.producto.ancho_cm,
            lote.linea_pedido.variante.color,
            lote.linea_pedido.variante.largo_cm,
            lote.cantidad,
        )
        for lote in orden.lotes.select_related("linea_pedido__variante__producto")
    )
    try:
        grupos = sugerir_corte(lineas, parametros)
    except ValueError as error:
        raise ValidationError(str(error)) from error
    superficie = (
        sum(g.pieles_base for g in grupos) * parametros.largo_piel_cm * parametros.ancho_piel_cm
    )
    sobrante = superficie - sum(g.area_usada for g in grupos)
    return PropuestaCorte(
        grupos,
        sum((g.pieles_estimadas for g in grupos), Decimal(0)),
        Decimal(sobrante * 100) / superficie,
    )


@transaction.atomic
def publicar_corte(
    *, usuario: Usuario, numero: int, parametros: ParametrosCorte, clave: UUID
) -> PlanCorte:
    if not usuario.has_perm("produccion.generar_orden"):
        raise PermissionDenied
    orden = OrdenTrabajo.objects.select_for_update().get(numero=numero)
    configuracion = asdict(parametros)
    configuracion["holgura_pct"] = str(parametros.holgura_pct)
    existente = PlanCorte.objects.filter(clave_operacion=clave).first()
    if existente is not None:
        if existente.orden_id != orden.pk or existente.parametros != configuracion:
            raise ValidationError("La clave ya corresponde a otro plan de corte.")
        return existente
    propuesta = calcular_corte(orden, parametros)
    plan, creado = PlanCorte.objects.get_or_create(
        clave_operacion=clave,
        defaults={
            "orden": orden,
            "parametros": configuracion,
            "pieles_estimadas": propuesta.pieles_estimadas,
            "retazo_pct": propuesta.retazo_pct,
            "publicado_por": usuario,
        },
    )
    if not creado:
        raise ValidationError("La clave ya corresponde a otro plan de corte.")
    for grupo in propuesta.grupos:
        guardado = GrupoPlanCorte.objects.create(
            plan=plan,
            ancho_cm=grupo.ancho_cm,
            color=grupo.color,
            correas=grupo.correas,
            pieles_base=grupo.pieles_base,
            pieles_estimadas=grupo.pieles_estimadas,
            correas_por_piel=grupo.correas_por_piel,
            retazo_pct=grupo.retazo_pct,
        )
        ColumnaCorte.objects.bulk_create(
            ColumnaCorte(
                grupo=guardado,
                largo_a_cm=c.largo_a_cm,
                largo_b_cm=c.largo_b_cm,
                cantidad=c.cantidad,
            )
            for c in grupo.columnas
        )
    registrar(usuario, "publicar_plan_corte", plan, f"Orden de trabajo {numero}.")
    return plan
