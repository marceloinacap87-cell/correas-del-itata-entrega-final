"""Indicadores de operación y evidencia de costos por pedido."""

from collections import defaultdict
from datetime import date, datetime, timedelta
from decimal import Decimal

from django import forms
from django.contrib.auth.decorators import login_required, permission_required
from django.db import transaction
from django.db.models import OuterRef, Q, Subquery, Sum
from django.http import HttpRequest, HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_http_methods, require_safe

from apps.bi.consultas import unidades_entregadas
from apps.catalogo.services import pesos
from apps.compras.models import AlertaAbastecimiento, DemandaHistorica, RecepcionCompra
from apps.comun.fechas import limites_dias
from apps.cuentas.models import Bitacora, Usuario
from apps.cuentas.services import registrar
from apps.facturacion.models import DocumentoTributario, EstadoDocumento, TipoDocumento
from apps.inventario.models import ConteoFisico, MovimientoInventario, Reserva, TipoMovimiento
from apps.inventario.reservas import referencia_consumo_diferido
from apps.planificacion.models import Estacion
from apps.planificacion.services import _recurso, calendario_desde, parametros_vigentes
from apps.produccion.models import Defecto, Lote, RegistroAvance, TipoAvance
from apps.produccion.tiempos_reales import Tanda, minutos_observados, tandas
from apps.ventas.models import EstadoDespacho, EstadoPedido, LineaDespacho, Pedido, ReclamoEntrega
from motores.capacidad import jornada_del_recurso
from motores.proyeccion import desplazar_mes, proyectar_demanda

from .consultas import entregados_del_mes, otif
from .models import TarifaLaboral
from .umbrales import porcentaje as _porcentaje
from .umbrales import umbral as _umbral

PREFIJO_CORTE = "Avance de corte "
PREFIJO_DIFERIDO = "Consumo diferido · reserva "


def _numero_tras(prefijo: str, referencia: str) -> int | None:
    """pk que sigue al prefijo en una referencia de movimiento, o None si no calza."""
    resto = referencia.removeprefix(prefijo)
    if resto == referencia:
        return None
    digitos = resto.split(" ", 1)[0]
    return int(digitos) if digitos.isdigit() else None


def consumo_de_cortes(cortes: list[tuple[int, int, int]]) -> tuple[set[int], Decimal]:
    """Cortes (pk, correas, pedido) con consumo de cuero y el cuero total que consumieron.

    Suma el consumo de la reserva ("Avance de corte N"), el del stock libre ("Avance de
    corte N (stock libre)") y el consumo diferido de lo cortado sin existencia, que se liga
    a la reserva y por ella al pedido: se asigna a los cortes del pedido en el período.
    """
    por_pk = {pk: pedido for pk, _, pedido in cortes}
    con_consumo: set[int] = set()
    consumo = Decimal(0)
    referencias = [
        referencia
        for pk in por_pk
        for referencia in (f"{PREFIJO_CORTE}{pk}", f"{PREFIJO_CORTE}{pk} (stock libre)")
    ]
    for referencia, cantidad in MovimientoInventario.objects.filter(
        tipo=TipoMovimiento.CONSUMO, material__unidad="piel", referencia__in=referencias
    ).values_list("referencia", "cantidad"):
        pk = _numero_tras(PREFIJO_CORTE, referencia)
        if pk in por_pk:
            con_consumo.add(pk)
            consumo -= cantidad
    pedidos = set(por_pk.values())
    reservas = dict(Reserva.objects.filter(pedido_id__in=pedidos).values_list("pk", "pedido_id"))
    con_diferido: set[int] = set()
    for referencia, cantidad in MovimientoInventario.objects.filter(
        tipo=TipoMovimiento.CONSUMO,
        material__unidad="piel",
        referencia__startswith=PREFIJO_DIFERIDO,
    ).values_list("referencia", "cantidad"):
        reserva = _numero_tras(PREFIJO_DIFERIDO, referencia)
        if reserva in reservas:
            con_diferido.add(reservas[reserva])
            consumo -= cantidad
    con_consumo |= {pk for pk, pedido in por_pk.items() if pedido in con_diferido}
    return con_consumo, consumo


