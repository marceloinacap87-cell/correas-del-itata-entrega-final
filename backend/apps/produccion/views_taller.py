"""Pantalla en línea del taller. La cola sin conexión se integra en HU-41 y HU-42."""

from typing import cast
from uuid import UUID, uuid4

from csp.decorators import csp_update
from django import forms
from django.contrib import messages
from django.contrib.auth.decorators import login_required, permission_required
from django.core.exceptions import PermissionDenied, ValidationError
from django.http import Http404, HttpRequest, HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_http_methods, require_safe

from apps.catalogo.models import Material
from apps.cuentas.models import Rol, Usuario
from apps.planificacion.models import Estacion

from .avances import (
    ESTADOS_CON_AVANCE,
    completar_orden,
    puede_operar_estacion,
    registrar_avance,
    registrar_trabajo_realizado,
    saldos_lote,
)
from .defectos import materiales_para_merma, registrar_defecto
from .models import EstadoProduccion, Lote, ResolucionDefecto, TipoAvance
from .taller import lotes_del_operario

__all__ = ["lotes_del_operario"]

PERMISO = "produccion.registrar_avance"
TRABAJO_REALIZADO = "trabajo_realizado"


class BuscarLoteForm(forms.Form):
    codigo = forms.UUIDField(label="Código del lote")


class CompletarOrdenForm(forms.Form):
    clave = forms.UUIDField()


class AvanceForm(forms.Form):
    estacion = forms.IntegerField(min_value=1)
    tipo = forms.ChoiceField(
        choices=[*TipoAvance.choices, (TRABAJO_REALIZADO, "Trabajo realizado")]
    )
    cantidad = forms.IntegerField(min_value=1)
    clave = forms.UUIDField()


class DefectoForm(forms.Form):
    estacion = forms.IntegerField(min_value=1)
    causa = forms.CharField(max_length=50)
    cantidad = forms.IntegerField(min_value=1)
    resolucion = forms.ChoiceField(choices=ResolucionDefecto.choices)
    material = forms.IntegerField(min_value=1, required=False)
    merma = forms.DecimalField(max_digits=12, decimal_places=2, required=False)
    clave = forms.UUIDField()


@login_required
@permission_required(PERMISO, raise_exception=True)
@require_safe
@never_cache
@csp_update({"script-src": ["'wasm-unsafe-eval'"]})
def escanear(request: HttpRequest) -> HttpResponse:
    formulario = BuscarLoteForm(request.GET or None)
    if formulario.is_valid():
        return redirect("produccion:taller_lote", codigo=formulario.cleaned_data["codigo"])
    plantilla = (
        "produccion/_lotes_pendientes.html"
        if request.GET.get("traspasos") == "1"
        else "produccion/taller_escanear.html"
    )
    return render(
        request,
        plantilla,
        {
            "formulario": formulario,
            "lotes_asignados": lotes_del_operario(cast(Usuario, request.user)),
        },
    )


@login_required
@permission_required(PERMISO, raise_exception=True)
@require_http_methods(["GET", "POST"])
def taller_lote(request: HttpRequest, codigo: UUID) -> HttpResponse:
    usuario = cast(Usuario, request.user)
    estaciones = list(Estacion.objects.filter(activa=True))
    if not any(puede_operar_estacion(usuario, e) for e in estaciones):
        raise PermissionDenied
    lote = get_object_or_404(
        Lote.objects.select_related("orden__pedido", "linea_pedido__variante__producto"),
        codigo_qr=codigo,
    )
    if request.method == "POST":
        accion = request.POST.get("accion", "")
        formularios = {"defecto": DefectoForm, "completar_orden": CompletarOrdenForm}
        formulario = formularios.get(accion, AvanceForm)(request.POST)
        if formulario.is_valid():
            datos = formulario.cleaned_data
            try:
                if accion == "completar_orden":
                    completar_orden(usuario=usuario, codigo=codigo, clave=datos["clave"])
                elif accion == "defecto":
                    registrar_defecto(
                        usuario=usuario,
                        codigo=codigo,
                        estacion_id=datos["estacion"],
                        causa=datos["causa"],
                        cantidad=datos["cantidad"],
                        resolucion=datos["resolucion"],
                        clave=datos["clave"],
                        material_id=datos["material"],
                        merma=datos["merma"],
                    )
                elif datos["tipo"] == TRABAJO_REALIZADO:
                    registrar_trabajo_realizado(
                        usuario=usuario,
                        codigo=codigo,
                        estacion_id=datos["estacion"],
                        cantidad=datos["cantidad"],
                        clave=datos["clave"],
                    )
                else:
                    registrar_avance(
                        usuario=usuario,
                        codigo=codigo,
                        estacion_id=datos["estacion"],
                        tipo=datos["tipo"],
                        cantidad=datos["cantidad"],
                        clave=datos["clave"],
                    )
            except Lote.DoesNotExist as error:
                raise Http404 from error
            except ValidationError as error:
                messages.error(request, " ".join(error.messages))
            else:
                mensajes = {
                    "completar_orden": "Producción de la orden completada.",
                    "defecto": "Defecto registrado.",
                }
                messages.success(request, mensajes.get(accion, "Avance registrado."))
        else:
            messages.error(request, "Revisa los datos y las cantidades del registro.")
        return redirect("produccion:taller_lote", codigo=codigo)
    admite_avances = (
        lote.orden.pedido.estado in ESTADOS_CON_AVANCE and lote.estado != EstadoProduccion.TERMINADO
    )
    filas = []
    for saldo in saldos_lote(lote, estaciones):
        asignada = puede_operar_estacion(usuario, saldo.estacion)
        acciones = (
            (TipoAvance.INICIO, "Registrar inicio", saldo.pendientes_de_inicio),
            (TipoAvance.TERMINO, "Registrar término", saldo.en_curso),
            (TRABAJO_REALIZADO, "Registrar trabajo ya realizado", saldo.pendientes_de_inicio),
        )
        filas.append(
            {
                "saldo": saldo,
                "asignada": asignada,
                "acciones": [
                    (tipo, nombre, limite if admite_avances else 0, uuid4())
                    for tipo, nombre, limite in acciones
                ]
                if asignada
                else (),
                "clave_defecto": uuid4(),
                "puede_registrar_defecto": asignada and admite_avances and saldo.en_curso > 0,
            }
        )
    puede_ver_corte = bool(estaciones and puede_operar_estacion(usuario, estaciones[0]))
    corte_id = lote.orden.estacion_corte_id or (estaciones[0].pk if estaciones else None)
    return render(
        request,
        "produccion/taller_lote.html",
        {
            "lote": lote,
            "filas": filas,
            "clave_completar": (
                uuid4()
                if usuario.rol == Rol.OPERARIO
                and lote.orden.pedido.estado in ESTADOS_CON_AVANCE
                and lote.orden.estado != EstadoProduccion.TERMINADO
                else None
            ),
            "puede_ver_corte": puede_ver_corte,
            "corte_id": corte_id,
            "puede_retazo": any(
                e.pk == corte_id and puede_operar_estacion(usuario, e) for e in estaciones
            ),
            "materiales_merma": (
                Material.objects.filter(codigo__in=materiales_para_merma(lote)).order_by("codigo")
                if any(fila["puede_registrar_defecto"] for fila in filas)
                else []
            ),
            "defectos": lote.defectos.filter(
                estacion_id__in=[e.pk for e in estaciones if puede_operar_estacion(usuario, e)]
            )
            .select_related("estacion")
            .order_by("-pk"),
        },
    )
