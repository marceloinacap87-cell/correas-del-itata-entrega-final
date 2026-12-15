"""Documentos y correcciones de las entregas de un pedido interno."""

from uuid import uuid4

from django import forms
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import ObjectDoesNotExist, PermissionDenied, ValidationError
from django.http import Http404, HttpRequest, HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_http_methods

from apps.cuentas.models import Bitacora, Usuario
from apps.produccion.models import RecepcionLote
from apps.ventas.models import Pedido, ValidacionDespacho
from apps.ventas.rut import normalizar_rut, validar_rut

from .documentos import (
    conciliar_documento,
    lineas_entrega,
    montos_entrega,
    reintentar_documento,
    solicitar_documento,
)
from .facturable import es_facturable
from .models import TipoDocumento


class DocumentoForm(forms.Form):
    clave = forms.UUIDField()
    despacho = forms.IntegerField(min_value=1)
    original = forms.IntegerField(min_value=1, required=False)
    tipo = forms.TypedChoiceField(
        choices=[(t.value, t.label) for t in (TipoDocumento.CREDITO, TipoDocumento.DEBITO)],
        coerce=int,
        empty_value=None,
        required=False,
    )
    monto = forms.IntegerField(min_value=1, max_value=9_999_999_999, required=False)
    motivo = forms.CharField(max_length=90, required=False)


class GuiaForm(forms.Form):
    direccion = forms.CharField(label="Dirección efectiva de destino", max_length=70)
    comuna = forms.CharField(label="Comuna de destino", max_length=20)
    transportista = forms.CharField(
        label="RUT del transportista", max_length=12, validators=[validar_rut]
    )
    rut_chofer = forms.CharField(label="RUT del chofer", max_length=12, validators=[validar_rut])
    nombre_chofer = forms.CharField(max_length=30)
    patente = forms.CharField(
        max_length=8, required=False, help_text="En blanco se informa como desconocida."
    )
    clave = forms.UUIDField(widget=forms.HiddenInput, initial=uuid4)


@login_required
@require_http_methods(["GET", "POST"])
def guia(request: HttpRequest, numero: int, despacho_id: int) -> HttpResponse:
    usuario = request.user
    if not isinstance(usuario, Usuario) or not usuario.has_perm("facturacion.gestionar_documentos"):
        raise PermissionDenied
    pedido = get_object_or_404(
        Pedido.objects.for_user(usuario).select_related("cliente"), numero=numero
    )
    despacho = get_object_or_404(pedido.despachos, pk=despacho_id)
    formulario = GuiaForm(
        request.POST or None,
        initial={
            "direccion": pedido.cliente.direccion,
            "comuna": pedido.cliente.ciudad,
        },
    )
    if request.method == "POST" and formulario.is_valid():
        datos = formulario.cleaned_data
        transporte = {
            "DirDest": datos["direccion"],
            "CmnaDest": datos["comuna"],
            "RUTTrans": normalizar_rut(datos["transportista"]),
            "Chofer": {
                "RUTChofer": normalizar_rut(datos["rut_chofer"]),
                "NombreChofer": datos["nombre_chofer"],
            },
            "Patente": datos["patente"].upper() or "SIN DATO",
        }
        try:
            solicitar_documento(
                usuario,
                numero,
                despacho_id=despacho_id,
                clave=datos["clave"],
                tipo=TipoDocumento.GUIA,
                transporte=transporte,
            )
        except ValidationError as error:
            formulario.add_error(None, error)
        else:
            return redirect("ventas:documentos", numero=numero)
    return render(
        request,
        "operacion.html",
        {
            "titulo": f"Guía de despacho {despacho.pk}",
            "formulario": formulario,
            "volver": reverse("ventas:documentos", args=[numero]),
        },
    )


