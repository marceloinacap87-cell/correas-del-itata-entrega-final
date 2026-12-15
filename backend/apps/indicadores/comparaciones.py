"""Arma una serie reproducible a partir de doce meses de demanda histórica."""

import json
from dataclasses import asdict
from datetime import date, timedelta
from decimal import Decimal
from uuid import UUID

from django.core.exceptions import PermissionDenied, ValidationError
from django.core.serializers.json import DjangoJSONEncoder
from django.db import transaction
from django.utils import timezone

from apps.catalogo.models import Color, Material, Variante
from apps.catalogo.services import recetas_activas
from apps.compras.models import DemandaHistorica, MezclaColores, ProveedorMaterial
from apps.compras.proyecciones import MEZCLA_CASO, MEZCLA_LARGOS
from apps.cuentas.models import Rol, Usuario
from apps.cuentas.services import registrar
from apps.planificacion.models import ParametrosPlanificacion
from apps.planificacion.services import (
    calendario_desde,
    parametros_vigentes,
    tiempos_completos,
    tiempos_vigentes,
)
from motores.capacidad import SinCapacidadError
from motores.comparacion import Encargo, Insumo, comparar, resumen
from motores.materiales import necesidades
from motores.promesa import ConfiguracionPromesa

from .models import ComparacionAnual

PLAZOS_CLIENTE = (15, 15, 15, 10, 15, 10, 20, 25, 15, 15)  # Tabla B.1


def _repartir(total: int, pesos: list[int]) -> list[int]:
    divisor = sum(pesos)
    partes = [divmod(total * peso, divisor) for peso in pesos]
    cantidades = [entero for entero, _ in partes]
    resto = total - sum(cantidades)
    for indice in sorted(range(len(partes)), key=lambda i: -partes[i][1])[:resto]:
        cantidades[indice] += 1
    return cantidades


def _consumos(colores: dict[str, int]) -> dict[str, dict[str, Decimal]]:
    variantes = {
        (producto, color, largo): pk
        for producto, color, largo, pk in Variante.objects.filter(
            activa=True, producto__activo=True, producto__codigo__in=MEZCLA_CASO
        ).values_list("producto__codigo", "color", "largo_cm", "pk")
    }
    recetas = recetas_activas(variantes.values())
    resultados = {}
    for producto in MEZCLA_CASO:
        lineas = []
        for color, peso in colores.items():
            for largo, porcentaje in MEZCLA_LARGOS.items():
                if not peso:
                    continue
                pk = variantes.get((producto, color, largo))
                if pk is None:
                    raise ValidationError(f"Falta una variante de {producto}, {color}, {largo} cm.")
                lineas.append((pk, Decimal(peso * porcentaje) / 10_000))
        consumo, sin_lista = necesidades(lineas, recetas)
        if sin_lista:
            raise ValidationError(f"Faltan listas de materiales para {producto}.")
        resultados[producto] = consumo
    return resultados


def _insumos(codigos: set[str]) -> dict[str, Insumo]:
    ofertas: dict[int, ProveedorMaterial] = {}
    for oferta in (
        ProveedorMaterial.objects.filter(material__codigo__in=codigos)
        .select_related("proveedor")
        .order_by("es_respaldo", "precio_neto", "pk")
    ):
        ofertas.setdefault(oferta.material_id, oferta)
    resultado = {}
    for material in Material.objects.filter(codigo__in=codigos):
        preferida = ofertas.get(material.pk)
        resultado[material.codigo] = Insumo(
            material.disponible,
            preferida.proveedor.nombre if preferida else "",
            preferida.plazo_dias if preferida else 0,
            preferida.plazo_peak_dias if preferida else 0,
            preferida.lote_minimo if preferida else Decimal(0),
            preferida.precio_neto if preferida else Decimal(0),
            material.tope_mensual,
        )
    if codigos != resultado.keys():
        raise ValidationError("Faltan materiales de las recetas.")
    return resultado


def _serie(
    demanda: list[tuple[date, int]], consumos: dict[str, dict[str, Decimal]]
) -> list[Encargo]:
    serie: list[Encargo] = []
    for mes, total in demanda:
        cantidades = _repartir(total, list(MEZCLA_CASO.values()))
        for producto, cantidad in zip(MEZCLA_CASO, cantidades, strict=True):
            for semana, parcial in enumerate(_repartir(cantidad, [1, 1, 1, 1])):
                if not parcial:
                    continue
                ingreso = mes + timedelta(days=7 * semana)
                plazo = PLAZOS_CLIENTE[len(serie) % len(PLAZOS_CLIENTE)]
                serie.append(
                    Encargo(
                        len(serie) + 1,
                        ingreso,
                        ingreso + timedelta(days=plazo),
                        producto,
                        parcial,
                        {codigo: parcial * uso for codigo, uso in consumos[producto].items()},
                    )
                )
    return serie


