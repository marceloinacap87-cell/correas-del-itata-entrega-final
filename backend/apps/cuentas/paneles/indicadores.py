"""Indicadores del mes del panel del dueño y tarjeta del flujo por etapa (HU-77, HU-110)."""

from datetime import date, datetime, timedelta
from decimal import Decimal
from typing import Any

from django.db.models import Count, Q, QuerySet, Sum
from django.urls import reverse
from django.utils import timezone

from apps.catalogo.services import pesos
from apps.compras.models import RecepcionCompra
from apps.comun.fechas import limites_dias
from apps.facturacion.models import DocumentoTributario, EstadoDocumento, TipoDocumento
from apps.indicadores.consultas import entregados_del_mes, otif
from apps.indicadores.umbrales import porcentaje, umbral
from apps.produccion.models import Defecto
from apps.ventas.models import Pedido
from motores.proyeccion import desplazar_mes

from .base import MAX_FILAS, Fila, Tarjeta, _plural, _puede, _tarea


def _indicador(
    clave: str,
    titulo: str,
    valor: str,
    enlace: str,
    texto_enlace: str,
    *,
    estado: str,
    texto_estado: str,
    detalle: str = "",
    numero: int = 0,
    tendencia: str = "",
) -> Tarjeta:
    return Tarjeta(
        clave=clave,
        titulo=titulo,
        numero=numero,
        enlace=enlace,
        texto_enlace=texto_enlace,
        detalle=detalle,
        valor=valor,
        estado=estado,
        texto_estado=texto_estado,
        indicador=True,
        tendencia=tendencia,
    )


ESTADO_UMBRAL = {"Normal": "ok", "En alerta": "alerta", "Crítico": "peligro", "Sin datos": "neutro"}


def otif_del_mes(inicio: date, fin: date) -> tuple[int, int]:
    """Pedidos a tiempo y completos, y pedidos entregados en [inicio, fin).

    Usa la misma consulta que el tablero (apps/indicadores/consultas.py): la fecha real es la
    del último despacho entregado; sin ella cuenta la fecha comprometida.
    """
    entregados = entregados_del_mes(inicio, fin)
    return otif(entregados), len(entregados)


def _conteo_por_tramo(
    base: QuerySet[Any],
    campo: str,
    actual: tuple[datetime, datetime],
    previo: tuple[datetime, datetime],
    *,
    contar: str = "pk",
    distinto: bool = False,
) -> tuple[int, int]:
    """Registros de `base` con `campo` en el tramo actual y en el previo, en una consulta.

    Los tramos son rangos aware [inicio, fin) de `limites_dias`; el previo termina antes de
    que empiece el actual, así que la consulta se acota a ambos con un solo rango indexable.
    """

    def tramo(limites: tuple[datetime, datetime]) -> Q:
        return Q(**{f"{campo}__gte": limites[0], f"{campo}__lt": limites[1]})

    conteo = base.filter(**{f"{campo}__gte": previo[0], f"{campo}__lt": actual[1]}).aggregate(
        actual=Count(contar, filter=tramo(actual), distinct=distinto),
        previo=Count(contar, filter=tramo(previo), distinct=distinto),
    )
    return conteo["actual"], conteo["previo"]


def ventas_netas(inicio: date, fin: date) -> Decimal:
    """Neto de los documentos de venta emitidos en el mes, con las notas de crédito en contra.

    Misma regla que la exportación contable (apps/facturacion/exportaciones.py).
    """
    suma = (
        DocumentoTributario.objects.filter(
            fecha_emision__gte=inicio, fecha_emision__lt=fin, estado=EstadoDocumento.EMITIDO
        )
        .exclude(tipo=TipoDocumento.GUIA)
        .aggregate(
            cargos=Sum("neto", filter=~Q(tipo=TipoDocumento.CREDITO), default=0),
            abonos=Sum("neto", filter=Q(tipo=TipoDocumento.CREDITO), default=0),
        )
    )
    return Decimal(suma["cargos"]) - Decimal(suma["abonos"])


def _tendencia(diferencia: Decimal | int, magnitud: str) -> str:
    if diferencia == 0:
        return "Sin variación frente al mes anterior"
    direccion = "Subió" if diferencia > 0 else "Bajó"
    return f"{direccion} {magnitud} frente al mes anterior"


