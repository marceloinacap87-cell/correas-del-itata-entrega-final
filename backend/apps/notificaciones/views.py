"""Bandeja y acciones POST con permisos actuales; GET nunca modifica la lectura."""

from typing import cast
from uuid import uuid4

from django import forms
from django.contrib import messages
from django.contrib.auth.decorators import login_required, permission_required
from django.core.exceptions import ValidationError
from django.core.paginator import Paginator
from django.db import models, transaction
from django.http import Http404, HttpRequest, HttpResponse, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_GET, require_http_methods, require_POST

from apps.cuentas.models import Rol, Usuario

from .models import Aviso, ConfiguracionNotificaciones, Prioridad, Recepcion
from .services import actuar


def enlace(aviso: Aviso, usuario: Usuario) -> str:
    if aviso.tipo == "factura_periodo" and usuario.has_perm("facturacion.emitir_periodo"):
        return reverse("factura_periodo")
    if aviso.tipo == "materiales_por_revisar":
        return (
            reverse("disponibilidad_materiales")
            if usuario.has_perm("compras.tramitar_orden")
            else reverse("flujo:por_atender")
        )
    if aviso.tipo == "faltante_informado":
        return (
            reverse("ventas:detalle", args=[aviso.pedido.numero])
            if aviso.pedido is not None and usuario.has_perm("ventas.ver_bandeja")
            else reverse("flujo:por_atender")
        )
    if aviso.tipo == "orden_por_generar":
        if (
            aviso.pedido is not None
            and hasattr(aviso.pedido, "orden_trabajo")
            and usuario.has_perm("produccion.ver_ordenes")
        ):
            return reverse("produccion:detalle", args=[aviso.pedido.orden_trabajo.numero])
        return (
            reverse("produccion:preparar", args=[aviso.pedido.numero])
            if aviso.pedido is not None and usuario.has_perm("produccion.generar_orden")
            else reverse("flujo:por_atender")
        )
    if aviso.tipo == "lote_por_recibir":
        return (
            reverse("recepciones_bodega")
            if usuario.has_perm("produccion.recibir_lote")
            else reverse("flujo:por_atender")
        )
    if aviso.tipo == "lote_recibido":
        return (
            reverse("ventas:despachos", args=[aviso.pedido.numero])
            if aviso.pedido is not None and usuario.has_perm("ventas.registrar_despacho")
            else reverse("flujo:por_atender")
        )
    if aviso.tipo == "despacho_por_facturar":
        return (
            reverse("ventas:documentos", args=[aviso.pedido.numero])
            if aviso.pedido is not None and usuario.has_perm("facturacion.gestionar_documentos")
            else reverse("flujo:por_atender")
        )
    if aviso.lote is not None:
        return reverse("produccion:taller_lote", args=[aviso.lote.codigo_qr])
    if aviso.pedido is not None:
        if aviso.tipo == "abono_propuesta_rechazada" and usuario.has_perm(
            "ventas.gestionar_cobranza"
        ):
            return reverse("ventas:cobranza", args=[aviso.pedido.numero])
        if usuario.has_perm("ventas.ver_bandeja"):
            return reverse("ventas:detalle", args=[aviso.pedido.numero])
        if usuario.has_perm("ventas.gestionar_cobranza"):
            return reverse("ventas:cobranza", args=[aviso.pedido.numero])
        if usuario.has_perm("compras.tramitar_orden"):
            return reverse("disponibilidad_materiales")
        if aviso.pedido.canal == "tienda":
            return reverse("mi_encargo", args=[aviso.pedido.numero])
        return reverse("portal:solicitud", args=[aviso.pedido.numero])
    if aviso.material_id:
        return reverse("inventario")
    if aviso.compra_id:
        return reverse("ordenes_compra")
    if aviso.tipo.startswith("mayorista"):
        return (
            reverse("solicitudes_mayoristas")
            if usuario.has_perm("cuentas.decidir_solicitud_mayorista")
            or usuario.has_perm("cuentas.revisar_solicitud_mayorista")
            else reverse("mi_cuenta")
        )
    if aviso.tipo == "conflicto":
        return (
            reverse("produccion:conflictos")
            if usuario.has_perm("produccion.generar_orden")
            else reverse("produccion:escanear")
        )
    return ""


