"""Adaptador HU87: los escenarios del caso son entradas válidas, con origen explícito."""

from collections import defaultdict
from datetime import date, timedelta
from decimal import ROUND_CEILING, Decimal
from typing import Any
from uuid import UUID

from django.conf import settings
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction
from django.utils import timezone

from apps.bi.consultas import entregas_mensuales
from apps.catalogo.models import Color, Material
from apps.compras.disponibilidad import calcular_disponibilidad
from apps.compras.models import DemandaHistorica, ProveedorMaterial
from apps.compras.proyecciones import MEZCLA_CASO, capacidad_excedida, materiales_por_correa
from apps.cuentas.models import Rol, Usuario
from apps.cuentas.services import registrar
from apps.ventas.models import EstadoPedido, Pedido
from motores.predictivo import VERSION, conciliar, evaluar
from motores.proyeccion import desplazar_mes
from motores.regresion_predictiva import evaluar_correccion

from .historicos import calidad, hechos, huella, mes, normalizar
from .models import EjecucionPredictiva

CERO = Decimal(0)
FIRMES = (
    EstadoPedido.APROBADO,
    EstadoPedido.CONFIRMADO,
    EstadoPedido.EN_PRODUCCION,
    EstadoPedido.PARCIALMENTE_DESPACHADO,
    EstadoPedido.DESPACHADO,
)


def exigir(usuario: Usuario) -> None:
    if not usuario.is_active or usuario.rol != Rol.DUENO:
        raise PermissionDenied


def serie_desde(fuente: str, desde: date, hasta: date) -> tuple[dict[date, Decimal], str]:
    """Serie mensual de partida del motor predictivo.

    Fuente «caso»: DemandaHistorica (referencia del caso, que el modelo BI no contiene).
    Fuente «entregas»: unidades entregadas por mes desde el modelo BI cuando una carga cubre
    el período cerrado (CA-101.6); si no, respaldo con los despachos entregados registrados.
    """
    if fuente == "caso":
        return {
            p: Decimal(q)
            for p, q in DemandaHistorica.objects.filter(
                periodo__gte=desde, periodo__lte=hasta
            ).values_list("periodo", "correas")
        }, ("Referencia mensual del caso; datos de partida")
    datos = hechos(desde, hasta)
    sinteticos = (
        set(datos["sinteticos"]) if not getattr(settings, "ES_DEMO_LOCAL", False) else set()
    )
    salida: dict[date, Decimal] = {}
    # CA-101.6: con una carga BI que cubre los meses cerrados, la serie sale de HechoDespacho
    # (apps.bi.consultas.entregas_mensuales); sin carga, respaldo con los despachos registrados.
    desde_bi = entregas_mensuales(
        desde=desde,
        hasta=desplazar_mes(hasta, 1) - timedelta(days=1),
        excluir_pedidos=sinteticos,
    )
    if desde_bi is not None:
        for periodo, unidades in desde_bi.items():
            salida[date.fromisoformat(periodo + "-01")] = Decimal(unidades)
    else:
        for f in datos["entregas"]:
            if f["despacho__pedido_id"] not in sinteticos:
                p = date.fromisoformat(mes(f["despacho__resuelto_en"]) + "-01")
                salida[p] = salida.get(p, CERO) + f["cantidad"]
    # Solo una declaración explícita de ventas completas permite conservar cero.
    for fila in calidad(datos, desde, hasta):
        if fila["areas"][0]["completo"]:
            salida.setdefault(date.fromisoformat(fila["periodo"]), CERO)
    return salida, "Entregas registradas; demo sintética" if getattr(
        settings, "ES_DEMO_LOCAL", False
    ) else "Entregas registradas; sin corrección de demanda perdida"


