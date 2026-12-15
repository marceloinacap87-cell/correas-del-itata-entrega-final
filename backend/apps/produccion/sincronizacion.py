"""Lotes operativos y sincronización idempotente de Taller."""

import hashlib
import json
from collections import defaultdict
from typing import Any, cast
from uuid import UUID

from django import forms
from django.contrib.auth.decorators import permission_required
from django.contrib.sessions.models import Session
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction
from django.db.models import Sum
from django.http import HttpRequest, HttpResponse, JsonResponse
from django.middleware.csrf import get_token
from django.shortcuts import render
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_POST, require_safe

from apps.catalogo.models import Material
from apps.catalogo.services import recetas_activas
from apps.cuentas.models import Usuario
from apps.planificacion.models import Estacion

from .avances import ESTADOS_CON_AVANCE, calcular_saldos, puede_operar_estacion, registrar_avance
from .defectos import registrar_defecto
from .models import (
    Conflicto,
    Defecto,
    EstadoProduccion,
    EventoTaller,
    Lote,
    RegistroAvance,
    ResolucionDefecto,
)
from .views_taller import AvanceForm, DefectoForm

PERMISO = "produccion.registrar_avance"


@require_safe
@never_cache
def lotes(request: HttpRequest) -> JsonResponse:
    if not request.user.has_perm(PERMISO):
        return JsonResponse({"detalle": "Inicia sesión en Taller."}, status=401)
    usuario = cast(Usuario, request.user)
    estaciones = list(Estacion.objects.filter(activa=True))
    asignadas = [e for e in estaciones if puede_operar_estacion(usuario, e)]
    actuales = (
        list(
            Lote.objects.filter(orden__pedido__estado__in=ESTADOS_CON_AVANCE)
            .exclude(estado=EstadoProduccion.TERMINADO)
            .select_related("orden", "linea_pedido__variante__producto")
        )
        if asignadas
        else []
    )
    ids = [lote.pk for lote in actuales]
    avances: dict[int, dict[tuple[int, str], int]] = defaultdict(dict)
    for fila in (
        RegistroAvance.objects.filter(lote_id__in=ids)
        .values("lote_id", "estacion_id", "tipo")
        .annotate(total=Sum("cantidad"))
    ):
        avances[fila["lote_id"]][fila["estacion_id"], fila["tipo"]] = fila["total"]
    descartes: dict[int, dict[int, int]] = defaultdict(dict)
    for descarte in (
        Defecto.objects.filter(lote_id__in=ids, resolucion=ResolucionDefecto.DESCARTAR)
        .values("lote_id", "estacion_id")
        .annotate(total=Sum("cantidad"))
    ):
        descartes[descarte["lote_id"]][descarte["estacion_id"]] = descarte["total"]
    recetas = recetas_activas(lote.linea_pedido.variante_id for lote in actuales)
    materiales = Material.objects.in_bulk(
        {c.material for componentes in recetas.values() for c in componentes}, field_name="codigo"
    )
    salida = []
    for lote in actuales:
        variante = lote.linea_pedido.variante
        saldos = calcular_saldos(lote.cantidad, estaciones, avances[lote.pk], descartes[lote.pk])
        salida.append(
            {
                "codigo": str(lote.codigo_qr),
                "nombre": f"{lote} · {variante}",
                "cantidad": lote.cantidad,
                "estaciones": [
                    {
                        "id": s.estacion.pk,
                        "nombre": s.estacion.nombre,
                        "por_iniciar": s.pendientes_de_inicio,
                        "en_curso": s.en_curso,
                        "terminadas": s.terminadas,
                        # Primera estación: recibe las descartadas para volver a cortarlas.
                        "primera": s.estacion.pk == estaciones[0].pk,
                        # Estación de corte: un descarte allí exige la merma medida.
                        "corte": s.estacion.pk
                        == (lote.orden.estacion_corte_id or estaciones[0].pk),
                    }
                    for s in saldos
                    if s.estacion in asignadas
                ],
                "materiales": [
                    {
                        "id": materiales[c.material].pk,
                        "nombre": str(materiales[c.material]),
                        "unidad": materiales[c.material].get_unidad_display(),
                    }
                    for c in recetas.get(variante.pk, [])
                    if c.material in materiales
                ],
            }
        )
    vence = (
        Session.objects.filter(session_key=request.session.session_key)
        .values_list("expire_date", flat=True)
        .first()
    )
    return JsonResponse(
        {
            "usuario": usuario.pk,
            "vence": (vence or request.session.get_expiry_date()).isoformat(),
            "csrf": get_token(request),
            "lotes": salida,
        }
    )


