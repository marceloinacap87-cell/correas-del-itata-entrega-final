"""Portal del cliente empresa (D-17, D-19).

Carro con fecha estimada (HU-03), solicitud (HU-02, CU-01), y lista y detalle de sus pedidos
(HU-04, CU-02, CA-09).
"""

import logging
from collections import Counter
from datetime import timedelta
from typing import Any, cast

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied, ValidationError
from django.core.paginator import Paginator
from django.db.models import Sum
from django.http import Http404, HttpRequest, HttpResponse
from django.shortcuts import redirect, render
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_http_methods, require_POST, require_safe

from apps.catalogo.catalogo_web import productos_publicos
from apps.catalogo.services import pesos, precios_vigentes
from apps.cuentas.models import Bitacora, Rol, Usuario
from apps.cuentas.services import registrar
from apps.facturacion.envio import documentos_del_cliente
from apps.facturacion.models import EstadoPago
from apps.planificacion.services import estimar_para_carro
from apps.ventas.aprobaciones import confirmar_propuesta, rechazar_propuesta
from apps.ventas.forms import SolicitudPortalForm
from apps.ventas.models import Canal, Cliente, EstadoPedido, Pedido
from apps.ventas.services import PEDIDO_MINIMO_EMPRESA, solicitar_pedido_portal

from . import carro
from .carro import MAX_CANTIDAD
from .estados import presentar
from .forms import ActualizarCarroForm, AgregarCarroForm

logger = logging.getLogger(__name__)

POR_PAGINA = 20  # pedidos por página en Mis pedidos (HU-04)


def _cliente_con_permiso(
    request: HttpRequest, permiso: str = "ventas.solicitar_pedido"
) -> tuple[Usuario, Cliente]:
    """Usuario con el permiso del portal y su cliente (el permiso ya exige que exista)."""
    if not request.user.has_perm(permiso):
        raise PermissionDenied
    usuario = cast(Usuario, request.user)
    if usuario.cliente is None:
        raise PermissionDenied
    return usuario, usuario.cliente


@login_required
@require_safe
@never_cache
def facturas(request: HttpRequest) -> HttpResponse:
    _, cliente = _cliente_con_permiso(request, "ventas.ver_mis_pedidos")
    emitidas = (
        documentos_del_cliente(cliente.pk)
        .select_related("despacho__pedido")
        .only(
            "tipo",
            "periodo",
            "folio",
            "fecha_emision",
            "neto",
            "iva",
            "total",
            "despacho__pedido__numero",
        )
        .order_by("-fecha_emision", "-pk")
    )
    pagina = Paginator(emitidas, POR_PAGINA).get_page(request.GET.get("pagina"))
    return render(request, "portal/facturas.html", {"pagina": pagina})


@login_required
@require_safe
@never_cache
def precios(request: HttpRequest) -> HttpResponse:
    usuario, cliente = _cliente_con_permiso(request)
    if usuario.rol != Rol.CLIENTE_EMPRESA:
        raise PermissionDenied
    productos = list(productos_publicos().only("pk", "nombre", "slug").order_by("nombre", "pk"))
    vigentes = precios_vigentes(
        (producto.pk for producto in productos), cliente, timezone.localdate()
    )
    return render(
        request,
        "portal/precios.html",
        {
            "filas": [
                (producto, pesos(vigentes[producto.pk]) if producto.pk in vigentes else "A cotizar")
                for producto in productos
            ]
        },
    )


def _propuestas_para_responder(cliente: Cliente):
    return (
        cliente.pedidos.filter(
            canal=Canal.PORTAL, estado=EstadoPedido.APROBADO, vence_propuesta__gt=timezone.now()
        )
        .order_by("vence_propuesta", "numero")
        .values_list("numero", flat=True)
    )


def _pagina_carro(
    request: HttpRequest,
    cliente: Cliente,
    formulario_agregar: AgregarCarroForm | None = None,
    formulario_envio: SolicitudPortalForm | None = None,
) -> HttpResponse:
    """Página del carro; recibe los formularios con errores para volver a mostrarlos."""
    lineas_carro, descartados = carro.lineas(request.session, cliente)
    if descartados:
        messages.warning(
            request, "Quitamos del carro productos que ya no están disponibles en el portal."
        )
    total = sum(linea.cantidad for linea in lineas_carro)
    por_producto: Counter[str] = Counter()
    for linea in lineas_carro:
        por_producto[linea.variante.producto.codigo] += linea.cantidad
    estimacion, motivo = estimar_para_carro(dict(por_producto), timezone.localdate())
    contexto: dict[str, Any] = {
        "cliente": cliente,
        "propuestas_para_responder": _propuestas_para_responder(cliente),
        "lineas_carro": lineas_carro,
        "total_correas": total,
        "pedido_minimo": PEDIDO_MINIMO_EMPRESA,
        "falta_para_minimo": max(PEDIDO_MINIMO_EMPRESA - total, 0),
        "formulario_agregar": formulario_agregar or AgregarCarroForm(cliente=cliente),
        "estimacion": estimacion,
        "motivo_sin_estimacion": motivo,
        "formulario_envio": formulario_envio or SolicitudPortalForm(),
        # Solo habilita el botón: el servicio vuelve a exigir el mínimo (RN-08).
        "puede_enviar": bool(lineas_carro) and total >= PEDIDO_MINIMO_EMPRESA,
    }
    return render(request, "portal/solicitar.html", contexto)


