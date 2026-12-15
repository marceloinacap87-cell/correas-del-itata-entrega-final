from collections import defaultdict
from decimal import Decimal
from typing import cast
from uuid import uuid4

from django import forms
from django.contrib.auth.decorators import login_required, permission_required
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction
from django.db.models import Sum
from django.http import HttpRequest, HttpResponse
from django.shortcuts import redirect, render
from django.utils import timezone
from django.views.decorators.http import require_http_methods, require_safe

from apps.cuentas.models import Usuario
from apps.cuentas.services import registrar

from .models import (
    EstadoCompra,
    FacturaProveedor,
    LineaCompra,
    OrdenCompra,
    PagoProveedor,
    Proveedor,
    ProveedorMaterial,
)


@login_required
@permission_required("compras.tramitar_orden", raise_exception=True)
@require_safe
def condiciones_proveedores(request: HttpRequest) -> HttpResponse:
    condiciones = ProveedorMaterial.objects.order_by("proveedor__nombre", "material__codigo")
    return render(
        request,
        "operacion.html",
        {
            "titulo": "Proveedores de materiales",
            "columnas": [
                "Proveedor",
                "Material",
                "Plazo (días)",
                "Plazo en temporada",
                "Lote mínimo",
            ],
            "filas": condiciones.values_list(
                "proveedor__nombre",
                "material__nombre",
                "plazo_dias",
                "plazo_peak_dias",
                "lote_minimo",
            ),
        },
    )


class FacturaForm(forms.Form):
    orden = forms.ModelChoiceField(
        queryset=OrdenCompra.objects.select_related("proveedor").order_by("-pk")
    )
    folio = forms.IntegerField(min_value=1, max_value=9_999_999_999)
    fecha = forms.DateField(
        label="Fecha de emisión", widget=forms.DateInput(attrs={"type": "date"})
    )
    vence = forms.DateField(
        label="Fecha de vencimiento", widget=forms.DateInput(attrs={"type": "date"})
    )
    neto = forms.DecimalField(
        label="Monto neto de la factura", min_value=Decimal("0.01"), max_digits=12, decimal_places=2
    )
    clave = forms.UUIDField(widget=forms.HiddenInput, initial=uuid4)


class PagoForm(forms.Form):
    factura = forms.ModelChoiceField(
        queryset=FacturaProveedor.objects.select_related("proveedor").order_by("-pk")
    )
    monto_neto = forms.DecimalField(
        label="Abono aplicado al saldo neto",
        min_value=Decimal("0.01"),
        max_digits=12,
        decimal_places=2,
    )
    referencia = forms.CharField(max_length=80)
    clave = forms.UUIDField(widget=forms.HiddenInput, initial=uuid4)


@transaction.atomic
def _factura(usuario: Usuario, datos: dict) -> None:
    if not usuario.has_perm("compras.gestionar_cuentas"):
        raise PermissionDenied
    orden = OrdenCompra.objects.select_for_update().get(pk=datos["orden"].pk)
    proveedor = Proveedor.objects.select_for_update().get(pk=orden.proveedor_id)
    existente = FacturaProveedor.objects.filter(clave=datos["clave"]).first()
    if existente:
        if existente.orden_id != orden.pk or existente.folio != datos["folio"]:
            raise ValidationError("La clave ya pertenece a otra factura.")
        return
    if datos["fecha"] > timezone.localdate() or datos["vence"] < datos["fecha"]:
        raise ValidationError("Revisa la fecha de emisión y vencimiento.")
    recibido = sum((linea.recibida * linea.precio_neto for linea in orden.lineas.all()), Decimal(0))
    facturado = orden.facturas.aggregate(total=Sum("neto", default=0))["total"]
    if datos["neto"] + facturado > recibido:
        raise ValidationError("La factura supera el valor neto recibido sin facturar.")
    if FacturaProveedor.objects.filter(proveedor=proveedor, folio=datos["folio"]).exists():
        raise ValidationError("El folio ya existe para este proveedor.")
    factura = FacturaProveedor.objects.create(proveedor=proveedor, usuario=usuario, **datos)
    registrar(usuario, "registrar_factura_proveedor", factura, f"OC {orden.pk}")