@transaction.atomic
def _aplicar(usuario: Usuario, clave: UUID, datos: dict[str, Any]) -> dict[str, str]:
    huella = hashlib.sha256(json.dumps(datos, sort_keys=True).encode()).hexdigest()
    try:
        ocurrido = forms.DateTimeField().clean(datos.get("ts_dispositivo"))
    except (TypeError, ValueError, ValidationError):
        ocurrido = None
    evento, creado = EventoTaller.objects.get_or_create(
        clave_cliente=clave,
        defaults={"usuario": usuario, "huella": huella, "ocurrido_dispositivo": ocurrido},
    )
    resultado = {"clave": str(clave)}
    if not creado:
        if evento.usuario_id != usuario.pk or evento.huella != huella:
            return {
                **resultado,
                "estado": "conflicto",
                "detalle": "La clave ya corresponde a otra operación.",
            }
        conflicto = Conflicto.objects.filter(evento=evento).first()
        if conflicto is not None:
            return {**resultado, "estado": "conflicto", "detalle": conflicto.detalle}
        return {**resultado, "estado": "duplicado"}
    lote = None
    try:
        if ocurrido is None:
            raise ValidationError("La hora del dispositivo no es válida.")
        if not isinstance(datos.get("codigo"), str) or any(
            isinstance(valor, (dict, list)) for valor in datos.values()
        ):
            raise ValidationError("Los datos del registro no son válidos.")
        codigo = forms.UUIDField().clean(datos.get("codigo"))
        lote = Lote.objects.filter(codigo_qr=codigo).first()
        if lote is None:
            raise ValidationError("El lote ya no está disponible.")
        defecto = datos.get("tipo") == "defecto"
        formulario = DefectoForm(datos) if defecto else AvanceForm(datos)
        if not formulario.is_valid():
            raise ValidationError("Los datos del registro no son válidos.")
        campos = formulario.cleaned_data
        if defecto:
            if RegistroAvance.objects.filter(clave_cliente=clave).exists():
                raise ValidationError("La clave ya corresponde a un avance.")
            registrar_defecto(
                usuario=usuario,
                codigo=codigo,
                estacion_id=campos["estacion"],
                causa=campos["causa"],
                cantidad=campos["cantidad"],
                resolucion=campos["resolucion"],
                clave=clave,
                material_id=campos["material"],
                merma=campos["merma"],
            )
        else:
            if Defecto.objects.filter(clave_cliente=clave).exists():
                raise ValidationError("La clave ya corresponde a un defecto.")
            registrar_avance(
                usuario=usuario,
                codigo=codigo,
                estacion_id=campos["estacion"],
                tipo=campos["tipo"],
                cantidad=campos["cantidad"],
                clave=clave,
            )
    except (PermissionDenied, ValidationError, Lote.DoesNotExist) as error:
        detalle = (
            "La estación no está activa o no está disponible para este usuario."
            if isinstance(error, PermissionDenied)
            else " ".join(error.messages)
            if isinstance(error, ValidationError)
            else "El lote ya no está disponible."
        )[:300]
        conflicto = Conflicto.objects.create(evento=evento, lote=lote, detalle=detalle)
        from apps.notificaciones.services import emitir

        emitir(
            clave=f"conflicto:{conflicto.pk}",
            tipo="conflicto",
            lote=lote,
            cuenta=usuario,
            origen=conflicto,
        )
        return {**resultado, "estado": "conflicto", "detalle": detalle}
    return {**resultado, "estado": "aplicado"}


@require_POST
@never_cache
def sincronizar(request: HttpRequest) -> JsonResponse:
    if not request.user.has_perm(PERMISO):
        return JsonResponse({"detalle": "Inicia sesión en Taller."}, status=401)
    usuario = cast(Usuario, request.user)
    if len(request.body) > 128_000:
        return JsonResponse({"detalle": "La solicitud supera el máximo permitido."}, status=400)
    try:
        datos = json.loads(request.body)
        if (
            not isinstance(datos, dict)
            or type(datos.get("usuario")) is not int
            or datos["usuario"] != usuario.pk
        ):
            return JsonResponse(
                {"detalle": "La cola pertenece a otra sesión de Taller."}, status=403
            )
        filas = datos["eventos"]
        if not isinstance(filas, list) or not 1 <= len(filas) <= 50:
            raise ValueError
        eventos = [(UUID(fila["clave"]), fila) for fila in filas if isinstance(fila, dict)]
        if len(eventos) != len(filas):
            raise ValueError
    except (AttributeError, KeyError, TypeError, ValueError):
        return JsonResponse({"detalle": "Envía hasta 50 eventos con claves válidas."}, status=400)
    return JsonResponse({"resultados": [_aplicar(usuario, clave, fila) for clave, fila in eventos]})


@permission_required("produccion.generar_orden", raise_exception=True)
@require_safe
def conflictos(request: HttpRequest) -> HttpResponse:
    registros = Conflicto.objects.select_related("evento__usuario", "lote").order_by("-pk")[:100]
    return render(request, "produccion/conflictos.html", {"conflictos": registros})
