"""Vistas generales: página de inicio y chequeo de salud para el monitoreo."""

import logging
import time
from typing import cast

from django.conf import settings
from django.contrib.auth.decorators import login_required, permission_required
from django.core.cache import cache
from django.core.exceptions import PermissionDenied
from django.core.paginator import Paginator
from django.db import connection
from django.db.models import Exists, OuterRef
from django.http import HttpRequest, HttpResponse, JsonResponse
from django.shortcuts import redirect, render
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_GET, require_safe

from apps.facturacion.facturable import despachos_facturables
from apps.flujo.bandejas import por_atender, roles_sin_responsable
from apps.planificacion.evaluacion import ESTADOS_SIMULABLES
from apps.tienda.conciliacion import pedidos_por_conciliar
from apps.ventas.models import Despacho, Pedido

from .models import Rol, Usuario
from .paneles import indicadores_del_mes, tarjetas_del_dia, tarjetas_por_decidir

logger = logging.getLogger(__name__)


def correo_bloqueado(request: HttpRequest) -> HttpResponse:
    """Reemplaza la pantalla de correos de allauth (/cuentas/email/).

    El correo es el identificador de ingreso: cambiarlo por esa vía no dejaba rastro en la
    bitácora (D-22). Si una persona cambia de correo, el dueño crea su cuenta nueva.
    """
    raise PermissionDenied("El correo de ingreso no se cambia desde aquí.")


@login_required
@never_cache
@require_safe
def inicio(request: HttpRequest) -> HttpResponse:
    """Primera pantalla de cada rol al ingresar (HU-75 a HU-77, D-47).

    La portada pública la llama para el equipo con sesión. El operario va al taller y los
    clientes a su cuenta o al portal; dueño y administración consultan sus paneles. La pantalla del
    taller es `produccion:escanear`: en línea muestra los lotes de sus estaciones y el lector
    de QR, sin precios ni clientes, y desde ahí se abre la PWA sin conexión (taller.html).
    """
    usuario = cast(Usuario, request.user)
    if request.GET.get("traspasos") == "1" and usuario.rol in (
        Rol.DUENO,
        Rol.JEFE_COMERCIAL,
        Rol.JEFE_BODEGA,
        Rol.JEFE_PRODUCCION,
        Rol.FINANZAS,
    ):
        return render(request, "paneles/_traspasos.html", {"traspasos": por_atender(usuario)})
    if usuario.rol == Rol.OPERARIO:
        return redirect("produccion:escanear")
    if usuario.rol == Rol.CONSUMIDOR:
        # Si pidió cuenta mayorista, Mi cuenta muestra el aviso de solicitud en revisión.
        return redirect("mi_cuenta")
    if usuario.rol == Rol.CLIENTE_EMPRESA:
        if usuario.has_perm("ventas.solicitar_pedido"):
            return redirect("portal:solicitar")
        return render(request, "inicio.html")
    if usuario.rol == Rol.DUENO:
        return render(
            request,
            "paneles/dueno.html",
            {
                "hoy": timezone.localdate(),
                "decisiones": tarjetas_por_decidir(usuario),
                "traspasos": por_atender(usuario),
                "indicadores": indicadores_del_mes(usuario),
                "secciones_sin_persona": [Rol(rol).label for rol in roles_sin_responsable()],
            },
        )
    if usuario.rol == Rol.ADMINISTRACION:
        return render(
            request,
            "paneles/administracion.html",
        )
    if usuario.rol == Rol.FINANZAS:
        return redirect("finanzas")
    if usuario.rol in (Rol.JEFE_BODEGA, Rol.JEFE_COMERCIAL, Rol.JEFE_PRODUCCION):
        pedidos_simulables = (
            Pedido.objects.for_user(usuario)
            .filter(estado__in=ESTADOS_SIMULABLES)
            .order_by("-numero")
            .values_list("numero", flat=True)[:10]
            if usuario.has_perm("planificacion.simular_urgencias")
            else ()
        )
        return render(
            request,
            "paneles/seccion.html",
            {
                "titulo": usuario.get_rol_display(),
                "traspasos": por_atender(usuario),
                "tareas": tarjetas_del_dia(usuario),
                "pedidos_simulables": pedidos_simulables,
            },
        )
    return render(request, "inicio.html")