@login_required
@require_GET
@never_cache
def centro(request: HttpRequest) -> HttpResponse:
    usuario = cast(Usuario, request.user)
    historial = request.GET.get("historial") == "1" and usuario.has_perm(
        "notificaciones.ver_historial"
    )
    recepciones = Recepcion.objects.for_user(usuario)
    avisos = Aviso.objects.for_user(usuario)
    if not historial:
        avisos = avisos.filter(pk__in=recepciones.values("aviso_id"))
        if request.GET.get("archivo") != "1":
            archivadas = recepciones.filter(archivada_version=models.F("aviso__version"))
            avisos = avisos.exclude(
                models.Q(pk__in=archivadas.values("aviso_id"))
                & (models.Q(requiere_atencion=False) | models.Q(estado="resuelto"))
            )
    if request.GET.get("lectura") == "no_leidas":
        avisos = avisos.filter(
            pk__in=recepciones.filter(leida_version__lt=models.F("aviso__version")).values(
                "aviso_id"
            )
        )
    if request.GET.get("pendientes") == "1":
        avisos = avisos.filter(requiere_atencion=True).exclude(estado="resuelto")
    for campo in ("prioridad", "area"):
        if request.GET.get(campo):
            avisos = avisos.filter(**{campo: request.GET[campo]})
    fechas = FiltroFechas(request.GET)
    if fechas.is_valid():
        if fechas.cleaned_data.get("desde"):
            avisos = avisos.filter(actualizado_en__date__gte=fechas.cleaned_data["desde"])
        if fechas.cleaned_data.get("hasta"):
            avisos = avisos.filter(actualizado_en__date__lte=fechas.cleaned_data["hasta"])
    avisos = avisos.select_related("responsable", "pedido", "lote").annotate(
        no_leida=models.Exists(
            recepciones.filter(
                aviso_id=models.OuterRef("pk"), leida_version__lt=models.OuterRef("version")
            )
        )
    )
    pagina = Paginator(avisos, 25).get_page(request.GET.get("pagina"))
    return render(
        request,
        "notificaciones/centro.html",
        {
            "pagina": pagina,
            "historial": historial,
            "prioridades": Prioridad.choices,
            "fechas": fechas,
            "filtros": request.GET,
            "areas": [
                (a, a.capitalize())
                for a in (
                    "pedidos",
                    "pagos",
                    "materiales",
                    "inventario",
                    "compras",
                    "produccion",
                    "taller",
                    "despachos",
                    "cuentas",
                )
            ],
        },
    )


class FiltroFechas(forms.Form):
    desde = forms.DateField(required=False, widget=forms.DateInput(attrs={"type": "date"}))
    hasta = forms.DateField(required=False, widget=forms.DateInput(attrs={"type": "date"}))


def _obtener(usuario: Usuario, pk: int) -> Aviso:
    avisos = Aviso.objects.for_user(usuario)
    if usuario.rol != Rol.DUENO:
        avisos = avisos.filter(pk__in=Recepcion.objects.for_user(usuario).values("aviso_id"))
    return get_object_or_404(avisos.select_related("pedido", "lote", "responsable"), pk=pk)


@login_required
@require_GET
@never_cache
def detalle(request: HttpRequest, pk: int) -> HttpResponse:
    usuario = cast(Usuario, request.user)
    aviso = _obtener(usuario, pk)
    internos = usuario.has_perm("notificaciones.atender")
    return render(
        request,
        "notificaciones/detalle.html",
        {
            "aviso": aviso,
            "clave": uuid4(),
            "enlace": enlace(aviso, usuario),
            "puede_atender": internos and aviso.requiere_atencion and aviso.estado != "resuelto",
            "eventos": aviso.eventos.order_by("-pk")[:50],
            # Motivos operativos/responsables no se entregan a clientes u operarios.
            "seguimientos": aviso.seguimientos.select_related("usuario").order_by("-pk")[:50]
            if internos
            else [],
            "ver_responsable": internos,
        },
    )