def correas_entregadas_del_mes(inicio: date, fin: date) -> tuple[int, str]:
    """Correas entregadas en [inicio, fin) para el indicador de devoluciones (CA-101.6).

    Fuente: el modelo BI (HechoDespacho, vía apps.bi.consultas.unidades_entregadas) cuando una
    carga completada cubre el mes ya cerrado. Respaldo: la suma de las líneas de despachos
    entregados, para el mes en curso o si el BI aún no tiene carga, y así no quedar en blanco.
    """
    desde_bi = unidades_entregadas(desde=inicio, hasta=fin - timedelta(days=1))
    if desde_bi is not None:
        return desde_bi, "Modelo BI"
    desde, hasta = limites_dias(inicio, fin - timedelta(days=1))
    suma = LineaDespacho.objects.filter(
        despacho__estado=EstadoDespacho.ENTREGADO,
        despacho__resuelto_en__gte=desde,
        despacho__resuelto_en__lt=hasta,
    ).aggregate(suma=Sum("cantidad", default=0))["suma"]
    return suma, "Registros de despacho"


def _promedio(valores: list[Decimal]) -> Decimal | None:
    return round(sum(valores, Decimal(0)) / len(valores), 2) if valores else None


def _minutos(hito: datetime, inicio: datetime) -> Decimal:
    return Decimal(str((hito - inicio).total_seconds())) / 60


