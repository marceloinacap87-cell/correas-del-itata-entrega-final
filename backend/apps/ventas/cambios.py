from datetime import date
from typing import Any, cast
from uuid import uuid4

from django import forms
from django.contrib import messages
from django.contrib.auth.decorators import login_required, permission_required
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction
from django.http import HttpRequest, HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_http_methods

from apps.cuentas.models import Usuario
from apps.cuentas.services import registrar
from apps.facturacion.models import EstadoPago
from apps.inventario.models import EstadoReserva, RevisionMateriales
from apps.inventario.productos_terminados import liberar_reserva_pt
from apps.inventario.reservas import liberar_materiales
from apps.planificacion.evaluacion import evaluar_pedido
from apps.planificacion.models import ParametrosPlanificacion

from .avisos import _destino, enviar_aviso
from .models import (
    AvisoPedido,
    Correlativo,
    EstadoDespacho,
    EstadoPedido,
    LineaPedido,
    Pedido,
    TipoCliente,
)
from .services import (
    CORRELATIVO_PEDIDO,
    PEDIDO_MINIMO_EMPRESA,
    cupo_semana_consumidor,
    ocupacion_consumidores,
)

EDITABLES = (
    EstadoPedido.PENDIENTE_REVISION,
    EstadoPedido.EVALUADO,
    EstadoPedido.APROBADO,
    EstadoPedido.CONFIRMADO,
)