@login_required
@never_cache
def solicitar(request: HttpRequest) -> HttpResponse:
    """GET: el carro. POST: envía el carro como solicitud pendiente de revisión."""
    usuario, cliente = _cliente_con_permiso(request)
    if request.method in ("GET", "HEAD") and request.GET.get("traspasos") == "1":
        return render(
            request,
            "portal/_propuestas_para_responder.html",
            {"propuestas_para_responder": _propuestas_para_responder(cliente)},
        )
    if request.method != "POST":
        return _pagina_carro(request, cliente)
    formulario = SolicitudPortalForm(request.POST)
    if formulario.is_valid():
        lineas_carro, _ = carro.lineas(request.session, cliente)
        try:
            resultado = solicitar_pedido_portal(
                usuario=usuario,
                lineas=carro.como_lineas(lineas_carro),
                clave_operacion=formulario.cleaned_data["clave_operacion"],
                fecha_solicitada=formulario.cleaned_data["fecha_solicitada"],
            )
        except ValidationError as error:
            for mensaje in error.messages:
                formulario.add_error(None, mensaje)
        else:
            pedido = resultado.pedido
            if resultado.creado:
                # Solo un envío nuevo vacía el carro: un reintento no borra otro carro en curso.
                carro.vaciar(request.session)
                messages.success(request, f"Solicitud N° {pedido.numero} enviada.")
            else:
                messages.info(request, f"La solicitud N° {pedido.numero} ya estaba enviada.")
            return redirect("portal:solicitud", numero=pedido.numero)
    return _pagina_carro(request, cliente, formulario_envio=formulario)


@login_required
@require_POST
def carro_agregar(request: HttpRequest) -> HttpResponse:
    """Agrega correas al carro y vuelve a la página del carro."""
    _, cliente = _cliente_con_permiso(request)
    formulario = AgregarCarroForm(request.POST, cliente=cliente)
    if formulario.is_valid():
        try:
            carro.agregar(
                request.session,
                formulario.cleaned_data["variante"],
                formulario.cleaned_data["cantidad"],
            )
        except carro.CarroLlenoError as error:
            formulario.add_error(None, str(error))
        else:
            messages.success(request, "Agregaste las correas al carro.")
            return redirect("portal:solicitar")
    return _pagina_carro(request, cliente, formulario_agregar=formulario)


@login_required
@require_POST
def carro_actualizar(request: HttpRequest) -> HttpResponse:
    """Cambia la cantidad de una línea del carro (0 la quita)."""
    _cliente_con_permiso(request)
    formulario = ActualizarCarroForm(request.POST)
    if formulario.is_valid():
        carro.actualizar(
            request.session,
            formulario.cleaned_data["variante"],
            formulario.cleaned_data["cantidad"],
        )
        messages.success(request, "Actualizamos tu carro.")
    else:
        maximo = f"{MAX_CANTIDAD:,}".replace(",", ".")
        messages.error(request, f"La cantidad debe ser un número entre 0 y {maximo}.")
    return redirect("portal:solicitar")


@login_required
@require_POST
def carro_quitar(request: HttpRequest, variante_id: int) -> HttpResponse:
    """Quita una variante del carro."""
    _cliente_con_permiso(request)
    carro.quitar(request.session, variante_id)
    messages.success(request, "Quitamos el producto del carro.")
    return redirect("portal:solicitar")


# Límites del registro de intentos ajenos, para que no se pueda inundar la bitácora.
VENTANA_MISMO_PEDIDO = timedelta(minutes=10)
MAX_INTENTOS_POR_HORA = 20