@login_required
@require_http_methods(["GET", "POST"])
def documentos(request: HttpRequest, numero: int) -> HttpResponse:
    usuario = request.user
    if not isinstance(usuario, Usuario) or not usuario.has_perm("facturacion.gestionar_documentos"):
        raise PermissionDenied
    pedido = get_object_or_404(Pedido.objects.for_user(usuario), numero=numero)
    if not usuario.has_perm("ventas.ver_pedido", pedido):
        raise PermissionDenied
    if request.method == "POST":
        formulario = DocumentoForm(request.POST)
        accion = request.POST.get("accion")
        try:
            if accion in ("reintentar", "conciliar"):
                documento_id = forms.IntegerField(min_value=1).clean(request.POST.get("documento"))
                operacion = reintentar_documento if accion == "reintentar" else conciliar_documento
                operacion(usuario, numero, documento_id)
            elif accion == "solicitar" and formulario.is_valid():
                datos = formulario.cleaned_data
                solicitar_documento(
                    usuario,
                    numero,
                    despacho_id=datos["despacho"],
                    clave=datos["clave"],
                    tipo=datos["tipo"],
                    original_id=datos["original"],
                    monto=datos["monto"] or 0,
                    motivo=datos["motivo"],
                )
            else:
                raise ValidationError("Revisa los datos del documento.")
        except ValidationError as error:
            for mensaje in error.messages:
                messages.error(request, mensaje)
        except ObjectDoesNotExist as error:
            raise Http404 from error
        else:
            messages.success(request, "Solicitud registrada. Puedes consultar su estado aquí.")
        return redirect("ventas:documentos", numero=numero)
    entregas = list(
        pedido.despachos.select_related("creado_por").prefetch_related(
            "documentos", "vinculos_documentales__documento", "lineas__lote"
        )
    )
    despacho_ids = [e.pk for e in entregas]
    lote_ids = {
        linea.lote_id for e in entregas for linea in e.lineas.all() if linea.lote_id is not None
    }
    recepciones_por_lote: dict[int, RecepcionLote] = {}
    if lote_ids:
        for rec in (
            RecepcionLote.objects.filter(lote_id__in=lote_ids)
            .select_related("usuario")
            .order_by("creada_en", "pk")
        ):
            recepciones_por_lote[rec.lote_id] = rec
    resoluciones: dict[int, Bitacora] = {}
    if despacho_ids:
        for entrada in (
            Bitacora.objects.filter(
                entidad="ventas.despacho",
                entidad_id__in=despacho_ids,
                accion="resolver_despacho",
            )
            .select_related("usuario")
            .order_by("creado_en", "pk")
        ):
            resoluciones[int(entrada.entidad_id)] = entrada

    filas = []
    for entrega in entregas:
        recepcion_bodega = next(
            (
                recepciones_por_lote[linea.lote_id]
                for linea in entrega.lineas.all()
                if linea.lote_id in recepciones_por_lote
            ),
            None,
        )
        if recepcion_bodega is not None:
            resp_bodega = str(recepcion_bodega.usuario.nombre or recepcion_bodega.usuario.correo)
            texto_recepcion = (
                f"Recepción en bodega confirmada por {resp_bodega} "
                f"({timezone.localtime(recepcion_bodega.creada_en):%d-%m-%Y %H:%M})"
            )
        elif entrega.validacion == ValidacionDespacho.MIGRACION:
            texto_recepcion = "Recepción validada por migración histórica"
        elif entrega.validacion == ValidacionDespacho.RECEPCION:
            texto_recepcion = "Recepción de bodega verificada al despachar"
        else:
            texto_recepcion = "Sin recepción de bodega validada"

        res_bit = resoluciones.get(entrega.pk)
        autor_entrega = res_bit.usuario if res_bit and res_bit.usuario else entrega.creado_por
        nombre_entrega = (
            str(autor_entrega.nombre or autor_entrega.correo) if autor_entrega else "Sin registrar"
        )
        docs_por_id = {doc.pk: doc for doc in entrega.documentos.all()}
        for vinculo in entrega.vinculos_documentales.all():
            docs_por_id.setdefault(vinculo.documento_id, vinculo.documento)
        documentos_entrega = sorted(docs_por_id.values(), key=lambda d: (d.fecha_emision, d.pk))
        filas.append(
            {
                "entrega": entrega,
                "documentos": documentos_entrega,
                "puede_facturar": es_facturable(entrega),
                "texto_recepcion": texto_recepcion,
                "responsable_entrega": nombre_entrega,
                "montos": montos_entrega(pedido.cliente, lineas_entrega(entrega)),
                "clave_base": uuid4(),
                "clave_nota": uuid4(),
            }
        )
    return render(
        request,
        "facturacion/documentos.html",
        {"pedido": pedido, "filas": filas, "clave_envio": uuid4()},
    )
