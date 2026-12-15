"""Vistas internas de ventas: bandeja común, registro y detalle de pedidos (HU-01)."""

import uuid
from decimal import Decimal
from typing import cast

from django import forms
from django.contrib import messages
from django.contrib.auth.decorators import login_required, permission_required
from django.core.exceptions import PermissionDenied, ValidationError
from django.core.paginator import Paginator
from django.db.models import Q, Sum
from django.http import Http404, HttpRequest, HttpResponse
from django.middleware.csrf import get_token
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views.decorators.http import require_POST, require_safe

from apps.catalogo.services import materiales_de_pedido
from apps.cuentas.models import Usuario
from apps.cuentas.permisos import exigir_permiso
from apps.planificacion.alternativas import comparar_alternativas
from apps.planificacion.evaluacion import (
    ESTADOS_EVALUABLES,
    evaluar_pedido,
    explicar_limitante,
    simular_urgencia,
)
from apps.planificacion.urgencias import aplicar_urgencia, huella
from apps.tienda.conciliacion import pedidos_por_conciliar, pedidos_sin_material, puede_conciliar

from .aprobaciones import aprobar_pedido, cerrar_propuesta, confirmar_propuesta
from .credito import revisar_credito
from .forms import BaseLineasFormSet, FiltroBandejaForm, LineasFormSet, PedidoForm
from .models import Canal, EstadoPedido, Pedido
from .services import PEDIDO_MINIMO_EMPRESA, registrar_pedido

POR_PAGINA = 25


@login_required
def bandeja(request: HttpRequest) -> HttpResponse:
    """Lista común de pedidos de todos los canales (CA-01)."""
    exigir_permiso(request, "ventas.ver_bandeja")
    filtros = FiltroBandejaForm(request.GET or None)
    visibles = Pedido.objects.for_user(request.user)
    pedidos = (
        visibles.select_related("cliente")
        .annotate(total_correas=Sum("lineas__cantidad"))
        .order_by("-numero")
    )
    # Pagos de Webpay en revisión (apps/tienda): un solo conteo, sin recorrer pedidos.
    por_conciliar = pedidos_por_conciliar(visibles).count()
    conciliar = request.GET.get("conciliar") == "1"
    if conciliar:
        pedidos = pedidos_por_conciliar(pedidos)
    # Pagos de la tienda autorizados sin material reservado (reserva al pagar).
    sin_material_pendientes = pedidos_sin_material(visibles).count()
    sin_material = request.GET.get("sin_material") == "1"
    if sin_material:
        pedidos = pedidos_sin_material(pedidos)
    if filtros.is_valid():
        datos = filtros.cleaned_data
        if datos["canal"]:
            pedidos = pedidos.filter(canal=datos["canal"])
        if datos["estado"]:
            pedidos = pedidos.filter(estado=datos["estado"])
        if buscar := datos["buscar"].strip():
            condicion = Q(cliente__razon_social__icontains=buscar) | Q(
                cliente__codigo__icontains=buscar
            )
            # Un texto solo con dígitos también se busca como número de pedido.
            if buscar.isdigit():
                condicion |= Q(numero=int(buscar))
            pedidos = pedidos.filter(condicion)
    pagina = Paginator(pedidos, POR_PAGINA).get_page(request.GET.get("pagina"))
    return render(
        request,
        "ventas/bandeja.html",
        {
            "pedidos": pagina,
            "page_obj": pagina,
            "filtros": filtros if filtros.is_bound else FiltroBandejaForm(),
            "puede_registrar": request.user.has_perm("ventas.registrar_pedido"),
            "por_conciliar": por_conciliar,
            "conciliar": conciliar,
            "sin_material_pendientes": sin_material_pendientes,
            "sin_material": sin_material,
        },
    )


@login_required
def nuevo(request: HttpRequest) -> HttpResponse:
    """Registro de un pedido de cualquier canal (HU-01, CU-03)."""
    exigir_permiso(request, "ventas.registrar_pedido")
    formulario = PedidoForm(request.POST or None)
    lineas = cast(BaseLineasFormSet, LineasFormSet(request.POST or None, prefix="lineas"))
    if request.method == "POST" and formulario.is_valid() and lineas.is_valid():
        datos = formulario.cleaned_data
        try:
            resultado = registrar_pedido(
                usuario=request.user,  # type: ignore[arg-type]
                cliente=datos["cliente"],
                canal=datos["canal"],
                lineas=lineas.lineas(),
                clave_operacion=datos["clave_operacion"],
                fecha_solicitada=datos["fecha_solicitada"],
                motivo_precio=datos["motivo_precio"],
                monto_abono=datos["monto_abono"],
            )
        except ValidationError as error:
            for mensaje in error.messages:
                formulario.add_error(None, mensaje)
        else:
            pedido = resultado.pedido
            if resultado.creado:
                messages.success(request, f"Pedido N° {pedido.numero} registrado.")
            else:
                messages.info(request, f"El pedido N° {pedido.numero} ya estaba registrado.")
            return redirect("ventas:detalle", numero=pedido.numero)
    return render(
        request,
        "ventas/nuevo.html",
        {"formulario": formulario, "lineas": lineas, "pedido_minimo": PEDIDO_MINIMO_EMPRESA},
    )