class AccionForm(forms.Form):
    accion = forms.ChoiceField(
        choices=[(s, s) for s in ("leer", "archivar", "atender", "resolver")]
    )
    version = forms.IntegerField(min_value=1)
    clave = forms.UUIDField(required=False)
    motivo = forms.CharField(max_length=200, required=False)


@login_required
@require_POST
@never_cache
def accion(request: HttpRequest, pk: int) -> HttpResponse:
    usuario = cast(Usuario, request.user)
    _obtener(usuario, pk)
    formulario = AccionForm(request.POST)
    if not formulario.is_valid():
        return HttpResponse("Acción no válida.", status=400)
    try:
        actuar(usuario=usuario, aviso_id=pk, **formulario.cleaned_data)
    except Aviso.DoesNotExist as error:
        raise Http404 from error
    except ValidationError as error:
        messages.error(request, " ".join(error.messages))
    else:
        messages.success(request, "Notificación actualizada.")
    return redirect("notificaciones:detalle", pk=pk)


@login_required
@require_GET
@never_cache
def resumen(request: HttpRequest) -> JsonResponse:
    recepciones = Recepcion.objects.for_user(request.user)
    datos = recepciones.aggregate(
        no_leidas=models.Count("pk", filter=models.Q(leida_version__lt=models.F("aviso__version"))),
        urgentes=models.Count(
            "pk",
            filter=models.Q(aviso__prioridad="critica", aviso__requiere_atencion=True)
            & ~models.Q(aviso__estado="resuelto"),
        ),
    )
    configuracion = ConfiguracionNotificaciones.objects.first()
    return JsonResponse(
        {
            "no_leidas": datos["no_leidas"],
            "urgentes": datos["urgentes"],
            "intervalo": configuracion.intervalo_segundos if configuracion else 30,
        }
    )


class ConfiguracionForm(forms.ModelForm):
    class Meta:
        model = ConfiguracionNotificaciones
        fields = (
            "intervalo_segundos",
            "merma_critica_unidades",
            "escalamiento_horas",
            "conservacion_dias",
        )
        labels = {
            "intervalo_segundos": "Actualizar contador cada (segundos)",
            "merma_critica_unidades": "Merma crítica desde (correas; vacío: revisión sin umbral)",
            "escalamiento_horas": "Escalar al vencer (horas; vacío: sin escalamiento automático)",
            "conservacion_dias": "Conservación acordada (días; no ejecuta purgas)",
        }


@login_required
@permission_required("notificaciones.configurar", raise_exception=True)
@require_http_methods(["GET", "POST"])
@never_cache
def configurar(request: HttpRequest) -> HttpResponse:
    instance = ConfiguracionNotificaciones.objects.first()
    formulario = ConfiguracionForm(request.POST or None, instance=instance)
    if request.method == "POST" and formulario.is_valid():
        with transaction.atomic():
            # Bloqueo común incluso cuando la fila de configuración todavía no existe.
            Usuario.objects.select_for_update().get(pk=cast(Usuario, request.user).pk)
            actual = ConfiguracionNotificaciones.objects.select_for_update().first()
            formulario.instance.pk = actual.pk if actual else 1
            fila = formulario.save()
            from apps.cuentas.services import registrar

            registrar(
                cast(Usuario, request.user),
                "configurar_notificaciones",
                fila,
                "Parámetros del centro",
            )
        messages.success(request, "Configuración guardada. No se eliminaron registros.")
        return redirect("notificaciones:configurar")
    return render(request, "notificaciones/configurar.html", {"formulario": formulario})