def indicadores_del_mes(usuario: Any) -> list[Tarjeta]:
    """Avance del mes y del tramo equivalente del mes anterior, calculados con los registros."""
    if not _puede(usuario, "cuentas.ver_bitacora"):
        return []
    hoy = timezone.localdate()
    inicio = hoy.replace(day=1)
    fin = hoy + timedelta(days=1)
    anterior = desplazar_mes(inicio, -1)
    fin_anterior = min(anterior + timedelta(days=hoy.day), inicio)
    tablero = f"{reverse('tablero')}?mes={inicio:%Y-%m}"

    a_tiempo, entregados = otif_del_mes(inicio, fin)
    anterior_a_tiempo, anterior_entregados = otif_del_mes(anterior, fin_anterior)
    valor_otif = porcentaje(a_tiempo, entregados)
    otif_anterior = porcentaje(anterior_a_tiempo, anterior_entregados)
    nivel = umbral(valor_otif, 90, 75)
    tendencia_otif = "Sin base de comparación"
    if valor_otif is not None and otif_anterior is not None:
        diferencia_otif = valor_otif - otif_anterior
        tendencia_otif = _tendencia(diferencia_otif, f"{abs(diferencia_otif):.1f} puntos")

    neto = ventas_netas(inicio, fin)
    diferencia_neto = neto - ventas_netas(anterior, fin_anterior)
    tarjetas = [
        _indicador(
            "otif",
            "OTIF del mes",
            f"{valor_otif:.0f} %" if valor_otif is not None else "Sin entregas",
            tablero,
            "Ver tablero de indicadores",
            estado=ESTADO_UMBRAL[nivel],
            texto_estado=nivel,
            detalle=f"{a_tiempo} de {entregados} pedidos a tiempo y completos · meta 90 %",
            tendencia=tendencia_otif,
            numero=entregados,
        ),
        _indicador(
            "ventas",
            "Ventas netas del mes",
            pesos(neto),
            reverse("exportar_contabilidad"),
            "Exportar ventas del mes",
            estado="neutro",
            texto_estado="Sin IVA, con notas de crédito",
            tendencia=_tendencia(diferencia_neto, pesos(abs(diferencia_neto))),
        ),
    ]

    tramo_actual = limites_dias(inicio, hoy)
    tramo_previo = limites_dias(anterior, fin_anterior - timedelta(days=1))
    ingresados = _conteo_por_tramo(Pedido.objects.all(), "creado_en", tramo_actual, tramo_previo)
    recepciones = _conteo_por_tramo(
        RecepcionCompra.objects.filter(aceptada__gt=0),
        "creada_en",
        tramo_actual,
        tramo_previo,
        contar="linea__orden_id",
        distinto=True,
    )
    defectos = _conteo_por_tramo(Defecto.objects.all(), "ocurrido_en", tramo_actual, tramo_previo)
    metricas = (
        (
            "entregados",
            "Pedidos entregados",
            entregados,
            anterior_entregados,
            tablero,
            "Ver tablero",
        ),
        (
            "ingresados",
            "Pedidos ingresados",
            *ingresados,
            reverse("ventas:bandeja"),
            "Ver pedidos",
        ),
        (
            "recepciones",
            "Órdenes con recepción",
            *recepciones,
            reverse("ordenes_compra"),
            "Ver compras",
        ),
        (
            "defectos",
            "Registros de defectos",
            *defectos,
            tablero,
            "Ver tablero",
        ),
    )
    for clave, titulo, actual, previo, enlace, texto_enlace in metricas:
        tarjetas.append(
            _indicador(
                clave,
                titulo,
                str(actual),
                enlace,
                texto_enlace,
                estado="neutro",
                texto_estado="Este mes",
                numero=actual,
                tendencia=_tendencia(actual - previo, str(abs(actual - previo))),
            )
        )
    tarjetas.append(_tarjeta_flujo(usuario, indicador=True))
    return tarjetas


def _tarjeta_flujo(usuario: Any, *, indicador: bool) -> Tarjeta:
    """Tarjeta de pedidos por etapa y detenidos para el dueño y cada jefe de sección (HU-110)."""
    from apps.flujo.tablero import calcular_tablero

    etapas, lista_detenidos = calcular_tablero(usuario)
    total_en_flujo = sum(e.cantidad for e in etapas)
    total_detenidos = len(lista_detenidos)
    partes = [f"{e.etapa.label}: {e.cantidad}" for e in etapas if e.cantidad > 0]
    detalle = " · ".join(partes) if partes else "Sin pedidos activos en estas etapas"
    url = reverse("flujo:tablero")
    if indicador:
        estado = "peligro" if total_detenidos > 0 else "ok"
        texto_estado = (
            _plural(total_detenidos, "detenido", "detenidos")
            if total_detenidos > 0
            else "Flujo al día"
        )
        return _indicador(
            "flujo",
            "Pedidos por etapa",
            str(total_en_flujo),
            url,
            "Ver pedidos detenidos",
            estado=estado,
            texto_estado=texto_estado,
            detalle=detalle,
            numero=total_en_flujo,
            tendencia=(
                f"{total_detenidos} sobre el tiempo de referencia"
                if total_detenidos
                else "0 detenidos sobre el tiempo de referencia"
            ),
        )
    filas = tuple(
        Fila(
            f"Pedido N° {item.pedido.numero} · {item.etapa.label} ({item.antiguedad_horas} h)",
            item.url,
        )
        for item in lista_detenidos[:MAX_FILAS]
    )
    return _tarea(
        "flujo",
        "Flujo de la sección",
        total_en_flujo,
        url,
        "Ver pedidos por etapa y detenidos",
        detalle=detalle,
        filas=filas,
        urgente=total_detenidos > 0,
        texto_urgente=_plural(total_detenidos, "detenido", "detenidos"),
    )
