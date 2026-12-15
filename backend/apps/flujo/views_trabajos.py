"""Vistas de la lista y ficha compartida de trabajos (HU-112)."""

from decimal import Decimal
from typing import Any, cast

from django import forms
from django.contrib.auth.decorators import login_required, permission_required
from django.core.exceptions import PermissionDenied
from django.core.paginator import Paginator
from django.http import HttpRequest, HttpResponse
from django.shortcuts import get_object_or_404, render
from django.views.decorators.http import require_safe

from apps.cuentas.models import Rol, Usuario
from apps.produccion.models import OrdenTrabajo
from apps.ventas.models import Pedido

from .documentos_operativos import boleta_operativa_disponible, ficha_operativa_disponible
from .etapas import Etapa, etapa_de
from .responsables import responsable_de
from .trabajos import (
    TIPOS_FECHA,
    acciones_habilitadas,
    documentos_tributarios_del_pedido,
    filtrar_por_etapa,
    filtrar_trabajos,
    proxima_accion,
    trabajos_visibles,
)
from .trazabilidad import linea_de_tiempo

POR_PAGINA = 25


class FiltroTrabajosForm(forms.Form):
    buscar = forms.CharField(
        label="Buscar",
        required=False,
        widget=forms.TextInput(attrs={"placeholder": "N° pedido o cliente"}),
    )
    etapa = forms.ChoiceField(
        label="Etapa",
        required=False,
        choices=[("", "Todas las etapas"), *Etapa.choices],
    )
    tipo_fecha = forms.ChoiceField(
        label="Filtrar fecha por",
        required=False,
        choices=TIPOS_FECHA,
        initial="creacion",
    )
    desde = forms.DateField(
        label="Desde",
        required=False,
        widget=forms.DateInput(attrs={"type": "date"}),
    )
    hasta = forms.DateField(
        label="Hasta",
        required=False,
        widget=forms.DateInput(attrs={"type": "date"}),
    )

    def clean(self) -> dict[str, Any]:
        datos = super().clean() or {}
        desde = datos.get("desde")
        hasta = datos.get("hasta")
        if desde and hasta and desde > hasta:
            self.add_error("hasta", "La fecha Hasta debe ser mayor o igual que Desde.")
        return datos


@login_required
@permission_required("flujo.ver_trabajos", raise_exception=True)
@require_safe
def lista_trabajos(request: HttpRequest) -> HttpResponse:
    """Lista compartida y filtrable de trabajos según el rol activo (CA-112.1 y CA-112.2)."""
    usuario = cast(Usuario, request.user)
    filtros = FiltroTrabajosForm(request.GET or None)
    qs = trabajos_visibles(usuario).select_related("cliente").order_by("-numero")

    etapa_codigo = ""
    if filtros.is_valid():
        datos = filtros.cleaned_data
        etapa_codigo = datos.get("etapa") or ""
        qs = filtrar_trabajos(
            qs,
            buscar=datos.get("buscar") or "",
            tipo_fecha=datos.get("tipo_fecha") or "creacion",
            desde=datos.get("desde"),
            hasta=datos.get("hasta"),
        )

    if etapa_codigo:
        # El filtro de etapa requiere evaluar etapa en lote (sin N+1) antes de paginar.
        pedidos_filtrados, mapa_etapas = filtrar_por_etapa(list(qs), etapa_codigo)
        pagina = Paginator(pedidos_filtrados, POR_PAGINA).get_page(request.GET.get("pagina"))
        filas_pagina = list(pagina.object_list)
    else:
        pagina = Paginator(qs, POR_PAGINA).get_page(request.GET.get("pagina"))
        filas_pagina = list(pagina.object_list)
        _, mapa_etapas = filtrar_por_etapa(filas_pagina, "")

    filas = [
        {
            "pedido": pedido,
            "etapa": mapa_etapas.get(pedido.pk),
            "seccion": (
                mapa_etapas[pedido.pk].rol_responsable.label
                if pedido.pk in mapa_etapas
                else "Cerrado"
            ),
        }
        for pedido in filas_pagina
    ]
    return render(
        request,
        "flujo/trabajos_lista.html",
        {
            "filas": filas,
            "page_obj": pagina,
            "filtros": filtros if filtros.is_bound else FiltroTrabajosForm(),
            "total_trabajos": pagina.paginator.count,
        },
    )


@login_required
@permission_required("flujo.ver_trabajos", raise_exception=True)
@require_safe
def ficha_trabajo(request: HttpRequest, numero: int) -> HttpResponse:
    """Ficha compartida de un trabajo con secciones y acciones por rol (CA-112.3 y CA-112.4)."""
    usuario = cast(Usuario, request.user)
    pedido = get_object_or_404(Pedido.objects.select_related("cliente"), numero=numero)
    if not usuario.has_perm("flujo.ver_ficha_trabajo", pedido):
        raise PermissionDenied

    es_operario = usuario.rol == Rol.OPERARIO
    es_admin = usuario.rol == Rol.ADMINISTRACION
    puede_ver_importes = usuario.has_perm("ventas.ver_importes")
    puede_ver_envio = usuario.has_perm("flujo.ver_datos_envio")
    puede_ver_ficha_doc = usuario.has_perm("flujo.ver_ficha_operativa", pedido)
    puede_ver_boleta_doc = usuario.has_perm("flujo.ver_boleta_operativa")

    lineas = list(pedido.lineas.select_related("variante__producto").order_by("id"))
    orden = (
        OrdenTrabajo.objects.filter(pedido_id=pedido.pk)
        .prefetch_related("lotes__linea_pedido__variante__producto")
        .first()
    )
    lotes = list(orden.lotes.all()) if orden is not None else []
    despachos = list(pedido.despachos.select_related("creado_por").order_by("fecha", "pk"))
    documentos_tributarios = documentos_tributarios_del_pedido(pedido) if not es_operario else []

    etapa_actual = etapa_de(pedido)
    responsable_etapa = responsable_de(etapa_actual.rol_responsable) if etapa_actual else None
    desc_proxima, seccion_proxima, accion_principal = proxima_accion(pedido, etapa_actual, usuario)
    acciones = acciones_habilitadas(pedido, orden, usuario)
    hitos = linea_de_tiempo(pedido, usuario)

    return render(
        request,
        "flujo/trabajo_ficha.html",
        {
            "pedido": pedido,
            "es_operario": es_operario,
            "es_admin": es_admin,
            "puede_ver_importes": puede_ver_importes,
            "puede_ver_envio": puede_ver_envio,
            "puede_ver_ficha_doc": puede_ver_ficha_doc and ficha_operativa_disponible(pedido),
            "puede_ver_boleta_doc": puede_ver_boleta_doc and boleta_operativa_disponible(pedido),
            "lineas": lineas,
            "total_correas": sum(linea.cantidad for linea in lineas),
            "total_neto": (
                sum((linea.subtotal for linea in lineas), Decimal("0"))
                if puede_ver_importes
                else None
            ),
            "orden": orden,
            "lotes": lotes,
            "despachos": despachos,
            "documentos_tributarios": documentos_tributarios,
            "etapa_actual": etapa_actual,
            "responsable_etapa": responsable_etapa,
            "desc_proxima": desc_proxima,
            "seccion_proxima": seccion_proxima,
            "accion_principal": accion_principal,
            "acciones": acciones,
            "hitos": hitos,
        },
    )
