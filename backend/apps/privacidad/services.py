"""Operaciones de privacidad: autorización y reglas siempre en el servidor."""

import hashlib
from datetime import timedelta

from allauth.account.models import EmailAddress
from allauth.socialaccount.models import SocialAccount, SocialToken
from django.conf import settings
from django.core import signing
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction
from django.utils import timezone
from django.utils.crypto import salted_hmac

from apps.cuentas.models import Usuario
from apps.cuentas.services import registrar
from apps.sitio.models import ConfiguracionSitio

from .models import (
    Aceptacion,
    AvisoCierre,
    BloqueoRestauracion,
    Cierre,
    Descarga,
    Evento,
    Politica,
    Solicitud,
)


def exigir_cliente(usuario):
    if not usuario.is_authenticated or not usuario.is_active or not usuario.es_cliente:
        raise PermissionDenied("Se requiere una cuenta de cliente activa.")


def exigir_gestor(usuario):
    if not usuario.has_perm("privacidad.gestionar"):
        raise PermissionDenied("No tienes permiso para gestionar privacidad.")


def vigente():
    consulta = Politica.objects.all()
    if not getattr(settings, "ES_DEMO_LOCAL", False):
        consulta = consulta.filter(es_demostracion=False)
    return consulta.first()


def token_politica(politica):
    return signing.dumps({"id": politica.pk, "huella": politica.huella}, salt="politica")


def validar_politica(token):
    try:
        datos = signing.loads(token, salt="politica", max_age=86400)
    except signing.BadSignature as error:
        raise ValidationError("Revisa la política vigente y vuelve a confirmar.") from error
    politica = vigente()
    if not politica or datos != {"id": politica.pk, "huella": politica.huella}:
        raise ValidationError("La política cambió. Revisa la nueva versión antes de continuar.")
    return politica


@transaction.atomic
def publicar(*, actor, version, texto, resumen, demostracion=False):
    exigir_gestor(actor)
    if demostracion and not getattr(settings, "ES_DEMO_LOCAL", False):
        raise ValidationError("Las políticas de ejemplo solo se publican en la base demo.")
    # La fila única serializa publicaciones y aceptaciones en PostgreSQL.
    configuracion = ConfiguracionSitio.vigente()
    ConfiguracionSitio.objects.select_for_update().get(pk=configuracion.pk)
    politica = Politica(
        version=version.strip(),
        texto=texto.strip(),
        resumen=resumen.strip(),
        huella=hashlib.sha256(texto.strip().encode()).hexdigest(),
        publicada_por=actor,
        es_demostracion=demostracion,
    )
    if not politica.texto or not politica.resumen:
        raise ValidationError("El texto y el resumen son obligatorios.")
    politica.full_clean()
    politica.save()
    registrar(actor, "publicar_privacidad", politica, "Versión publicada")
    return politica


@transaction.atomic
def aceptar(*, usuario, token, metodo):
    exigir_cliente(usuario)
    configuracion = ConfiguracionSitio.vigente()
    ConfiguracionSitio.objects.select_for_update().get(pk=configuracion.pk)
    politica = validar_politica(token)
    if metodo not in ("correo", "google", "cuenta"):
        raise ValidationError("Método de aceptación inválido.")
    fila, nueva = Aceptacion.objects.get_or_create(
        usuario=usuario, politica=politica, defaults={"metodo": metodo}
    )
    if nueva:
        registrar(usuario, "aceptar_privacidad", fila, "Aceptación de versión")
    return fila


@transaction.atomic
def solicitar(*, usuario, tipo, detalle, referencia):
    exigir_cliente(usuario)
    usuario = Usuario.objects.select_for_update().get(pk=usuario.pk)
    if tipo not in Solicitud.Tipo.values or not detalle.strip():
        raise ValidationError("Selecciona un derecho y explica tu solicitud.")
    previa = Solicitud.objects.filter(referencia=referencia).first()
    if previa:
        if previa.usuario_id != usuario.pk:
            raise PermissionDenied
        return previa
    dias = settings.PRIVACIDAD_PLAZO_DIAS
    solicitud = Solicitud(
        usuario=usuario,
        tipo=tipo,
        detalle=detalle.strip(),
        referencia=referencia,
        vence_en=timezone.localdate() + timedelta(days=dias) if dias > 0 else None,
    )
    solicitud.full_clean()
    solicitud.save()
    Evento.objects.create(solicitud=solicitud, actor=usuario, estado=solicitud.estado)
    registrar(usuario, "solicitar_derecho", solicitud, tipo)
    return solicitud