class CambioForm(forms.Form):
    accion = forms.ChoiceField(
        choices=[
            ("fecha", "Cambiar fecha solicitada y reevaluar"),
            ("cantidad", "Cambiar cantidad de una línea y reevaluar"),
            ("cancelar", "Cancelar pedido"),
        ]
    )
    fecha = forms.DateField(
        label="Nueva fecha solicitada",
        required=False,
        widget=forms.DateInput(attrs={"type": "date"}),
    )
    linea = forms.TypedChoiceField(
        label="Línea a cambiar", required=False, coerce=int, empty_value=None
    )
    cantidad = forms.IntegerField(label="Nueva cantidad", required=False, min_value=1)
    motivo = forms.CharField(max_length=140)

    def __init__(self, *args: Any, pedido: Pedido | None = None, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        lineas = list(pedido.lineas.select_related("variante__producto")) if pedido else []
        campo = cast(forms.TypedChoiceField, self.fields["linea"])
        campo.choices = [("", "---------")] + [
            (linea.pk, f"{linea.variante} · {linea.cantidad} correas") for linea in lineas
        ]


def _preparar_aviso(usuario: Usuario, pedido: Pedido, asunto: str, texto: str) -> None:
    """Registra el aviso al cliente (destinatario y fecha) y lo envía al confirmar el cambio."""
    destino = _destino(pedido)
    if not destino:
        return
    aviso = AvisoPedido.objects.create(
        pedido=pedido,
        usuario=usuario,
        destino=destino,
        asunto=asunto[:100],
        texto=texto[:1500],
        clave=uuid4(),
    )
    registrar(usuario, "preparar_aviso_pedido", aviso)
    transaction.on_commit(lambda: enviar_aviso(aviso.pk), robust=True)


def _cambiar_cantidad(
    usuario: Usuario, pedido: Pedido, linea_id: int | None, cantidad: int | None, motivo: str
) -> None:
    """Cambia la cantidad de una línea de un pedido sin orden de trabajo y lo reevalúa.

    Usa el mismo mecanismo que el cambio de fecha: libera las reservas vigentes, deja el pedido
    por revisar, borra la fecha comprometida y lo evalúa de nuevo. Las reservas se vuelven a
    tomar al aprobar la nueva fecha (aprobar_pedido llama a reservar_materiales). El visto
    bueno de Bodega se invalida porque se calculó con la cantidad anterior.
    """
    if pedido.estado not in EDITABLES or hasattr(pedido, "orden_trabajo"):
        raise ValidationError("El pedido ya tiene producción programada o no admite reevaluación.")
    linea = (
        LineaPedido.objects.select_for_update()
        .select_related("variante")
        .filter(pedido=pedido, pk=linea_id)
        .first()
        if linea_id is not None
        else None
    )
    if linea is None:
        raise ValidationError("Elige la línea del pedido que quieres cambiar.")
    if cantidad is None or cantidad < max(1, linea.cantidad_entregada):
        raise ValidationError("Indica una nueva cantidad válida para la línea.")
    if cantidad == linea.cantidad:
        return
    if (
        pedido.pagos.exists()
        or pedido.reservas_pt.filter(estado=EstadoReserva.VIGENTE).exists()
        or pedido.despachos.exclude(estado=EstadoDespacho.FALLIDO).exists()
    ):
        raise ValidationError(
            "El pedido tiene pagos, productos terminados reservados o despachos: "
            "cancélalo o regístralo de nuevo en vez de cambiar la cantidad."
        )
    total = sum(fila.cantidad for fila in pedido.lineas.exclude(pk=linea.pk)) + cantidad
    if pedido.cliente.tipo == TipoCliente.EMPRESA and total < PEDIDO_MINIMO_EMPRESA:
        raise ValidationError(
            f"El pedido mínimo para empresas es de {PEDIDO_MINIMO_EMPRESA} correas; "
            f"quedaría en {total}."
        )
    anterior = linea.cantidad
    if pedido.semana_consumidor is not None and cantidad > anterior:
        # El correlativo serializa el cupo semanal de consumidores, igual que al registrar.
        Correlativo.objects.get_or_create(nombre=CORRELATIVO_PEDIDO)
        Correlativo.objects.select_for_update().get(nombre=CORRELATIVO_PEDIDO)
        semana = pedido.semana_consumidor
        ocupado = ocupacion_consumidores(semana, semana).get(semana, 0)
        cupo = cupo_semana_consumidor(semana, ParametrosPlanificacion.vigentes())
        if ocupado - anterior + cantidad > cupo:
            raise ValidationError(
                f"El lote del {semana:%d-%m-%Y} tiene cupo para {cupo - ocupado + anterior} "
                "correas de este pedido."
            )
    liberar_materiales(pedido)
    RevisionMateriales.objects.filter(pedido=pedido, invalidada_en__isnull=True).update(
        invalidada_en=timezone.now()
    )
    linea.cantidad = cantidad
    linea.save(update_fields=["cantidad"])
    pedido.estado = EstadoPedido.PENDIENTE_REVISION
    pedido.fecha_comprometida = None
    pedido.aprobado_por, pedido.vence_propuesta = None, None
    pedido.save(update_fields=["estado", "fecha_comprometida", "aprobado_por", "vence_propuesta"])
    evaluar_pedido(usuario=usuario, numero=pedido.numero)
    registrar(
        usuario,
        "cambiar_cantidad_pedido",
        pedido,
        f"{linea.variante}: {anterior} → {cantidad}. {motivo}"[:200],
    )
    _preparar_aviso(
        usuario,
        pedido,
        f"Cambio de cantidad del pedido {pedido.numero}",
        f"Registramos el cambio de cantidad de {linea.variante} de {anterior} a {cantidad} "
        f"correas en tu pedido N° {pedido.numero}. Te confirmaremos la nueva fecha de entrega.",
    )


@transaction.atomic
def cambiar(
    usuario: Usuario,
    numero: int,
    accion: str,
    fecha: date | None,
    motivo: str,
    *,
    linea: int | None = None,
    cantidad: int | None = None,
) -> None:
    if not usuario.has_perm("ventas.aprobar_pedido"):
        raise PermissionDenied
    pedido = Pedido.objects.for_user(usuario).select_for_update().get(numero=numero)
    motivo = motivo.strip()
    if not 1 <= len(motivo) <= 140:
        raise ValidationError("Indica el motivo del cambio.")
    if accion == "cancelar" and pedido.estado == EstadoPedido.CANCELADO:
        return
    if pedido.pagos.filter(estado=EstadoPago.AUTORIZADO).exists():
        raise ValidationError(
            "El pedido tiene pagos autorizados. Concilia su devolución antes de cambiarlo."
        )
    if accion == "cancelar":
        if (
            pedido.estado not in (*EDITABLES, EstadoPedido.EN_PRODUCCION)
            or pedido.despachos.exclude(estado=EstadoDespacho.FALLIDO).exists()
        ):
            raise ValidationError("El estado del pedido o sus despachos impiden cancelarlo.")
        liberar_materiales(pedido)
        liberar_reserva_pt(pedido)
        pedido.estado = EstadoPedido.CANCELADO
        pedido.vence_propuesta = None
        pedido.save(update_fields=["estado", "vence_propuesta"])
        registrar(usuario, "cancelar_pedido", pedido, motivo)
        return
    if accion == "cantidad":
        _cambiar_cantidad(usuario, pedido, linea, cantidad, motivo)
        return
    if accion != "fecha" or fecha is None or fecha < timezone.localdate():
        raise ValidationError("Indica una nueva fecha solicitada vigente.")
    if pedido.estado not in EDITABLES or hasattr(pedido, "orden_trabajo"):
        raise ValidationError("El pedido ya tiene producción programada o no admite reevaluación.")
    if pedido.fecha_solicitada == fecha:
        return
    anterior = pedido.fecha_solicitada
    liberar_materiales(pedido)
    pedido.estado = EstadoPedido.PENDIENTE_REVISION
    pedido.fecha_solicitada, pedido.fecha_comprometida = fecha, None
    pedido.aprobado_por, pedido.vence_propuesta = None, None
    pedido.save(
        update_fields=[
            "estado",
            "fecha_solicitada",
            "fecha_comprometida",
            "aprobado_por",
            "vence_propuesta",
        ]
    )
    evaluar_pedido(usuario=usuario, numero=numero)
    registrar(
        usuario, "cambiar_fecha_pedido", pedido, f"{anterior or 'Sin fecha'} → {fecha}. {motivo}"
    )


@login_required
@permission_required("ventas.aprobar_pedido", raise_exception=True)
@require_http_methods(["GET", "POST"])
def cambios(request: HttpRequest, numero: int) -> HttpResponse:
    pedido = get_object_or_404(Pedido.objects.for_user(request.user), numero=numero)
    formulario = CambioForm(request.POST or None, pedido=pedido)
    if request.method == "POST" and formulario.is_valid():
        try:
            cambiar(cast(Usuario, request.user), numero, **formulario.cleaned_data)
        except ValidationError as error:
            formulario.add_error(None, error)
        else:
            messages.success(request, "Cambio del pedido registrado.")
            return redirect("ventas:detalle", numero=numero)
    return render(
        request,
        "operacion.html",
        {
            "titulo": f"Cambios del pedido {pedido.numero}",
            "formulario": formulario,
            "volver": reverse("ventas:detalle", args=[numero]),
            "descripcion": (
                "Reevaluar una fecha o cambiar la cantidad de una línea (solo sin orden de "
                "trabajo) requiere volver a aprobar y reservar; el cambio de cantidad avisa al "
                "cliente. Cancelar libera el saldo de material sin consumir."
            ),
        },
    )