def plan_actual(usuario: Usuario, futuro: list[dict[str, Any]], color: str) -> dict[str, Any]:
    hoy = timezone.localdate()
    actual = hoy.replace(day=1)
    periodos = {f["periodo"] for f in futuro if f["periodo"] >= actual}
    firmes: dict[date, int] = defaultdict(int)
    sin_fecha = 0
    for p in Pedido.objects.filter(estado__in=FIRMES).prefetch_related("lineas"):
        cantidad = sum(
            max(0, linea.cantidad - linea.cantidad_entregada) for linea in p.lineas.all()
        )
        fecha = p.fecha_comprometida or p.fecha_solicitada
        if fecha:
            firmes[max(fecha.replace(day=1), actual)] += cantidad
        else:
            sin_fecha += cantidad
    entregado = 0
    for f in hechos(actual, actual)["entregas"]:
        entregado += f["cantidad"]
    filas = []
    for f in futuro:
        p = f["periodo"]
        if p not in periodos:
            continue
        cumplido = entregado if p == actual else 0
        adicional, total = conciliar(f["escenario"], cumplido, firmes[p])
        candidato = f.get("escenario_ridge", f["escenario"])
        adicional_ridge, total_ridge = conciliar(candidato, cumplido, firmes[p])
        filas.append(
            {
                "periodo": p,
                "prevision": f["escenario"],
                "entregado": cumplido,
                "firme": firmes[p],
                "adicional": adicional,
                "total": total,
                "adicional_ridge": adicional_ridge,
                "total_ridge": total_ridge,
            }
        )
    avisos = [
        "Fotografía operativa actual; no reconstruye pedidos ni inventario de un corte pasado.",
        "Capacidad agregada teórica con mezcla del caso; no descuenta trabajo ya ejecutado "
        "ni garantiza fechas, cupo de fragua o programación detallada.",
        "La demanda adicional supone mezcla de productos y largos del caso, "
        f"toda en color {color}.",
        "Cantidades de compra orientativas del horizonte; las recepciones pendientes no son stock. "
        "Plazos, crédito, bodega y topes se revalidan en HU82; no se aprueba ninguna compra.",
    ]
    if sin_fecha:
        avisos.append(f"Hay {sin_fecha} unidades firmes sin fecha; no se repartieron entre meses.")
    fuera = sum(q for p, q in firmes.items() if p not in periodos) + sin_fecha
    if fuera:
        avisos.append(f"{fuera} unidades firmes quedan fuera de los meses de este escenario.")
    if not filas:
        return {
            "plan": [],
            "materiales": [],
            "avisos_plan": avisos
            + ["El horizonte ya pasó: no se combina con la operación actual."],
            "foto_operativa": {},
        }
    disponibilidad = calcular_disponibilidad(usuario=usuario)
    avisos.extend(disponibilidad["errores"])
    por_codigo = {m["codigo"]: m for m in disponibilidad["materiales"]}
    materiales = []
    try:
        factores = materiales_por_correa(MEZCLA_CASO, color)
    except ValueError as error:
        factores = {}
        avisos.append(str(error))
    extra = sum((f["adicional"] for f in filas), CERO)
    extra_ridge = sum((f["adicional_ridge"] for f in filas), CERO)
    ofertas: dict[int, ProveedorMaterial] = {}
    for condicion in ProveedorMaterial.objects.select_related("proveedor").order_by(
        "material_id", "es_respaldo", "precio_neto", "pk"
    ):
        ofertas.setdefault(condicion.material_id, condicion)
    for m in Material.objects.order_by("codigo"):
        base = por_codigo.get(m.codigo, {})
        adicional = (extra * factores.get(m.codigo, CERO)).quantize(
            Decimal("0.01"), rounding=ROUND_CEILING
        )
        necesario = Decimal(base.get("necesidad", "0"))
        disponible = Decimal(base.get("disponible", str(m.stock_fisico - m.stock_reservado)))
        compras = Decimal(base.get("compras_pendientes", "0"))
        neto = max(CERO, necesario + adicional - disponible - compras)
        adicional_ridge = (extra_ridge * factores.get(m.codigo, CERO)).quantize(
            Decimal("0.01"), rounding=ROUND_CEILING
        )
        neto_ridge = max(CERO, necesario + adicional_ridge - disponible - compras)
        if not (necesario or adicional or neto or adicional_ridge or neto_ridge):
            continue
        oferta = ofertas.get(m.pk)
        sugerida = (
            (neto / oferta.lote_minimo).to_integral_value(rounding=ROUND_CEILING)
            * (oferta.lote_minimo)
            if oferta
            else None
        )
        sugerida_ridge = (
            (neto_ridge / oferta.lote_minimo).to_integral_value(rounding=ROUND_CEILING)
            * oferta.lote_minimo
            if oferta
            else None
        )
        materiales.append(
            {
                "codigo": m.codigo,
                "unidad": m.get_unidad_display(),
                "disponible": disponible,
                "operacion_actual": necesario,
                "adicional_previsto": adicional,
                "compras_pendientes": compras,
                "neto": neto,
                "neto_ridge": neto_ridge,
                "sugerida_ridge": sugerida_ridge,
                "sugerida": sugerida,
                "proveedor": oferta.proveedor.nombre if oferta else "Sin oferta",
                "costo": sugerida * oferta.precio_neto
                if oferta is not None and sugerida is not None
                else None,
                "lote": oferta.lote_minimo if oferta else None,
                "llegada_orientativa": hoy + timedelta(days=oferta.plazo_dias) if oferta else None,
            }
        )
    try:
        capacidad = capacidad_excedida({f["periodo"]: f["total"] for f in filas}, MEZCLA_CASO)
        capacidad_ridge = capacidad_excedida(
            {f["periodo"]: f["total_ridge"] for f in filas}, MEZCLA_CASO
        )
    except ValueError:
        capacidad = capacidad_ridge = None
    for f in filas:
        f["capacidad_excedida"] = capacidad.get(f["periodo"]) if capacidad is not None else None
        f["capacidad_ridge"] = capacidad_ridge.get(f["periodo"]) if capacidad_ridge else None
    return {
        "plan": filas,
        "materiales": materiales,
        "avisos_plan": avisos,
        "foto_operativa": {
            "fecha": hoy,
            "huella_hu82": huella(disponibilidad),
            "sin_fecha": sin_fecha,
            "fuera_horizonte": fuera,
        },
    }