@transaction.atomic
def atender(*, actor, solicitud_id, version, estado, respuesta, verificar, vence_en):
    exigir_gestor(actor)
    fila = Solicitud.objects.select_for_update().get(pk=solicitud_id)
    if fila.version != version:
        raise ValidationError("La solicitud cambió; recarga antes de guardar.")
    if fila.estado in (Solicitud.Estado.RESUELTA, Solicitud.Estado.DENEGADA):
        raise ValidationError("La respuesta final no se modifica; registra una nueva solicitud.")
    if estado not in Solicitud.Estado.values or not vence_en:
        raise ValidationError("Define estado y vencimiento según la regla aplicable.")
    if verificar:
        fila.identidad_verificada_en = fila.identidad_verificada_en or timezone.now()
        fila.verificada_por = fila.verificada_por or actor
    if estado in (Solicitud.Estado.RESUELTA, Solicitud.Estado.DENEGADA):
        if not fila.identidad_verificada_en or not respuesta.strip():
            raise ValidationError("Verifica la identidad y fundamenta la respuesta final.")
        fila.resuelta_en = timezone.now()
    fila.estado, fila.respuesta, fila.vence_en = estado, respuesta.strip(), vence_en
    fila.responsable = actor
    fila.version += 1
    fila.full_clean()
    fila.save()
    Evento.objects.create(solicitud=fila, actor=actor, estado=estado, respuesta=fila.respuesta)
    registrar(actor, "atender_derecho", fila, estado)
    return fila


@transaction.atomic
def registrar_externa(*, actor, referencia, tipo, detalle, contacto_externo):
    exigir_gestor(actor)
    previa = Solicitud.objects.filter(referencia=referencia).first()
    if previa:
        return previa
    fila = Solicitud(
        referencia=referencia, tipo=tipo, detalle=detalle, contacto_externo=contacto_externo
    )
    fila.full_clean()
    fila.save()
    Evento.objects.create(solicitud=fila, actor=actor, estado=fila.estado)
    registrar(actor, "recibir_derecho_externo", fila, tipo)
    return fila


def datos_titular(usuario):
    """Lista positiva: excluye secretos, sesiones, notas internas y contactos de terceros."""
    exigir_cliente(usuario)
    from apps.tienda.models import EncargoTienda

    return {
        "generado_en": timezone.now().isoformat(),
        "cuenta": {
            "nombre": usuario.nombre,
            "correo": usuario.correo,
            "creada_en": usuario.date_joined.isoformat(),
            "mayoria_edad_declarada_en": (
                usuario.mayoria_edad_declarada_en.isoformat()
                if usuario.mayoria_edad_declarada_en
                else None
            ),
        },
        "google": list(
            SocialAccount.objects.filter(user=usuario, provider="google").values(
                "provider", "uid", "date_joined"
            )
        ),
        "aceptaciones": list(
            Aceptacion.objects.filter(usuario=usuario).values(
                "politica__version", "fecha", "metodo"
            )
        ),
        "solicitudes": list(
            Solicitud.objects.filter(usuario=usuario).values(
                "referencia", "tipo", "detalle", "estado", "respuesta"
            )
        ),
        "encargos": list(
            EncargoTienda.objects.filter(usuario=usuario).values(
                "pago__pedido__numero", "pago__pedido__estado", "correo", "telefono"
            )
        ),
        "nota": (
            "Exportación de datos de cuenta. Para acceso completo o portabilidad de otros "
            "datos, presenta una solicitud; se revisa titularidad y derechos de terceros."
        ),
    }


@transaction.atomic
def preparar_descarga(usuario):
    exigir_cliente(usuario)
    # Nunca persiste el contenido personal ni lo incorpora a la URL.
    return Descarga.objects.create(usuario=usuario, vence_en=timezone.now() + timedelta(minutes=10))


@transaction.atomic
def consumir_descarga(*, usuario, identificador):
    exigir_cliente(usuario)
    fila = (
        Descarga.objects.select_for_update()
        .filter(
            usuario=usuario,
            identificador=identificador,
            usada_en__isnull=True,
            vence_en__gt=timezone.now(),
        )
        .first()
    )
    if not fila:
        raise ValidationError("La descarga venció o ya fue utilizada.")
    datos = datos_titular(usuario)
    fila.usada_en = timezone.now()
    fila.save(update_fields=["usada_en"])
    registrar(usuario, "exportar_datos_cuenta", fila, "Entrega al titular")
    return datos