@login_required
def detalle(request: HttpRequest, numero: int) -> HttpResponse:
    """Detalle interno de un pedido; los precios solo los ve quien puede ver costos."""
    # Doble verificación: `ver_bandeja` exige ser interno y `ver_pedido` revisa el objeto, para
    # que la vista siga protegida si un día la bandeja se abre a otros roles.
    exigir_permiso(request, "ventas.ver_bandeja")
    pedido = get_object_or_404(
        Pedido.objects.for_user(request.user).select_related("cliente", "creado_por"),
        numero=numero,
    )
    if not request.user.has_perm("ventas.ver_pedido", pedido):
        raise PermissionDenied
    lineas = list(pedido.lineas.select_related("variante__producto"))
    puede_ver_precios = request.user.has_perm("ventas.ver_importes")
    orden_trabajo = getattr(pedido, "orden_trabajo", None)
    explicacion = explicar_limitante(pedido.limitante)
    puede_evaluar = pedido.estado in ESTADOS_EVALUABLES and request.user.has_perm(
        "ventas.evaluar_pedido"
    )
    from apps.flujo.etapas import etapa_de
    from apps.flujo.responsables import responsable_de
    from apps.inventario.revisiones import revision_vigente, sigue_vigente

    etapa_actual = etapa_de(pedido)
    responsable_etapa = responsable_de(etapa_actual.rol_responsable) if etapa_actual else None
    revision_materiales = (
        revision_vigente(pedido)
        if pedido.estado == EstadoPedido.EVALUADO and pedido.canal != Canal.TIENDA
        else None
    )
    visto_bueno_vigente = (
        sigue_vigente(revision_materiales) if revision_materiales is not None else False
    )
    return render(
        request,
        "ventas/detalle.html",
        {
            "pedido": pedido,
            "etapa_actual": etapa_actual,
            "responsable_etapa": responsable_etapa,
            "revision_materiales": revision_materiales,
            "visto_bueno_vigente": visto_bueno_vigente,
            "clave_revision": uuid.uuid4(),
            "lineas": lineas,
            "total_correas": sum(linea.cantidad for linea in lineas),
            "total_neto": sum((linea.subtotal for linea in lineas), Decimal("0")),
            "puede_ver_precios": puede_ver_precios,
            "pagos": pedido.pagos.select_related("encargo_tienda").order_by("id")
            if puede_ver_precios
            else (),
            "contacto_tienda": next(
                (
                    pago.encargo_tienda
                    for pago in pedido.pagos.select_related("encargo_tienda")
                    if hasattr(pago, "encargo_tienda")
                ),
                None,
            )
            if pedido.canal == Canal.TIENDA
            else None,
            # HU-09: lo que exige el pedido frente al stock, para decidir si se puede aceptar.
            "materiales_pedido": materiales_de_pedido(pedido),
            "puede_aprobar": request.user.has_perm("ventas.aprobar_pedido"),
            "puede_conciliar": puede_conciliar(request.user),
            "orden_trabajo": orden_trabajo,
            "puede_preparar_orden": (
                pedido.estado == EstadoPedido.CONFIRMADO
                and request.user.has_perm("produccion.generar_orden")
            ),
            "puede_evaluar": puede_evaluar,
            # Isla React del evaluador (CU-04 a CU-06): solo recibe la ruta del cálculo y el
            # token CSRF; las fechas, el margen y el cupo los calcula siempre el servidor.
            "datos_evaluador": {
                "numero": pedido.numero,
                "url": reverse("api_evaluacion", args=[pedido.numero]),
                "csrf": get_token(request),
            }
            if puede_evaluar
            else None,
            "explicacion_fecha": explicacion,
            "credito": revisar_credito(pedido)
            if puede_ver_precios and pedido.estado in ESTADOS_EVALUABLES
            else None,
            "holgura": (
                (pedido.fecha_solicitada - pedido.fecha_sugerida).days
                if pedido.fecha_solicitada and pedido.fecha_sugerida
                else None
            ),
        },
    )


class AprobacionForm(forms.Form):
    fecha = forms.DateField()
    motivo = forms.CharField(required=False, max_length=200)
    autoriza_credito = forms.BooleanField(required=False)
    sin_visto_bueno = forms.BooleanField(required=False)


@login_required
@permission_required("ventas.evaluar_pedido", raise_exception=True)
@require_POST
def evaluar(request: HttpRequest, numero: int) -> HttpResponse:
    try:
        evaluar_pedido(usuario=cast(Usuario, request.user), numero=numero)
    except Pedido.DoesNotExist as error:
        raise Http404 from error
    except ValidationError as error:
        messages.error(request, " ".join(error.messages))
    else:
        messages.success(request, "Fecha sugerida calculada. La propuesta requiere aprobación.")
    return redirect("ventas:detalle", numero=numero)