@transaction.atomic
def _pago(usuario: Usuario, datos: dict) -> None:
    if not usuario.has_perm("compras.gestionar_cuentas"):
        raise PermissionDenied
    factura = FacturaProveedor.objects.select_for_update().get(pk=datos["factura"].pk)
    proveedor = Proveedor.objects.select_for_update().get(pk=factura.proveedor_id)
    existente = PagoProveedor.objects.filter(clave=datos["clave"]).first()
    if existente:
        if existente.factura_id != factura.pk or existente.monto_neto != datos["monto_neto"]:
            raise ValidationError("La clave ya pertenece a otro pago.")
        return
    pagado = factura.pagos.aggregate(total=Sum("monto_neto", default=0))["total"]
    monto = datos["monto_neto"]
    if monto > factura.neto - pagado:
        raise ValidationError("El pago supera el saldo de la factura.")
    if proveedor.deuda_vigente is not None:
        if monto > proveedor.deuda_vigente:
            raise ValidationError("Concilia la deuda del proveedor antes de aplicar este pago.")
        proveedor.deuda_vigente -= monto
        proveedor.save(update_fields=["deuda_vigente"])
    pago = PagoProveedor.objects.create(usuario=usuario, **datos)
    registrar(usuario, "registrar_pago_proveedor", pago, pago.referencia)


@transaction.atomic
def confirmar_deuda(usuario: Usuario, proveedor_id: int, deuda: Decimal, motivo: str) -> Proveedor:
    """Confirma la deuda vigente con el proveedor y registra el cambio en la bitacora.

    Lanza `Proveedor.DoesNotExist` si el proveedor no existe.
    """
    if not usuario.has_perm("compras.aprobar_orden"):
        raise PermissionDenied
    proveedor = Proveedor.objects.select_for_update().get(pk=proveedor_id)
    anterior = proveedor.deuda_vigente
    if anterior != deuda:
        proveedor.deuda_vigente = deuda
        proveedor.save(update_fields=["deuda_vigente"])
        detalle = anterior if anterior is not None else "sin confirmar"
        registrar(
            usuario,
            "confirmar_deuda_proveedor",
            proveedor,
            f"{motivo} ({detalle} a {proveedor.deuda_vigente})",
        )
    return proveedor


@login_required
@permission_required("compras.gestionar_cuentas", raise_exception=True)
@require_http_methods(["GET", "POST"])
def proveedores(request: HttpRequest) -> HttpResponse:
    accion = request.POST.get("accion")
    factura = FacturaForm(request.POST if accion == "factura" else None, prefix="factura")
    pago = PagoForm(request.POST if accion == "pago" else None, prefix="pago")
    if request.method == "POST" and accion in ("factura", "pago"):
        formulario, guardar = (factura, _factura) if accion == "factura" else (pago, _pago)
        if formulario.is_valid():
            try:
                guardar(cast(Usuario, request.user), formulario.cleaned_data)
            except ValidationError as error:
                formulario.add_error(None, error)
            else:
                return redirect("cuentas_proveedores")
    hoy = timezone.localdate()
    filas = (
        FacturaProveedor.objects.select_related("proveedor", "orden")
        .annotate(abonado=Sum("pagos__monto_neto", default=0))
        .order_by("vence", "pk")
    )
    comprometido: dict[int, Decimal] = defaultdict(Decimal)
    for linea in LineaCompra.objects.exclude(orden__estado=EstadoCompra.RECIBIDA).select_related(
        "orden"
    ):
        comprometido[linea.orden.proveedor_id] += linea.pendiente * linea.precio_neto
    proveedores = [
        (
            p,
            max(Decimal(0), p.cupo_credito - p.deuda_vigente - comprometido[p.pk])
            if p.cupo_credito is not None and p.deuda_vigente is not None
            else None,
        )
        for p in Proveedor.objects.all()
    ]
    return render(
        request,
        "compras/cuentas.html",
        {
            "factura": factura,
            "pago": pago,
            "proveedores": proveedores,
            "filas": [
                (
                    fila,
                    fila.neto - fila.abonado,
                    max(0, (hoy - fila.vence).days) if fila.neto > fila.abonado else 0,
                )
                for fila in filas
            ],
        },
    )