@transaction.atomic
def ejecutar(
    *,
    usuario: Usuario,
    desde: date,
    hasta: date,
    horizonte: int,
    fuente: str,
    alfa: Decimal,
    color: str,
    ajuste: Decimal,
    mes_evento: date | None,
    motivo: str,
    clave: UUID,
) -> EjecucionPredictiva:
    exigir(usuario)
    # Serializa claves por dueño; la unicidad es también una restricción de la base.
    Usuario.objects.select_for_update().get(pk=usuario.pk)
    parametros = normalizar(
        {
            "desde": desde,
            "hasta": hasta,
            "horizonte": horizonte,
            "fuente": fuente,
            "alfa": alfa,
            "color": color,
            "ajuste": ajuste,
            "mes_evento": mes_evento,
            "motivo": motivo.strip(),
        }
    )
    anterior = EjecucionPredictiva.objects.filter(clave=clave).first()
    if anterior:
        if anterior.parametros != parametros or anterior.usuario_id != usuario.pk:
            raise ValidationError("La clave ya se usó con otros parámetros o usuario.")
        return anterior
    if (
        desde.day != 1
        or hasta.day != 1
        or desde > hasta
        or hasta >= timezone.localdate().replace(day=1)
        or fuente not in ("caso", "entregas")
        or color not in Color.values
        or not ajuste.is_finite()
        or not -100 <= ajuste <= 200
        or len(motivo) > 200
    ):
        raise ValidationError("Revisa fuente, meses cerrados, color y ajuste del escenario.")
    if ajuste and (
        not motivo.strip()
        or mes_evento is None
        or mes_evento.day != 1
        or not hasta < mes_evento <= desplazar_mes(hasta, horizonte)
    ):
        raise ValidationError("El ajuste requiere mes futuro del horizonte y motivo.")
    datos, origen = serie_desde(fuente, desde, hasta)
    esperados = (hasta.year - desde.year) * 12 + hasta.month - desde.month + 1
    if len(datos) != esperados:
        raise ValidationError("Faltan meses; no se completan con ceros inferidos.")
    try:
        resultado = evaluar(datos, horizonte=horizonte, alfa=alfa)
    except ValueError as error:
        raise ValidationError(str(error)) from error
    futuro = resultado["pronostico"]
    correccion = evaluar_correccion(datos, horizonte, alfa, futuro[0]["cantidad"])
    resultado["regresion"] = correccion
    for f in futuro:
        factor = 1 + ajuste / 100 if f["periodo"] == mes_evento else 1
        f["escenario"] = f["cantidad"] * factor
        if f["periodo"] == correccion["periodo"] and correccion["cantidad"] is not None:
            f["corregido"] = correccion["cantidad"]
            f["escenario_ridge"] = f["corregido"] * factor
    resultado.update(plan_actual(usuario, futuro, color))
    resultado["origen"] = origen
    entrada = normalizar(
        {
            "serie": [{"periodo": p, "cantidad": q} for p, q in sorted(datos.items())],
            "origen": origen,
            "foto_operativa": resultado.pop("foto_operativa"),
        }
    )
    corrida = EjecucionPredictiva.objects.create(
        clave=clave,
        usuario=usuario,
        parametros=parametros,
        entrada=entrada,
        resultado=normalizar(resultado),
        huella=huella(entrada),
        version=f"{VERSION}+ridge-1",
    )
    registrar(
        usuario, "ejecutar_motor_predictivo", corrida, "Comparación y escenario sin aplicar cambios"
    )
    return corrida
