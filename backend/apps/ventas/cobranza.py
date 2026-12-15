from collections import defaultdict
from datetime import date, timedelta
from decimal import Decimal
from typing import cast
from uuid import uuid4

from django import forms
from django.contrib.auth.decorators import login_required, permission_required
from django.core.exceptions import ValidationError
from django.db import transaction
from django.db.models import DecimalField, F, IntegerField, OuterRef, Subquery, Sum, Value
from django.db.models.functions import Coalesce
from django.http import HttpRequest, HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_http_methods

from apps.catalogo.services import IVA, con_iva, pesos, total_consumidor
from apps.cuentas.models import Usuario
from apps.cuentas.services import registrar
from apps.facturacion.models import (
    DocumentoTributario,
    EstadoDocumento,
    EstadoPago,
    MedioPago,
    Pago,
    TipoDocumento,
)

from .credito import ESTADOS_CON_CREDITO, revisar_credito
from .models import EstadoPedido, LineaPedido, Pedido, TipoCliente


class AbonoForm(forms.Form):
    monto = forms.IntegerField(label="Monto recibido (CLP)", min_value=1, max_value=9_999_999_999)
    medio = forms.ChoiceField(
        choices=[
            (MedioPago.TRANSFERENCIA, "Transferencia"),
            (MedioPago.OTRO, "Otro medio registrado"),
        ]
    )
    referencia = forms.CharField(label="Referencia del comprobante", max_length=80)
    clave_registro = forms.UUIDField(widget=forms.HiddenInput, initial=uuid4)


def saldos(pedido: Pedido) -> tuple[Decimal, Decimal, Decimal]:
    lineas = pedido.lineas.all()
    bruto = (
        con_iva(sum((linea.subtotal for linea in lineas), Decimal(0)))
        if pedido.cliente.tipo == TipoCliente.EMPRESA
        else total_consumidor((linea.cantidad, linea.precio_neto) for linea in lineas)
    )
    abonos = sum(
        (p.monto for p in pedido.pagos.all() if p.estado == EstadoPago.AUTORIZADO), Decimal(0)
    )
    return bruto, abonos, max(Decimal(0), bruto - abonos)


def cobranza_vencida(hoy: date) -> list[tuple[Pedido, Decimal, date]]:
    """Pedidos con saldo y plazo de pago vencido, con su saldo y vencimiento.

    El vencimiento sigue la regla de la vista `cobranza`: vence el plazo de pago del cliente
    contado desde el primer documento emitido que los abonos aún no cubren o, sin documentos,
    desde la fecha comprometida. El saldo lo calcula `saldos`. Antes de cargar los pedidos se
    descartan en SQL los que ya están pagados de sobra.
    """
    abonado = Subquery(
        Pago.objects.filter(pedido=OuterRef("pk"), estado=EstadoPago.AUTORIZADO)
        .values("pedido")
        .annotate(suma=Sum("monto"))
        .values("suma"),
        output_field=DecimalField(max_digits=14, decimal_places=2),
    )
    lineas = LineaPedido.objects.filter(pedido=OuterRef("pk")).values("pedido")
    neto = Subquery(
        lineas.annotate(suma=Sum(F("precio_neto") * F("cantidad"))).values("suma"),
        output_field=DecimalField(max_digits=14, decimal_places=2),
    )
    correas = Subquery(
        lineas.annotate(suma=Sum("cantidad")).values("suma"), output_field=IntegerField()
    )
    cero = Value(Decimal(0), output_field=DecimalField(max_digits=14, decimal_places=2))
    # Cota superior del total con IVA (redondeo de a lo más medio peso por correa): un pedido
    # con abonos sobre ella no tiene saldo. `saldos` decide el valor exacto.
    candidatos = list(
        Pedido.objects.filter(estado__in=ESTADOS_CON_CREDITO)
        .annotate(abonado=Coalesce(abonado, cero), neto=Coalesce(neto, cero), correas=correas)
        .filter(abonado__lt=F("neto") * IVA + F("correas"))
        .select_related("cliente")
        .prefetch_related("lineas", "pagos")
        .order_by("numero")
    )
    documentos: dict[int, list[tuple[date, int]]] = defaultdict(list)
    for pedido_id, fecha, total in (
        DocumentoTributario.objects.filter(
            despacho__pedido__in=[p.pk for p in candidatos],
            estado=EstadoDocumento.EMITIDO,
            tipo__in=(TipoDocumento.FACTURA, TipoDocumento.BOLETA),
        )
        .order_by("fecha_emision", "pk")
        .values_list("despacho__pedido_id", "fecha_emision", "total")
    ):
        documentos[pedido_id].append((fecha, total))
    vencidos: list[tuple[Pedido, Decimal, date]] = []
    for pedido in candidatos:
        _, abonos, saldo = saldos(pedido)
        if not saldo:
            continue
        del_pedido = documentos.get(pedido.pk, [])
        aplicado = abonos
        base = None if del_pedido else pedido.fecha_comprometida
        for fecha, total in del_pedido:
            if aplicado < total:
                base = fecha
                break
            aplicado -= total
        vence = base + timedelta(days=pedido.cliente.plazo_pago_dias) if base else None
        if vence and hoy > vence:
            vencidos.append((pedido, saldo, vence))
    return vencidos