@login_required
@permission_required("cuentas.ver_bitacora", raise_exception=True)
@require_safe
def tablero(request: HttpRequest) -> HttpResponse:
    hoy = timezone.localdate()
    try:
        inicio = date.fromisoformat(request.GET.get("mes", hoy.strftime("%Y-%m")) + "-01")
        if not 2000 <= inicio.year <= 2099:
            raise ValueError
    except ValueError:
        inicio = hoy.replace(day=1)
    fin = desplazar_mes(inicio, 1)
    desde, hasta = limites_dias(inicio, fin - timedelta(days=1))
    entregados = entregados_del_mes(inicio, fin)
    fechas = [
        Decimal(abs((timezone.localdate(pedido.fecha_real) - pedido.fecha_comprometida).days))
        for pedido in entregados
        if pedido.fecha_real is not None and pedido.fecha_comprometida is not None
    ]
    cohorte = {
        p.pk: p.creado_en for p in Pedido.objects.filter(creado_en__gte=desde, creado_en__lt=hasta)
    }
    hitos: dict[int, dict[str, list]] = defaultdict(lambda: defaultdict(list))
    for pk, accion, fecha in Bitacora.objects.filter(
        entidad="ventas.pedido",
        entidad_id__in=cohorte,
        accion__in=(
            "evaluar_pedido",
            "aprobar_pedido",
            "autorizar_pago_webpay",
            "cancelar_pedido",
            "cerrar_propuesta",
        ),
    ).values_list("entidad_id", "accion", "creado_en"):
        if fecha >= cohorte[pk]:
            hitos[pk]["primero"].append(fecha)
            if accion == "aprobar_pedido":
                hitos[pk]["aprobar"].append(fecha)
    respuestas = [
        _minutos(min(filas["primero"]), cohorte[pk]) / 60
        for pk, filas in hitos.items()
        if filas["primero"]
    ]
    confirmaciones = [
        _minutos(min(filas["aprobar"]), cohorte[pk]) / 60
        for pk, filas in hitos.items()
        if filas["aprobar"]
    ]
    conteos = list(ConteoFisico.objects.filter(creado_en__gte=desde, creado_en__lt=hasta))
    alertas = AlertaAbastecimiento.objects.filter(
        creada_en__gte=desde, creada_en__lt=hasta, fecha_quiebre__isnull=False
    ).count()
    devueltas = ReclamoEntrega.objects.filter(
        tipo=ReclamoEntrega.Tipo.DEVOLUCION,
        resultado=ReclamoEntrega.Resultado.ACEPTADO,
        resuelto_en__gte=desde,
        resuelto_en__lt=hasta,
    ).aggregate(suma=Sum("cantidad", default=0))["suma"]
    correas_entregadas, fuente_entregas = correas_entregadas_del_mes(inicio, fin)
    lotes = Lote.objects.filter(orden__creada_en__gte=desde, orden__creada_en__lt=hasta)
    lotes_trazados = (
        lotes.filter(
            avances__isnull=False, lineadespacho__despacho__estado=EstadoDespacho.ENTREGADO
        )
        .distinct()
        .count()
    )
    valor_otif = _porcentaje(otif(entregados), len(entregados))
    exactitud = _porcentaje(sum(not c.diferencia for c in conteos), len(conteos))
    tiempo_confirmacion = _promedio(confirmaciones)
    error_fecha = _promedio(fechas)
    sin_fecha = _porcentaje(len(entregados) - len(fechas), len(entregados))
    filas = [
        ("OTIF (%)", "65", "90", valor_otif, _umbral(valor_otif, 90, 75), sin_fecha),
        (
            "Primera respuesta (h)",
            "—",
            "—",
            _promedio(respuestas),
            "Seguimiento",
            _porcentaje(len(cohorte) - len(respuestas), len(cohorte)),
        ),
        (
            "Confirmación con fecha (h)",
            "32",
            "3,3",
            tiempo_confirmacion,
            _umbral(tiempo_confirmacion, Decimal("3.3"), 8, aumenta=False),
            _porcentaje(len(cohorte) - len(confirmaciones), len(cohorte)),
        ),
        (
            "Error de fecha (días)",
            "6,5",
            "2",
            error_fecha,
            _umbral(error_fecha, 2, 4, aumenta=False),
            sin_fecha,
        ),
        (
            "Fechas acertadas (%)",
            "—",
            "—",
            _porcentaje(sum(d <= 1 for d in fechas), len(fechas)),
            "Seguimiento",
            sin_fecha,
        ),
        (
            "Exactitud de inventario (%)",
            "70",
            "95",
            exactitud,
            _umbral(exactitud, 95, 85),
            0 if conteos else None,
        ),
        ("Alertas de quiebre", "—", "—", alertas, "Alertas registradas", None),
        (
            "Devoluciones registradas / entregadas (%)",
            "—",
            "—",
            _porcentaje(devueltas, correas_entregadas),
            "Seguimiento",
            None,
        ),
        (
            "Trazabilidad integral (%)",
            "—",
            "—",
            _porcentaje(lotes_trazados, lotes.count()),
            "Seguimiento",
            None,
        ),
    ]
    avances = RegistroAvance.objects.filter(ocurrido_en__gte=desde, ocurrido_en__lt=hasta)
    defectos = Defecto.objects.filter(ocurrido_en__gte=desde, ocurrido_en__lt=hasta)
    medidas = minutos_observados(tandas(avances, defectos))
    historial = dict(
        DemandaHistorica.objects.filter(periodo__lt=fin).values_list("periodo", "correas")
    )
    try:
        mape = proyectar_demanda(historial).mape
    except ValueError:
        mape = None
    filas.append(
        (
            "Error de proyección (MAPE %)",
            "—",
            "—",
            round(mape, 2) if mape is not None else None,
            "Histórico",
            None,
        )
    )
    cortes = list(
        avances.filter(
            tipo=TipoAvance.TERMINO, lote__linea_pedido__variante__producto__ancho_cm=4
        ).values_list("pk", "cantidad", "lote__orden__pedido_id")
    )
    con_consumo, consumo = consumo_de_cortes(cortes)
    rendimiento = (
        round(sum(cantidad for pk, cantidad, _ in cortes if pk in con_consumo) / consumo, 2)
        if consumo > 0
        else None
    )
    filas.append(
        (
            "Correas de 4 cm por piel en corte",
            "27,2",
            "28,6",
            rendimiento,
            _umbral(rendimiento, Decimal("28.6"), Decimal("27.5")),
            _porcentaje(len(cortes) - len(con_consumo), len(cortes)),
        )
    )
    parametros = parametros_vigentes()
    calendario = calendario_desde(inicio)
    dias_periodo = [
        inicio + timedelta(days=i) for i in range((min(fin, hoy + timedelta(days=1)) - inicio).days)
    ]
    utilizacion = []
    for estacion in Estacion.objects.filter(activa=True).select_related("responsable"):
        recurso = _recurso(estacion)
        jornada = sum(
            jornada_del_recurso(dia, recurso, parametros, calendario) for dia in dias_periodo
        )
        observados = medidas.get(estacion.pk)
        utilizacion.append(
            (
                estacion.nombre,
                round(observados, 2) if observados is not None else None,
                jornada,
                round(observados * 100 / jornada, 2)
                if observados is not None and jornada
                else None,
            )
        )
    return render(
        request,
        "indicadores/tablero.html",
        {
            "mes": inicio.strftime("%Y-%m"),
            "filas": filas,
            "utilizacion": utilizacion,
            "fuente_entregas": fuente_entregas,
            "url_bi": f"{reverse('bi:panel')}?area=general&desde={inicio:%Y-%m-%d}"
            f"&hasta={fin - timedelta(days=1):%Y-%m-%d}",
        },
    )


