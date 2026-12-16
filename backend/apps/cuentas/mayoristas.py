"""Cuentas mayoristas: solicitud (HU-70) y decisión del dueño (HU-71).

Una cuenta de cliente pide ser mayorista con los datos de su empresa. Mientras la solicitud está
pendiente, la cuenta sigue siendo de consumidor: no ve precios mayoristas ni pide en el portal.
Al aprobar, el dueño crea o vincula el Cliente empresa (si el RUT ya existe, por ejemplo uno de
los 10 clientes del caso, se vincula a ese) y la cuenta pasa a cliente empresa con el servicio de
usuarios, que deja el cambio de rol en la bitácora. Todo ocurre en una transacción con la
solicitud y la cuenta bloqueadas, y repetir una decisión ya tomada no tiene efecto.
"""

import logging
from contextlib import suppress
from dataclasses import asdict
from decimal import Decimal
from typing import TYPE_CHECKING, Any
from urllib.parse import urlencode
from uuid import UUID

from django.conf import settings
from django.core.exceptions import PermissionDenied, ValidationError
from django.core.mail import send_mail
from django.db import IntegrityError, transaction
from django.db.models import QuerySet
from django.urls import reverse
from django.utils import timezone

from apps.integraciones.empresas_tributarias_demo import ficha_tributaria_demo
from apps.integraciones.tributario import ConsultaNoDisponible, obtener_verificador
from apps.ventas.models import Categoria, Cliente, TipoCliente
from apps.ventas.rut import normalizar_rut, rut_es_valido
from motores.admision import SituacionTributaria, evaluar

from .models import (
    ESTADOS_EN_VERIFICACION,
    ESTADOS_SOLICITUD_ABIERTA,
    MAX_MOTIVO,
    ActividadPermitida,
    ComentarioSolicitudMayorista,
    EstadoSolicitud,
    Rol,
    SolicitudMayorista,
    TipoNegocio,
    Usuario,
)
from .services import modificar_usuario, registrar

if TYPE_CHECKING:
    from apps.catalogo.models import Producto

logger = logging.getLogger(__name__)

CAMPOS_SOLICITUD = (
    "rut",
    "razon_social",
    "giro",
    "direccion",
    "comuna",
    "region",
    "telefono",
    "correo_facturacion",
    "contacto_nombre",
    "contacto_cargo",
    "volumen_mensual",
)


def solicitudes_pendientes() -> QuerySet[SolicitudMayorista]:
    """Solicitudes que esperan la decisión del dueño, de la más antigua a la más nueva.

    La usa la bandeja (/cuentas-mayoristas/) y puede usarla el panel del dueño (HU-77).
    """
    return (
        SolicitudMayorista.objects.filter(estado=EstadoSolicitud.PENDIENTE)
        .select_related("usuario")
        .order_by("creada_en", "id")
    )


def solicitud_pendiente_de(usuario: Any) -> SolicitudMayorista | None:
    """La solicitud pendiente de la cuenta, si tiene una."""
    if not getattr(usuario, "is_authenticated", False):
        return None
    return SolicitudMayorista.objects.filter(
        usuario_id=usuario.pk, estado__in=ESTADOS_SOLICITUD_ABIERTA
    ).first()


def destino_mayorista(usuario: Any, producto: "Producto") -> tuple[str, str]:
    """Destino del botón de la ficha según la cuenta y su solicitud."""
    if not usuario.is_authenticated:
        siguiente = reverse("sitio:producto", args=[producto.slug])
        return f"{reverse('ingreso_clientes')}?{urlencode({'next': siguiente})}", ""
    if usuario.rol == Rol.CLIENTE_EMPRESA and usuario.has_perm("ventas.solicitar_pedido"):
        return reverse("portal:precios", fragment=f"producto-{producto.slug}"), ""
    if usuario.rol != Rol.CONSUMIDOR or not usuario.has_perm("cuentas.solicitar_cuenta_mayorista"):
        return "", ""
    estado = (
        SolicitudMayorista.objects.filter(
            usuario=usuario,
            estado__in=(
                *ESTADOS_SOLICITUD_ABIERTA,
                EstadoSolicitud.RECHAZADA,
                EstadoSolicitud.NO_ADMITIDA,
            ),
        )
        .order_by("-creada_en", "-pk")
        .values_list("estado", flat=True)
        .first()
    )
    mensajes: dict[str, str] = {
        EstadoSolicitud.PENDIENTE: "Tu solicitud está en revisión.",
        EstadoSolicitud.RECHAZADA: "Revisa el resultado de tu solicitud.",
        EstadoSolicitud.NO_ADMITIDA: "Revisa el resultado de tu solicitud.",
        EstadoSolicitud.VERIFICANDO: "Estamos verificando tu solicitud.",
        EstadoSolicitud.VERIFICACION_PENDIENTE: "La verificación de tu solicitud está pendiente.",
    }
    return reverse("solicitud_mayorista"), mensajes.get(estado or "", "")