@login_required
@permission_required("planificacion.simular_urgencias", raise_exception=True)
@require_safe
def simular(request: HttpRequest, numero: int) -> HttpResponse:
    try:
        impactos = simular_urgencia(usuario=cast(Usuario, request.user), numero=numero)
    except Pedido.DoesNotExist as error:
        raise Http404 from error
    except ValidationError as error:
        messages.error(request, " ".join(error.messages))
        if request.user.has_perm("ventas.ver_bandeja"):
            return redirect("ventas:detalle", numero=numero)
        return redirect("inicio")
    return render(
        request,
        "ventas/simulacion.html",
        {
            "numero": numero,
            "impactos": impactos,
            "huella": huella(impactos),
            "clave": uuid.uuid4(),
            "fuera_de_fecha": sum(fila.fuera_de_fecha for fila in impactos),
        },
    )


class AplicarUrgenciaForm(forms.Form):
    huella = forms.CharField(max_length=64)
    clave = forms.UUIDField()
    motivo = forms.CharField(max_length=140)


@login_required
@permission_required("planificacion.aplicar_urgencias", raise_exception=True)
@require_POST
def aplicar_simulacion(request: HttpRequest, numero: int) -> HttpResponse:
    formulario = AplicarUrgenciaForm(request.POST)
    if not formulario.is_valid():
        messages.error(request, "Indica el motivo de la urgencia para aplicarla.")
        return redirect("ventas:simular", numero=numero)
    datos = formulario.cleaned_data
    try:
        resultado = aplicar_urgencia(
            usuario=cast(Usuario, request.user),
            numero=numero,
            huella_vista=datos["huella"],
            motivo=datos["motivo"],
            clave=datos["clave"],
        )
    except Pedido.DoesNotExist as error:
        raise Http404 from error
    except ValidationError as error:
        messages.error(request, " ".join(error.messages))
        return redirect("ventas:simular", numero=numero)
    if resultado.repetida:
        messages.info(request, "Esta urgencia ya estaba aplicada.")
    else:
        movidos = sum(
            1 for c in resultado.cambios if c.campo and c.numero != numero and c.anterior != c.nueva
        )
        messages.success(
            request,
            f"Urgencia aplicada: el pedido {numero} quedó con la prioridad más alta. "
            f"Se reprogramaron {movidos} pedido{'s' if movidos != 1 else ''}; los clientes con "
            "correo registrado reciben el aviso del cambio.",
        )
    return redirect("ventas:detalle", numero=numero)


@login_required
@permission_required("ventas.evaluar_pedido", raise_exception=True)
@require_safe
def alternativas(request: HttpRequest, numero: int) -> HttpResponse:
    pedido = get_object_or_404(Pedido.objects.for_user(request.user), numero=numero)
    try:
        comparacion = comparar_alternativas(pedido)
    except ValidationError as error:
        messages.error(request, " ".join(error.messages))
        return redirect("ventas:detalle", numero=numero)
    return render(
        request,
        "ventas/alternativas.html",
        {
            "pedido": pedido,
            "comparacion": comparacion,
            "credito": revisar_credito(pedido),
        },
    )


class CierrePropuestaForm(forms.Form):
    estado = forms.ChoiceField(
        choices=[
            (EstadoPedido.CANCELADO, "Cancelar"),
            (EstadoPedido.RECHAZADO, "Registrar rechazo"),
        ]
    )
    motivo = forms.CharField(max_length=200)


@login_required
@permission_required("ventas.aprobar_pedido", raise_exception=True)
@require_POST
def decidir_propuesta(request: HttpRequest, numero: int) -> HttpResponse:
    usuario = cast(Usuario, request.user)
    if request.POST.get("accion") == "confirmar":
        try:
            confirmar_propuesta(usuario=usuario, numero=numero)
        except Pedido.DoesNotExist as error:
            raise Http404 from error
        except ValidationError as error:
            messages.error(request, " ".join(error.messages))
        else:
            messages.success(request, "Aceptación del cliente registrada.")
        return redirect("ventas:detalle", numero=numero)
    aprobar = request.POST.get("accion") == "aprobar"
    formulario = AprobacionForm(request.POST) if aprobar else CierrePropuestaForm(request.POST)
    if not formulario.is_valid():
        messages.error(request, "Revisa la fecha, la decisión y el motivo de la propuesta.")
        return redirect("ventas:detalle", numero=numero)
    try:
        if aprobar:
            aprobar_pedido(usuario=usuario, numero=numero, **formulario.cleaned_data)
        else:
            cerrar_propuesta(usuario=usuario, numero=numero, **formulario.cleaned_data)
    except Pedido.DoesNotExist as error:
        raise Http404 from error
    except ValidationError as error:
        messages.error(request, " ".join(error.messages))
    else:
        messages.success(request, "Se actualizó la propuesta y la reserva de materiales.")
    return redirect("ventas:detalle", numero=numero)