@login_required
@permission_required("indicadores.ver_costo_real", raise_exception=True)
@require_safe
def costo_real(request: HttpRequest, numero: int) -> HttpResponse:
    pedido = get_object_or_404(Pedido.objects.for_user(request.user), numero=numero)
    avances = RegistroAvance.objects.filter(lote__orden__pedido=pedido)
    defectos = Defecto.objects.filter(lote__orden__pedido=pedido)
    referencias = [
        referencia
        for pk in avances.filter(tipo=TipoAvance.TERMINO).values_list("pk", flat=True)
        for referencia in (f"Avance de corte {pk}", f"Avance de corte {pk} (stock libre)")
    ]
    # El consumo diferido de lo cortado sin existencia se liga al pedido por su reserva.
    diferidos = Q()
    for reserva_id in Reserva.objects.filter(pedido=pedido).values_list("pk", flat=True):
        diferidos |= Q(referencia__startswith=referencia_consumo_diferido(reserva_id))
    recepcion = (
        RecepcionCompra.objects.filter(
            linea__material_id=OuterRef("material_id"),
            aceptada__gt=0,
            creada_en__lte=OuterRef("aplicado_en"),
        )
        .order_by("-creada_en", "-pk")
        .values("linea__precio_neto")[:1]
    )
    movimientos = (
        MovimientoInventario.objects.filter(
            Q(tipo=TipoMovimiento.CONSUMO, referencia__in=referencias)
            | (Q(tipo=TipoMovimiento.CONSUMO) & diferidos if diferidos else Q(pk__in=[]))
            | Q(pk__in=defectos.exclude(movimiento__isnull=True).values("movimiento_id")),
            aplicado_en__isnull=False,
        )
        .annotate(costo_unitario=Subquery(recepcion))
        .select_related("material")
        .order_by("aplicado_en", "pk")
    )
    total = Decimal(0)
    sin_precio = 0
    filas = []
    for mov in movimientos:
        cantidad = -mov.cantidad
        costo = cantidad * mov.costo_unitario if mov.costo_unitario is not None else None
        if costo is None:
            sin_precio += 1
        else:
            total += costo
        filas.append(
            (
                mov.material,
                mov.get_tipo_display(),
                cantidad,
                pesos(costo) if costo is not None else "Sin costo histórico",
                mov.referencia,
            )
        )
    por_dia: dict[date, list[Tanda]] = defaultdict(list)
    for tanda in tandas(avances, defectos):
        por_dia[timezone.localdate(tanda.inicio)].append(tanda)
    tarifas = list(TarifaLaboral.objects.all())
    horas = mano_obra = sin_tarifa = Decimal(0)
    for dia, medidas in por_dia.items():
        horas_dia = sum(minutos_observados(medidas, por_persona=True).values(), Decimal(0)) / 60
        horas += horas_dia
        tarifa = next((fila for fila in tarifas if fila.vigente_desde <= dia), None)
        if tarifa:
            mano_obra += horas_dia * tarifa.monto_hora
        else:
            sin_tarifa += horas_dia
    neto = sum((linea.subtotal for linea in pedido.lineas.all()), Decimal(0))
    notas = DocumentoTributario.objects.filter(
        despacho__pedido=pedido,
        estado=EstadoDocumento.EMITIDO,
        tipo__in=(TipoDocumento.DEBITO, TipoDocumento.CREDITO),
    ).values_list("tipo", "neto")
    neto += sum(monto if tipo == TipoDocumento.DEBITO else -monto for tipo, monto in notas)
    margen = (
        pesos(neto - total - mano_obra)
        if pedido.estado == EstadoPedido.ENTREGADO
        and filas
        and horas
        and not sin_precio
        and not sin_tarifa
        else "sin evidencia suficiente"
    )
    return render(
        request,
        "operacion.html",
        {
            "titulo": f"Consumo y costo del pedido {numero}",
            "volver": reverse("ventas:detalle", args=[numero])
            if request.user.has_perm("ventas.ver_bandeja")
            else reverse("finanzas"),
            "descripcion": (
                f"Material valorizado {pesos(total)}. "
                f"Movimientos sin precio histórico {sin_precio}. "
                f"Horas observadas {horas:.2f}. Mano de obra valorizada {pesos(mano_obra)}. "
                f"Horas sin tarifa {sin_tarifa:.2f}. Margen directo registrado {margen}."
            ),
            "enlaces": [(reverse("tarifas_laborales"), "Tarifas de mano de obra")],
            "columnas": ["Material", "Movimiento", "Cantidad", "Costo neto", "Referencia"],
            "filas": filas,
        },
    )