def cliente_con_rut(rut: str) -> Cliente | None:
    """Cliente ya registrado con el RUT de la solicitud (para vincularlo en vez de crear otro)."""
    return Cliente.objects.filter(rut=normalizar_rut(rut)).first()


def _url_absoluta(nombre: str, *args: Any) -> str:
    return f"https://{settings.DOMINIO_SITIO}{reverse(nombre, args=args)}"


def _enviar(asunto: str, cuerpo: str, destinatarios: list[str]) -> None:
    """Envía un aviso; una falla del correo no deshace la solicitud ni la decisión."""
    if not destinatarios:
        return
    try:
        send_mail(f"{settings.NOMBRE_SITIO}: {asunto}", cuerpo, None, destinatarios)
    except Exception:
        logger.exception("Cuentas mayoristas: no se pudo enviar el aviso '%s'", asunto)


def _avisar_duenos(solicitud: SolicitudMayorista) -> None:
    correos = list(
        Usuario.objects.filter(
            asignaciones_rol__rol=Rol.DUENO,
            asignaciones_rol__revocado_en__isnull=True,
            is_active=True,
        ).values_list("correo", flat=True)
    )
    _enviar(
        "nueva solicitud de cuenta mayorista",
        f"{solicitud.razon_social} pidió una cuenta mayorista "
        f"(volumen estimado: {solicitud.volumen_mensual} correas al mes).\n\n"
        f"Revísala en {_url_absoluta('solicitud_mayorista_detalle', solicitud.pk)}",
        correos,
    )


def _avisar_solicitante(solicitud: SolicitudMayorista) -> None:
    if solicitud.estado == EstadoSolicitud.APROBADA:
        asunto = "tu cuenta mayorista está aprobada"
        cuerpo = (
            f"Aprobamos la cuenta mayorista de {solicitud.razon_social}. Ya puedes armar tus "
            f"pedidos en el portal de empresas: {_url_absoluta('portal:solicitar')}"
        )
    else:
        asunto = "respuesta a tu solicitud de cuenta mayorista"
        cuerpo = (
            f"Revisamos la solicitud de cuenta mayorista de {solicitud.razon_social} y no pudimos "
            f"aprobarla. Motivo: {solicitud.motivo}\n\nPuedes seguir comprando al por menor en la "
            f"tienda o escribirnos para revisarla: {_url_absoluta('tienda:inicio')}"
        )
    _enviar(asunto, cuerpo, [solicitud.usuario.correo])