@transaction.atomic
def _abonar(usuario: Usuario, numero: int, datos: dict) -> None:
    pedido = Pedido.objects.for_user(usuario).select_for_update().get(numero=numero)
    existente = Pago.objects.filter(clave_registro=datos["clave_registro"]).first()
    if existente:
        if (existente.pedido_id, existente.monto, existente.referencia, existente.medio) != (
            pedido.pk,
            datos["monto"],
            datos["referencia"],
            datos["medio"],
        ):
            raise ValidationError("La clave ya pertenece a otro pago.")
        return
    if pedido.estado not in ESTADOS_CON_CREDITO or datos["monto"] > saldos(pedido)[2]:
        raise ValidationError("El pedido no admite el pago o el monto supera el saldo.")
    pago = Pago.objects.create(
        pedido=pedido, estado=EstadoPago.AUTORIZADO, pagado_en=timezone.now(), **datos
    )
    registrar(usuario, "registrar_pago_manual", pago, pago.referencia)


@login_required
@permission_required("ventas.gestionar_cobranza", raise_exception=True)
@require_http_methods(["GET", "POST"])
def cobranza(request: HttpRequest, numero: int) -> HttpResponse:
    pedido = get_object_or_404(
        Pedido.objects.for_user(request.user)
        .select_related("cliente")
        .prefetch_related("lineas", "pagos"),
        numero=numero,
    )
    formulario = AbonoForm(request.POST or None)
    if request.method == "POST" and formulario.is_valid():
        try:
            _abonar(cast(Usuario, request.user), numero, formulario.cleaned_data)
        except ValidationError as error:
            formulario.add_error(None, error)
        else:
            return redirect("ventas:cobranza", numero=numero)
    bruto, abonos, saldo = saldos(pedido)
    documentos = list(
        DocumentoTributario.objects.filter(
            despacho__pedido=pedido,
            estado=EstadoDocumento.EMITIDO,
            tipo__in=(TipoDocumento.FACTURA, TipoDocumento.BOLETA),
        )
        .order_by("fecha_emision", "pk")
        .values_list("fecha_emision", "total")
    )
    aplicado = abonos
    base = None if documentos else pedido.fecha_comprometida
    for fecha, total in documentos:
        if aplicado < total:
            base = fecha
            break
        aplicado -= total
    vence = base + timedelta(days=pedido.cliente.plazo_pago_dias) if base else None
    atraso = max(0, (timezone.localdate() - vence).days) if vence and saldo else 0
    credito = revisar_credito(pedido)
    disponible = max(Decimal(0), credito.cupo - credito.comprometido - saldo) if credito else None
    estado_credito = (
        ("Cupo agotado" if disponible == 0 else f"Cupo disponible {pesos(disponible)}")
        if disponible is not None
        else "Sin crédito comercial"
    )
    descripcion = (
        f"Total {pesos(bruto)}. Pagado {pesos(abonos)}. Saldo {pesos(saldo)}. "
        f"Vence {vence or 'sin fecha registrada'}. Atraso {atraso} días. {estado_credito}."
    )
    if pedido.estado in (EstadoPedido.RECHAZADO, EstadoPedido.CANCELADO):
        descripcion = f"Pedido cerrado. Abonos registrados: {pesos(abonos)}."
    return render(
        request,
        "operacion.html",
        {
            "titulo": f"Cobranza del pedido {numero}",
            "volver": reverse("ventas:detalle", args=[numero])
            if request.user.has_perm("ventas.ver_bandeja")
            else reverse("finanzas"),
            "formulario": formulario
            if (saldo and pedido.estado in ESTADOS_CON_CREDITO) or formulario.is_bound
            else None,
            "descripcion": descripcion,
            "columnas": ["Fecha", "Medio", "Estado", "Monto", "Referencia"],
            "filas": [
                (
                    p.pagado_en,
                    p.get_medio_display(),
                    p.get_estado_display(),
                    pesos(p.monto),
                    p.referencia,
                )
                for p in pedido.pagos.all()
            ],
        },
    )