@transaction.atomic
def ejecutar(usuario: Usuario, ano: int, retraso: int, clave: UUID) -> ComparacionAnual:
    """Compara un año con y sin sistema a partir de su demanda de referencia.

    Fuente: DemandaHistorica (referencia mensual del caso, tabla B.1). El modelo BI no tiene
    esa métrica (sus hechos son pedidos y despachos registrados), así que no se lee de él
    (CA-101.6); la comparación tampoco recalcula ventas desde transacciones.
    """
    if not usuario.is_active or usuario.rol != Rol.DUENO:
        raise PermissionDenied
    existente = ComparacionAnual.objects.filter(clave=clave, creada_por=usuario).first()
    if existente:
        return existente
    demanda = list(
        DemandaHistorica.objects.filter(periodo__year=ano).values_list("periodo", "correas")
    )
    if len(demanda) != 12 or not sum(cantidad for _, cantidad in demanda):
        raise ValidationError("Selecciona un año con doce meses cargados y demanda positiva.")
    if not 0 <= retraso <= 30:
        raise ValidationError("El atraso simulado debe estar entre 0 y 30 días.")
    mezcla = MezclaColores.objects.filter(pk=1).first()
    colores: dict[str, int] = {
        Color.NEGRO: mezcla.negro if mezcla else 40,
        Color.CAFE: mezcla.cafe if mezcla else 40,
        Color.MIEL: mezcla.miel if mezcla else 20,
    }
    consumos = _consumos(colores)
    insumos = _insumos({codigo for cantidades in consumos.values() for codigo in cantidades})
    serie = _serie(demanda, consumos)
    tiempos = tiempos_vigentes(timezone.localdate())
    if not tiempos_completos(tiempos, MEZCLA_CASO):
        raise ValidationError("Configura los tiempos estándar de todos los productos del caso.")
    fila = ParametrosPlanificacion.vigentes()
    parametros = parametros_vigentes(fila)
    calendario = calendario_desde(date(ano, 1, 1))
    fragua = insumos.get("HEB-FRA")
    configuracion = ConfiguracionPromesa(
        fila.inicio_jornada,
        fila.lote_max,
        fila.secado_horas,
        fila.corte_secado,
        int(fragua.tope) if fragua and fragua.tope is not None else 200,
    )
    try:
        mediciones = comparar(
            serie,
            insumos,
            tiempos,
            parametros,
            calendario,
            configuracion,
            retraso_proveedor=retraso,
        )
    except (SinCapacidadError, ValueError) as error:
        raise ValidationError(str(error)) from error
    captura = {
        "demanda": demanda,
        "mezcla_colores": colores,
        "retraso_proveedor": retraso,
        "pedidos": [asdict(pedido) for pedido in serie],
        "insumos": {codigo: asdict(insumo) for codigo, insumo in insumos.items()},
        "tiempos": [asdict(tiempo) for tiempo in tiempos],
        "capacidad": {**asdict(parametros), "meses_peak": sorted(parametros.meses_peak)},
        "produccion": asdict(configuracion),
        "feriados": sorted(calendario.feriados),
        "excepciones": [
            [dia, recurso, minutos] for (dia, recurso), minutos in calendario.excepciones.items()
        ],
    }
    resultados = {
        nombre: {"resumen": resumen(filas), "pedidos": [asdict(fila) for fila in filas]}
        for nombre, filas in mediciones.items()
    }
    corrida, creada = ComparacionAnual.objects.get_or_create(
        clave=clave,
        defaults={
            "ano": ano,
            "creada_por": usuario,
            "parametros": json.loads(json.dumps(captura, cls=DjangoJSONEncoder)),
            "resultados": json.loads(json.dumps(resultados, cls=DjangoJSONEncoder)),
        },
    )
    if corrida.creada_por_id != usuario.pk:
        raise ValidationError("La clave ya pertenece a otra comparación.")
    if creada:
        registrar(usuario, "ejecutar_comparacion", corrida, f"Serie histórica {ano}")
    return corrida