def crear_solicitud(*, usuario: Usuario, datos: dict[str, Any]) -> SolicitudMayorista:
    """Registra la solicitud de la cuenta (HU-70) y avisa al dueño.

    Solo una cuenta de consumidor la pide. Si ya tiene una pendiente, la devuelve sin crear otra
    (un doble envío no duplica). La cuenta no cambia de rol hasta que el dueño apruebe.
    """
    if usuario.rol != Rol.CONSUMIDOR or not usuario.has_perm("cuentas.solicitar_cuenta_mayorista"):
        raise PermissionDenied("Solo una cuenta de cliente al por menor solicita ser mayorista.")
    if not rut_es_valido(str(datos.get("rut", ""))):
        raise ValidationError("El RUT no es válido. Revise el número y el dígito verificador.")
    valores = {campo: datos[campo] for campo in CAMPOS_SOLICITUD}
    valores["rut"] = normalizar_rut(valores["rut"])
    tipo_negocio = datos.get("tipo_negocio")
    detalle_otro = (datos.get("tipo_negocio_otro") or "").strip()
    if tipo_negocio not in TipoNegocio.values:
        raise ValidationError("Selecciona el tipo de negocio.")
    if tipo_negocio == TipoNegocio.OTRO and not detalle_otro:
        raise ValidationError("Describe el tipo de negocio.")
    valores["contacto_nombre"] = valores["contacto_nombre"].strip()
    if not valores["contacto_nombre"]:
        raise ValidationError("Indica el nombre del representante o propietario.")
    valores.update(
        tipo_negocio=tipo_negocio,
        tipo_negocio_otro=detalle_otro if tipo_negocio == TipoNegocio.OTRO else "",
        sitio_web=datos.get("sitio_web") or "",
        redes=datos.get("redes") or "",
    )
    with transaction.atomic():
        usuario = Usuario.objects.select_for_update().get(pk=usuario.pk)
        if usuario.rol != Rol.CONSUMIDOR or not usuario.is_active:
            raise PermissionDenied("La cuenta ya no puede solicitar el acceso mayorista.")
        existente = solicitud_pendiente_de(usuario)
        if existente is not None:
            return existente
        if not datos.get("declara_mayoria_edad"):
            raise ValidationError("Debes declarar que tienes 18 años o más.")
        if usuario.mayoria_edad_declarada_en is None:
            usuario.mayoria_edad_declarada_en = timezone.now()
            usuario.save(update_fields=["mayoria_edad_declarada_en"])
        solicitud = SolicitudMayorista(
            usuario=usuario,
            terminos_aceptados_en=timezone.now(),
            estado=EstadoSolicitud.VERIFICANDO,
            **valores,
        )
        solicitud.full_clean()
        try:
            with transaction.atomic():
                solicitud.save()
        except IntegrityError:  # Otra petición la creó entre la consulta y el guardado.
            existente = solicitud_pendiente_de(usuario)
            if existente is None:
                raise
            return existente
        registrar(usuario, "solicitar_cuenta_mayorista", solicitud, "Solicitud desde el sitio")
        if settings.VERIFICADOR_TRIBUTARIO != "simulado":
            from .tasks import verificar_solicitud

            transaction.on_commit(lambda: verificar_solicitud.delay(solicitud.pk), robust=True)
    if settings.VERIFICADOR_TRIBUTARIO == "simulado":
        # El adaptador de demostración es local y determinista.
        with suppress(ConsultaNoDisponible):
            verificar_admision(solicitud.pk)
        solicitud.refresh_from_db()
    return solicitud


def verificar_admision(solicitud_id: int) -> None:
    solicitud = SolicitudMayorista.objects.get(pk=solicitud_id)
    if solicitud.estado not in ESTADOS_EN_VERIFICACION:
        return
    fuente = "sin configurar"
    try:
        if rut_es_valido(solicitud.rut):
            verificador = obtener_verificador()
            fuente = verificador.fuente
            situacion = verificador.consultar(solicitud.rut)
        else:
            situacion = SituacionTributaria(False, False)
    except ConsultaNoDisponible:
        with transaction.atomic():
            bloqueada = _bloquear(solicitud_id)
            if bloqueada.estado in ESTADOS_EN_VERIFICACION:
                anterior = bloqueada.estado
                bloqueada.estado = EstadoSolicitud.VERIFICACION_PENDIENTE
                bloqueada.verificacion = {
                    "fuente": fuente,
                    "fecha": timezone.now().isoformat(),
                    "error_tecnico": True,
                }
                bloqueada.save(update_fields=["estado", "verificacion"])
                if anterior != bloqueada.estado:
                    registrar(
                        None,
                        "verificacion_mayorista_pendiente",
                        bloqueada,
                        "Consulta no disponible",
                    )
        raise

    with transaction.atomic():
        bloqueada = _bloquear(solicitud_id)
        if bloqueada.estado not in ESTADOS_EN_VERIFICACION:
            return
        permitidas = set(
            ActividadPermitida.objects.filter(activa=True).values_list("codigo", flat=True)
        )
        resultado = evaluar(bloqueada.rut, situacion, permitidas)
        bloqueada.verificacion = {
            "fuente": fuente,
            "fecha": timezone.now().isoformat(),
            "reglas": [asdict(regla) for regla in resultado.reglas],
            "actividades": situacion.actividades,
            "inicio_actividades": situacion.inicio_actividades,
            "vigente": situacion.vigente,
        }
        if fuente == "simulado":
            ficha_demo = ficha_tributaria_demo(bloqueada.rut)
            if ficha_demo is not None:
                bloqueada.verificacion["ficha_demo"] = ficha_demo
        bloqueada.estado = (
            EstadoSolicitud.PENDIENTE if resultado.admitida else EstadoSolicitud.NO_ADMITIDA
        )
        bloqueada.motivo = " ".join(resultado.motivos)[:MAX_MOTIVO]
        bloqueada.save(update_fields=["estado", "motivo", "verificacion"])
        accion = (
            "admitir_solicitud_mayorista"
            if resultado.admitida
            else "no_admitir_solicitud_mayorista"
        )
        registrar(None, accion, bloqueada, bloqueada.motivo or "Verificación completada")
    if resultado.admitida:
        _avisar_duenos(bloqueada)