def _registrar_acceso_ajeno(usuario: Usuario, pedido: Pedido) -> None:
    """CU-02: deja en la bitácora el intento de abrir un pedido ajeno, sin duplicar."""
    ahora = timezone.now()
    intentos = Bitacora.objects.filter(usuario=usuario, accion="acceso_denegado")
    if intentos.filter(creado_en__gte=ahora - timedelta(hours=1)).count() >= MAX_INTENTOS_POR_HORA:
        logger.warning("Portal: %s superó el límite de intentos de acceso ajeno", usuario.pk)
        return
    if intentos.filter(
        entidad="ventas.pedido", entidad_id=pedido.pk, creado_en__gte=ahora - VENTANA_MISMO_PEDIDO
    ).exists():
        return
    registrar(
        usuario,
        "acceso_denegado",
        pedido,
        motivo="Intentó abrir en el portal un pedido de otro cliente",
    )


@login_required
def mis_pedidos(request: HttpRequest) -> HttpResponse:
    """HU-04: los pedidos de la empresa del cliente, de todos los canales."""
    usuario, cliente = _cliente_con_permiso(request, "ventas.ver_mis_pedidos")
    pedidos = (
        Pedido.objects.for_user(usuario)
        .annotate(
            total_correas=Sum("lineas__cantidad"),
            total_entregado=Sum("lineas__cantidad_entregada", default=0),
        )
        .order_by("-numero")
    )
    pagina = Paginator(pedidos, POR_PAGINA).get_page(request.GET.get("pagina"))
    for pedido in pagina:
        presentar(pedido)
    return render(
        request,
        "portal/mis_pedidos.html",
        {"pedidos": pagina, "page_obj": pagina, "cliente": cliente},
    )


@login_required
@require_http_methods(["GET", "HEAD", "POST"])
@never_cache
def solicitud(request: HttpRequest, numero: int) -> HttpResponse:
    """Detalle de un pedido propio: estado, fecha y entregas (CU-02)."""
    usuario, _ = _cliente_con_permiso(request, "ventas.ver_mis_pedidos")
    pedido = Pedido.objects.for_user(usuario).filter(numero=numero).first()
    if pedido is None or not usuario.has_perm("ventas.ver_pedido", pedido):
        ajeno = Pedido.objects.filter(numero=numero).only("pk").first()
        if ajeno is not None:
            # CU-02: el intento de abrir un pedido ajeno se rechaza y queda registrado. La
            # respuesta es igual a la de un número inexistente, para no revelar que existe.
            _registrar_acceso_ajeno(usuario, ajeno)
        raise Http404
    if request.method == "POST":
        accion = request.POST.get("accion", "aceptar")
        try:
            if accion == "rechazar":
                rechazar_propuesta(usuario=usuario, numero=numero)
            elif accion == "aceptar":
                confirmar_propuesta(usuario=usuario, numero=numero)
            else:
                raise ValidationError("La respuesta a la propuesta no es válida.")
        except Pedido.DoesNotExist as error:
            raise Http404 from error
        except ValidationError as error:
            messages.error(request, " ".join(error.messages))
        else:
            if accion == "rechazar":
                messages.success(request, "Rechazaste la propuesta de entrega. El pedido se cerró.")
            else:
                messages.success(request, "Aceptaste la propuesta de entrega.")
        return redirect("portal:solicitud", numero=numero)
    # La plantilla no decide comparando textos: recibe si la propuesta de fecha sigue vigente o
    # ya venció. Solo aplica a un pedido aprobado con plazo de respuesta.
    vence = pedido.vence_propuesta if pedido.estado == EstadoPedido.APROBADO else None
    propuesta_vigente = vence is not None and vence > timezone.now()
    propuesta_vencida = vence is not None and not propuesta_vigente
    lineas = list(pedido.lineas.select_related("variante__producto"))
    for linea in lineas:
        linea.pendiente = linea.cantidad - linea.cantidad_entregada  # type: ignore[attr-defined]
    total = sum(linea.cantidad for linea in lineas)
    entregado = sum(linea.cantidad_entregada for linea in lineas)
    pedido.total_entregado = entregado  # type: ignore[attr-defined]
    presentar(pedido)
    abono_registrado = (
        sum(pedido.pagos.filter(estado=EstadoPago.AUTORIZADO).values_list("monto", flat=True))
        if pedido.canal == Canal.PORTAL
        and (propuesta_vigente or pedido.estado == EstadoPedido.RECHAZADO)
        else 0
    )
    return render(
        request,
        "portal/solicitud.html",
        {
            "pedido": pedido,
            "lineas": lineas,
            "total_correas": total,
            "total_entregado": entregado,
            "total_pendiente": total - entregado,
            "propuesta_vigente": propuesta_vigente,
            "propuesta_vencida": propuesta_vencida,
            "abono_registrado": pesos(abono_registrado) if abono_registrado else "",
            "puede_aceptar_propuesta": propuesta_vigente and pedido.canal == Canal.PORTAL,
        },
    )