@login_required
@never_cache
@require_safe
def decisiones(request: HttpRequest) -> HttpResponse:
    """Página aparte de las decisiones del dueño (CA-91.2), enlazada desde el menú.

    El panel muestra solo un resumen con el número de cada decisión; aquí van las tarjetas
    completas, con los primeros registros y el enlace a la pantalla donde se resuelve cada una.
    Cada tarjeta sigue exigiendo su propio permiso (`tarjetas_por_decidir`).
    """
    usuario = cast(Usuario, request.user)
    if usuario.rol != Rol.DUENO:
        raise PermissionDenied("Las decisiones son del dueño.")
    from apps.flujo.bandejas import roles_sin_responsable

    tarjetas = tarjetas_por_decidir(usuario)
    return render(
        request,
        "paneles/decisiones.html",
        {
            "pendientes": [t for t in tarjetas if t.pendiente],
            "al_dia": [t for t in tarjetas if not t.pendiente],
            "secciones_sin_persona": [Rol(rol).label for rol in roles_sin_responsable()],
        },
    )


@login_required
@permission_required("facturacion.gestionar_documentos", raise_exception=True)
@never_cache
@require_GET
def finanzas(request: HttpRequest) -> HttpResponse:
    usuario = cast(Usuario, request.user)
    pendientes = despachos_facturables(Despacho.objects.filter(pedido_id=OuterRef("pk")))
    pedidos = Pedido.objects.for_user(usuario).annotate(puede_emitir=Exists(pendientes))
    solo_conciliacion = request.GET.get("conciliar") == "1"
    listos = not solo_conciliacion and request.GET.get("emision") == "1"
    if solo_conciliacion:
        pedidos = pedidos_por_conciliar(pedidos)
    elif listos:
        pedidos = pedidos.filter(puede_emitir=True)
    return render(
        request,
        "paneles/finanzas.html",
        {
            "tareas": tarjetas_del_dia(usuario),
            "traspasos": por_atender(usuario),
            "pedidos": Paginator(
                pedidos.select_related("cliente").order_by("-numero"), 25
            ).get_page(request.GET.get("pagina")),
            "solo_conciliacion": solo_conciliacion,
            "listos": listos,
        },
    )


def _revisar_base_datos() -> bool:
    """Ejecuta una consulta mínima; registra el error y devuelve False si la base no responde."""
    try:
        with connection.cursor() as cursor:
            cursor.execute("SELECT 1")
            return cursor.fetchone() == (1,)
    except Exception:
        logger.exception("Salud: base de datos no disponible")
        return False


def _revisar_redis() -> bool | None:
    """Hace ping a Redis. Devuelve None si no está configurado (D-09), y eso cuenta como sano."""
    if not settings.REDIS_URL:
        return None
    try:
        import redis

        cliente = redis.Redis.from_url(settings.REDIS_URL, socket_timeout=2)
        return bool(cliente.ping())
    except Exception:
        logger.exception("Salud: Redis no disponible")
        return False


def _revisar_celery() -> bool | None:
    """Revisa el latido que el worker escribe cada minuto (tarea `apps.cuentas.tasks.latido`).

    Leer una clave del caché (Redis) es más barato y robusto que `app.control.ping`, que
    difunde un mensaje a todos los workers y espera el timeout completo en cada chequeo; el
    latido además prueba la cadena entera: beat programa, Redis encola y un worker ejecuta.
    Sin REDIS_URL (D-09, sin Celery real) devuelve None.
    """
    if not settings.REDIS_URL:
        return None
    from .tasks import CLAVE_LATIDO, LATIDO_MAXIMO_SEGUNDOS

    try:
        ultimo = cache.get(CLAVE_LATIDO)
    except Exception:
        logger.exception("Salud: no se pudo leer el latido de Celery")
        return False
    if not isinstance(ultimo, int | float) or time.time() - ultimo > LATIDO_MAXIMO_SEGUNDOS:
        logger.error("Salud: Celery sin latido reciente")
        return False
    return True


@never_cache
@require_GET
def salud(request: HttpRequest) -> JsonResponse:
    """Estado de la base de datos, Redis y Celery para el monitoreo externo.

    Con `?alcance=proceso` solo revisa la base de datos: es el chequeo del contenedor `web`
    (infra/compose.prod.yml), que no debe caer ni frenar el arranque de Nginx si el worker
    está detenido. No expone detalles internos.
    """
    estado: dict[str, bool | None] = {"base_datos": _revisar_base_datos()}
    if request.GET.get("alcance") != "proceso":
        estado["redis"] = _revisar_redis()
        estado["celery"] = _revisar_celery()
    sano = all(valor is not False for valor in estado.values())
    return JsonResponse(
        {"estado": "ok" if sano else "falla", **estado}, status=200 if sano else 503
    )