@transaction.atomic
def comentar_solicitud(actor: Usuario, solicitud_id: int, texto: str, clave: UUID) -> None:
    if not actor.has_perm("cuentas.revisar_solicitud_mayorista"):
        raise PermissionDenied
    solicitud = _bloquear(solicitud_id)
    texto = texto.strip()
    if not 1 <= len(texto) <= MAX_MOTIVO:
        raise ValidationError("Indica un comentario de hasta 200 caracteres.")
    if solicitud.estado not in ESTADOS_SOLICITUD_ABIERTA:
        raise ValidationError("La solicitud ya no está en revisión.")
    comentario, creado = ComentarioSolicitudMayorista.objects.get_or_create(
        clave=clave, defaults={"solicitud": solicitud, "usuario": actor, "texto": texto}
    )
    if (comentario.solicitud_id, comentario.usuario_id, comentario.texto) != (
        solicitud.pk,
        actor.pk,
        texto,
    ):
        raise ValidationError("La clave ya se utilizó en otro comentario.")
    if creado:
        registrar(actor, "comentar_solicitud_mayorista", solicitud, texto)


def _exigir_dueno(actor: Usuario) -> None:
    if not actor.has_perm("cuentas.decidir_solicitud_mayorista"):
        raise PermissionDenied("Solo el dueño decide las cuentas mayoristas.")


def _bloquear(solicitud_id: int) -> SolicitudMayorista:
    return SolicitudMayorista.objects.select_for_update().get(pk=solicitud_id)