class TarifaForm(forms.Form):
    vigente_desde = forms.DateField(widget=forms.DateInput(attrs={"type": "date"}))
    monto_hora = forms.DecimalField(
        label="Tarifa neta por hora", min_value=Decimal("0.01"), max_digits=10, decimal_places=2
    )


@login_required
@permission_required("cuentas.ver_bitacora", raise_exception=True)
@require_http_methods(["GET", "POST"])
def tarifas_laborales(request: HttpRequest) -> HttpResponse:
    usuario = request.user
    assert isinstance(usuario, Usuario)
    formulario = TarifaForm(request.POST or None)
    if request.method == "POST" and formulario.is_valid():
        with transaction.atomic():
            fila, creada = TarifaLaboral.objects.get_or_create(
                vigente_desde=formulario.cleaned_data["vigente_desde"],
                defaults={
                    "monto_hora": formulario.cleaned_data["monto_hora"],
                    "usuario": usuario,
                },
            )
            if creada:
                registrar(usuario, "registrar_tarifa_laboral", fila)
            elif fila.monto_hora != formulario.cleaned_data["monto_hora"]:
                formulario.add_error(None, "Ya hay una tarifa para esa vigencia.")
            if not formulario.errors:
                return redirect("tarifas_laborales")
    return render(
        request,
        "operacion.html",
        {
            "titulo": "Tarifas de mano de obra",
            "formulario": formulario,
            "columnas": ["Vigente desde", "Valor neto por hora"],
            "filas": [
                (fila.vigente_desde, pesos(fila.monto_hora)) for fila in TarifaLaboral.objects.all()
            ],
        },
    )