def huella_correo(correo):
    return salted_hmac("cuenta_cerrada", correo.strip().lower(), algorithm="sha256").hexdigest()


def correo_cerrado(correo):
    huella = huella_correo(correo)
    return (
        Cierre.objects.filter(huella_correo=huella).exists()
        or BloqueoRestauracion.objects.filter(huella_correo=huella).exists()
    )


def huella_google(uid):
    return salted_hmac("google_cerrado", str(uid), algorithm="sha256").hexdigest()


def google_cerrado(uid):
    # Compatible con SQLite local y PostgreSQL; solo recorre huellas, nunca perfiles.
    huella = huella_google(uid)
    return any(
        huella in identidades
        for modelo in (Cierre, BloqueoRestauracion)
        for identidades in modelo.objects.values_list("huellas_google", flat=True).iterator()
    )


@transaction.atomic
def desvincular_google(usuario):
    exigir_cliente(usuario)
    usuario = Usuario.objects.select_for_update().get(pk=usuario.pk)
    if (
        not usuario.has_usable_password()
        or not EmailAddress.objects.filter(
            user=usuario, email=usuario.correo, verified=True
        ).exists()
    ):
        raise ValidationError(
            "Antes de desconectar Google, establece una contraseña y verifica tu correo."
        )
    cuentas = SocialAccount.objects.filter(user=usuario, provider="google")
    SocialToken.objects.filter(account__in=cuentas).delete()
    cuentas.delete()
    registrar(usuario, "desvincular_google", usuario, "Acceso por correo verificado conservado")


@transaction.atomic
def cerrar(usuario):
    exigir_cliente(usuario)
    usuario = Usuario.objects.select_for_update().get(pk=usuario.pk)
    exigir_cliente(usuario)
    from apps.ventas.models import EstadoPedido, Pedido

    terminales = [EstadoPedido.ENTREGADO, EstadoPedido.CANCELADO, EstadoPedido.RECHAZADO]
    clientes = [pk for pk in (usuario.cliente_id, usuario.cliente_tienda_id) if pk]
    if Pedido.objects.filter(cliente_id__in=clientes).exclude(estado__in=terminales).exists():
        raise ValidationError(
            "Hay pedidos pendientes. Solicita el cierre desde tus derechos "
            "para revisar su resolución."
        )
    from apps.ventas.cobranza import saldos
    from apps.ventas.credito import ESTADOS_CON_CREDITO

    pedidos = (
        Pedido.objects.select_for_update()
        .filter(cliente_id__in=clientes, estado__in=ESTADOS_CON_CREDITO)
        .select_related("cliente")
        .prefetch_related("lineas", "pagos")
    )
    if any(saldos(pedido)[2] > 0 for pedido in pedidos):
        raise ValidationError(
            "Hay saldos pendientes. Solicita una revisión antes de cerrar la cuenta."
        )
    cierre = Cierre.objects.create(
        usuario=usuario,
        huella_correo=huella_correo(usuario.correo),
        huellas_google=[
            huella_google(uid)
            for uid in SocialAccount.objects.filter(user=usuario, provider="google").values_list(
                "uid", flat=True
            )
        ],
        motivo_conservacion=(
            "Pedidos, documentos y evidencia se conservan hasta resolver "
            "sus plazos y obligaciones aplicables."
        ),
    )
    aviso = AvisoCierre.objects.create(cierre=cierre, destinatario=usuario.correo)
    from .avisos import enviar_aviso

    transaction.on_commit(lambda: enviar_aviso(aviso.pk))
    registrar(usuario, "cerrar_cuenta_cliente", usuario, "Cierre confirmado por el titular")
    SocialToken.objects.filter(account__user=usuario).delete()
    SocialAccount.objects.filter(user=usuario).delete()
    EmailAddress.objects.filter(user=usuario).delete()
    Descarga.objects.filter(usuario=usuario).delete()
    usuario.nombre = "Cuenta cerrada"
    usuario.correo = f"cerrada-{usuario.pk}@cuentas.invalid"
    usuario.is_active = False
    usuario.version_sesion += 1
    usuario.set_unusable_password()
    usuario.save(update_fields=["nombre", "correo", "is_active", "version_sesion", "password"])
    # La huella permite respetar el cierre y evitar reabrir con el mismo Google.