def aprobar_solicitud(
    *,
    actor: Usuario,
    solicitud_id: int,
    categoria: str,
    plazo_pago_dias: int,
    cupo_credito: Decimal,
    vincular: bool = False,
    motivo: str = "",
) -> SolicitudMayorista:
    """Aprueba: crea o vincula el Cliente empresa y cambia la cuenta a cliente empresa (HU-71).

    Si el RUT ya es de un cliente empresa, solo se vincula cuando `vincular` lo confirma; así el
    dueño ve a qué cliente existente queda asociada la cuenta. Las condiciones (categoría, plazo y
    cupo) se aplican al cliente. Repetir la aprobación devuelve la solicitud sin cambios.
    """
    _exigir_dueno(actor)
    if categoria not in Categoria.values:
        raise ValidationError("Elige la categoría A, B o C.")
    if plazo_pago_dias < 0 or cupo_credito < 0:
        raise ValidationError("El plazo y el cupo no pueden ser negativos.")
    motivo = (motivo or "").strip()[:MAX_MOTIVO]
    with transaction.atomic():
        solicitud = _bloquear(solicitud_id)
        if solicitud.estado == EstadoSolicitud.APROBADA:
            return solicitud
        if solicitud.estado != EstadoSolicitud.PENDIENTE:
            raise ValidationError("La solicitud ya fue rechazada.")
        usuario = Usuario.objects.select_for_update().get(pk=solicitud.usuario_id)
        if not usuario.is_active or usuario.rol != Rol.CONSUMIDOR:
            raise ValidationError(
                "La cuenta ya no es de un cliente al por menor activo: revísala en Usuarios."
            )
        cliente = Cliente.objects.select_for_update().filter(rut=solicitud.rut).first()
        condiciones = {
            "categoria": categoria,
            "plazo_pago_dias": plazo_pago_dias,
            "cupo_credito": cupo_credito,
        }
        if cliente is not None:
            if cliente.tipo != TipoCliente.EMPRESA:
                raise ValidationError(
                    "El RUT pertenece a un cliente consumidor: revisa el cliente antes de aprobar."
                )
            if not vincular:
                raise ValidationError(
                    f"El RUT ya pertenece a {cliente}. Confirma que la cuenta se vincula a ese "
                    "cliente."
                )
            for campo, valor in condiciones.items():
                setattr(cliente, campo, valor)
            cliente.full_clean()
            cliente.save(update_fields=list(condiciones))
            registrar(
                actor,
                "vincular_cliente_mayorista",
                cliente,
                f"Solicitud mayorista N° {solicitud.pk}: categoría {categoria}, "
                f"{plazo_pago_dias} días, cupo ${int(cupo_credito)}",
            )
        else:
            cliente = Cliente(
                tipo=TipoCliente.EMPRESA,
                rut=solicitud.rut,
                razon_social=solicitud.razon_social,
                giro=solicitud.giro,
                direccion=solicitud.direccion,
                ciudad=solicitud.comuna,
                correo_contacto=solicitud.correo_facturacion,
                telefono=solicitud.telefono,
                **condiciones,
            )
            cliente.full_clean()
            cliente.save()
            registrar(
                actor,
                "crear_cliente_mayorista",
                cliente,
                f"Solicitud mayorista N° {solicitud.pk}: categoría {categoria}, "
                f"{plazo_pago_dias} días, cupo ${int(cupo_credito)}",
            )
        modificar_usuario(
            actor=actor,
            usuario=usuario,
            nombre=usuario.nombre,
            rol=Rol.CLIENTE_EMPRESA,
            cliente=cliente,
            motivo=f"Cuenta mayorista aprobada (solicitud N° {solicitud.pk})",
        )
        solicitud.estado = EstadoSolicitud.APROBADA
        solicitud.cliente = cliente
        solicitud.decidida_por = actor
        solicitud.decidida_en = timezone.now()
        solicitud.motivo = motivo
        solicitud.save(update_fields=["estado", "cliente", "decidida_por", "decidida_en", "motivo"])
        registrar(actor, "aprobar_solicitud_mayorista", solicitud, motivo or "Aprobada")
    _avisar_solicitante(solicitud)
    return solicitud


def rechazar_solicitud(*, actor: Usuario, solicitud_id: int, motivo: str) -> SolicitudMayorista:
    """Rechaza con motivo obligatorio (HU-71). La cuenta sigue como consumidor."""
    _exigir_dueno(actor)
    motivo = (motivo or "").strip()
    if not motivo:
        raise ValidationError("Indica el motivo del rechazo: se le informa al solicitante.")
    motivo = motivo[:MAX_MOTIVO]
    with transaction.atomic():
        solicitud = _bloquear(solicitud_id)
        if solicitud.estado == EstadoSolicitud.RECHAZADA:
            return solicitud
        if solicitud.estado != EstadoSolicitud.PENDIENTE:
            raise ValidationError("La solicitud ya fue aprobada.")
        solicitud.estado = EstadoSolicitud.RECHAZADA
        solicitud.decidida_por = actor
        solicitud.decidida_en = timezone.now()
        solicitud.motivo = motivo
        solicitud.save(update_fields=["estado", "decidida_por", "decidida_en", "motivo"])
        registrar(actor, "rechazar_solicitud_mayorista", solicitud, motivo)
    _avisar_solicitante(solicitud)
    return solicitud
