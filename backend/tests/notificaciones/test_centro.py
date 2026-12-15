"""HU-81: referencia de aislamiento, entrega durable y atención independiente de lectura."""

from uuid import uuid4

import pytest
from django.core.exceptions import ValidationError
from django.db import transaction
from django.urls import reverse

from apps.cuentas.models import Rol
from apps.cuentas.services import registrar
from apps.notificaciones.models import Aviso, EventoNotificacion, Recepcion
from apps.notificaciones.services import actuar, emitir, procesar_pendientes
from apps.ventas.models import Canal, Pedido

pytestmark = pytest.mark.django_db


@pytest.fixture
def pedido(empresa, administracion):
    return Pedido.objects.create(
        numero=901, cliente=empresa, canal=Canal.PORTAL, creado_por=administracion
    )


def test_evento_y_bitacora_se_revierten_juntos(pedido, administracion):
    with pytest.raises(ValueError), transaction.atomic():
        registrar(administracion, "solicitar_pedido", pedido)
        assert EventoNotificacion.objects.exists()
        raise ValueError("Revertir operación")
    assert not EventoNotificacion.objects.exists()
    procesar_pendientes()
    assert not Aviso.objects.exists()


def test_reintentar_evento_no_duplica_y_datos_son_minimos(pedido, administracion):
    emitir(clave="referencia-1", tipo="pedido_recibido", pedido=pedido)
    emitir(clave="referencia-1", tipo="pedido_recibido", pedido=pedido)
    assert EventoNotificacion.objects.count() == 1
    procesar_pendientes()
    procesar_pendientes()
    assert Aviso.objects.count() == 1
    assert "correo" not in str(EventoNotificacion.objects.get().datos)
    assert not Recepcion.objects.filter(usuario=administracion).count() > 1


def test_clave_no_puede_reutilizarse_para_otro_evento(pedido):
    emitir(clave="igual", tipo="pedido_recibido", pedido=pedido)
    with pytest.raises(ValidationError):
        emitir(clave="igual", tipo="pedido_confirmado", pedido=pedido)


def test_cliente_ve_solo_su_pedido_y_no_el_riesgo_interno(pedido, empresa, crear_usuario, client):
    propio = crear_usuario(rol=Rol.CLIENTE_EMPRESA, cliente=empresa)
    ajeno = crear_usuario(rol=Rol.CLIENTE_EMPRESA)
    emitir(clave="publico", tipo="pedido_recibido", pedido=pedido)
    emitir(clave="interno", tipo="pedido_sin_material", pedido=pedido)
    procesar_pendientes()
    client.force_login(propio)
    response = client.get(reverse("notificaciones:centro"))
    assert response.status_code == 200
    assert "Solicitud recibida" in response.content.decode()
    assert "Material insuficiente" not in response.content.decode()
    aviso = Aviso.objects.get(tipo="pedido_recibido")
    client.force_login(ajeno)
    assert client.get(reverse("notificaciones:detalle", args=[aviso.pk])).status_code == 404


def test_cambiar_vinculo_o_rol_retira_avisos(pedido, empresa, crear_usuario):
    usuario = crear_usuario(rol=Rol.CLIENTE_EMPRESA, cliente=empresa)
    emitir(clave="propio", tipo="pedido_recibido", pedido=pedido)
    procesar_pendientes()
    assert Recepcion.objects.for_user(usuario).count() == 1
    usuario.cliente = crear_usuario(rol=Rol.CLIENTE_EMPRESA).cliente
    usuario.save()
    assert not Recepcion.objects.for_user(usuario).exists()
    usuario.rol = Rol.ADMINISTRACION
    usuario.save()
    assert not Recepcion.objects.for_user(usuario).exists()


def test_leido_es_personal_y_no_resuelve(pedido, crear_usuario, jefe_bodega):
    dueno = crear_usuario()
    emitir(clave="riesgo", tipo="pedido_sin_material", pedido=pedido)
    procesar_pendientes()
    aviso = Aviso.objects.get()
    actuar(usuario=dueno, aviso_id=aviso.pk, accion="leer", version=aviso.version)
    aviso.refresh_from_db()
    assert aviso.estado == "abierto"
    assert Recepcion.objects.for_user(dueno).get().leida_version == aviso.version
    assert Recepcion.objects.for_user(jefe_bodega).get().leida_version == 0


def test_atender_es_idempotente_y_version_obsoleta_se_rechaza(pedido, crear_usuario, jefe_bodega):
    dueno = crear_usuario()
    emitir(clave="riesgo", tipo="pedido_sin_material", pedido=pedido)
    procesar_pendientes()
    aviso = Aviso.objects.get()
    clave = uuid4()
    actuar(
        usuario=dueno,
        aviso_id=aviso.pk,
        accion="atender",
        version=1,
        clave=clave,
        motivo="Revisión del abastecimiento",
    )
    actuar(
        usuario=dueno,
        aviso_id=aviso.pk,
        accion="atender",
        version=1,
        clave=clave,
        motivo="Revisión del abastecimiento",
    )
    with pytest.raises(ValidationError):
        actuar(
            usuario=jefe_bodega,
            aviso_id=aviso.pk,
            accion="atender",
            version=1,
            clave=uuid4(),
            motivo="Otro responsable intenta atender",
        )
    aviso.refresh_from_db()
    assert aviso.responsable == dueno
    assert aviso.seguimientos.count() == 1


def test_material_no_se_resuelve_solo_por_leer_o_aprobar_compra(pedido, crear_usuario):
    dueno = crear_usuario()
    emitir(clave="pendiente", tipo="pedido_revision", pedido=pedido)
    procesar_pendientes()
    aviso = Aviso.objects.get()
    with pytest.raises(ValidationError):
        actuar(
            usuario=dueno,
            aviso_id=aviso.pk,
            accion="resolver",
            version=aviso.version,
            clave=uuid4(),
            motivo="Se abrió la notificación para revisar",
        )


def test_get_no_marca_leido_y_post_exige_csrf(pedido, crear_usuario, con_totp):
    from django.test import Client

    usuario = con_totp(crear_usuario())
    emitir(clave="lectura", tipo="pedido_recibido", pedido=pedido)
    procesar_pendientes()
    aviso = Aviso.objects.get()
    cliente = Client(enforce_csrf_checks=True)
    cliente.force_login(usuario)
    assert cliente.get(reverse("notificaciones:detalle", args=[aviso.pk])).status_code == 200
    assert Recepcion.objects.get(usuario=usuario).leida_version == 0
    assert (
        cliente.post(
            reverse("notificaciones:accion", args=[aviso.pk]),
            {
                "accion": "leer",
                "version": aviso.version,
            },
        ).status_code
        == 403
    )


def test_bandeja_no_se_cachea_y_usuario_inactivo_no_ve(pedido, crear_usuario, con_totp, client):
    usuario = con_totp(crear_usuario())
    emitir(clave="cache", tipo="pedido_recibido", pedido=pedido)
    procesar_pendientes()
    client.force_login(usuario)
    response = client.get(reverse("notificaciones:resumen"))
    assert response.status_code == 200
    assert "no-store" in response["Cache-Control"]
    usuario.is_active = False
    usuario.save()
    assert not Aviso.objects.for_user(usuario).exists()


def test_fallo_de_distribucion_se_recupera_sin_perder_evento(pedido, monkeypatch):
    from apps.notificaciones import services

    emitir(clave="recuperar", tipo="pedido_recibido", pedido=pedido)
    original = services._distribuir

    def fallar(evento):
        raise RuntimeError("Interrupción simulada")

    monkeypatch.setattr(services, "_distribuir", fallar)
    assert procesar_pendientes() == 0
    evento = EventoNotificacion.objects.get()
    assert evento.procesado_en is None and evento.error == "RuntimeError"
    monkeypatch.setattr(services, "_distribuir", original)
    assert procesar_pendientes() == 1
    assert Aviso.objects.count() == 1
    evento.refresh_from_db()
    assert evento.procesado_en and evento.error == ""


def test_distribucion_solo_despues_de_commit(pedido, django_capture_on_commit_callbacks):
    with django_capture_on_commit_callbacks(execute=True):
        emitir(clave="commit", tipo="pedido_recibido", pedido=pedido)
        assert not Aviso.objects.exists()
    assert Aviso.objects.count() == 1


def test_archivar_critica_no_oculta_pendiente(pedido, crear_usuario, con_totp, client):
    usuario = con_totp(crear_usuario())
    emitir(clave="critica", tipo="pedido_sin_material", pedido=pedido)
    procesar_pendientes()
    aviso = Aviso.objects.get()
    actuar(usuario=usuario, aviso_id=aviso.pk, accion="archivar", version=1)
    client.force_login(usuario)
    respuesta = client.get(reverse("notificaciones:centro"))
    assert "Material insuficiente" in respuesta.content.decode()
    resumen = client.get(reverse("notificaciones:resumen")).json()
    assert resumen["no_leidas"] == 0 and resumen["urgentes"] == 1


def test_resolucion_automatica_de_revision_exige_cambio_real(pedido, crear_usuario):
    from apps.notificaciones.services import reconciliar_resueltas

    crear_usuario()
    emitir(clave="revision", tipo="pedido_revision", pedido=pedido)
    procesar_pendientes()
    assert reconciliar_resueltas() == 0
    pedido.estado = "confirmado"
    pedido.save(update_fields=["estado"])
    assert reconciliar_resueltas() == 1
    procesar_pendientes()
    aviso = Aviso.objects.get()
    assert aviso.estado == "resuelto" and aviso.prioridad == "confirmacion"


@pytest.fixture
def material():
    from apps.catalogo.models import Material, TipoMaterial, Unidad

    return Material.objects.create(
        codigo="CU-NOT",
        nombre="Cuero para notificaciones",
        tipo=TipoMaterial.CUERO,
        unidad=Unidad.PIEL,
        stock_fisico=10,
    )


def test_material_se_agrupa_resuelve_y_reabre_con_nuevo_episodio(material, crear_usuario):
    from django.utils import timezone

    from apps.compras.models import AlertaAbastecimiento
    from apps.notificaciones.eventos import alerta_material

    crear_usuario()
    alerta = AlertaAbastecimiento.objects.create(
        material=material, punto_reorden=10, fecha_quiebre=timezone.localdate()
    )
    alerta_material(alerta)
    alerta_material(alerta)
    procesar_pendientes()
    assert Aviso.objects.count() == 1
    aviso = Aviso.objects.get()
    assert aviso.version == 1
    alerta.cerrada_en = timezone.now()
    alerta.save()
    alerta_material(alerta)
    procesar_pendientes()
    aviso.refresh_from_db()
    assert aviso.estado == "resuelto"
    nueva = AlertaAbastecimiento.objects.create(material=material, punto_reorden=10)
    alerta_material(nueva)
    procesar_pendientes()
    aviso.refresh_from_db()
    assert aviso.estado == "abierto" and aviso.episodio == 2
    assert aviso.eventos.count() == 3


def test_no_cierra_un_material_si_reaparecio_antes_de_distribuir(material):
    from django.utils import timezone

    from apps.compras.models import AlertaAbastecimiento
    from apps.notificaciones.eventos import alerta_material

    a = AlertaAbastecimiento.objects.create(material=material, punto_reorden=10)
    alerta_material(a)
    procesar_pendientes()
    a.cerrada_en = timezone.now()
    a.save()
    alerta_material(a)
    nueva = AlertaAbastecimiento.objects.create(material=material, punto_reorden=10)
    alerta_material(nueva)
    procesar_pendientes()
    assert Aviso.objects.get().estado == "abierto"


@pytest.fixture
def lote(pedido, variante, administracion):
    from apps.produccion.models import Lote, OrdenTrabajo
    from apps.ventas.models import LineaPedido

    linea = LineaPedido.objects.create(
        pedido=pedido, variante=variante, cantidad=10, precio_neto=1000
    )
    orden = OrdenTrabajo.objects.create(
        numero=501, pedido=pedido, creada_por=administracion, clave_operacion=uuid4()
    )
    return Lote.objects.create(orden=orden, linea_pedido=linea, posicion=1, cantidad=10)


def test_operario_solo_recibe_lotes_de_sus_estaciones_y_conflictos_propios(lote, crear_usuario):
    from datetime import date

    from apps.planificacion.models import Estacion, TiempoEstandar

    propio = crear_usuario(rol=Rol.OPERARIO)
    ajeno = crear_usuario(rol=Rol.OPERARIO)
    estacion = Estacion.objects.create(nombre="Corte HU81", orden=1, responsable=propio)
    TiempoEstandar.objects.create(
        estacion=estacion,
        producto=lote.linea_pedido.variante.producto,
        minutos_100u=30,
        vigente_desde=date(2026, 1, 1),
    )
    emitir(clave="lote", tipo="lote_asignado", lote=lote)
    emitir(clave="conflicto", tipo="conflicto", lote=lote, cuenta=ajeno)
    procesar_pendientes()
    assert list(Recepcion.objects.for_user(propio).values_list("aviso__tipo", flat=True)) == [
        "lote_asignado"
    ]
    assert list(Recepcion.objects.for_user(ajeno).values_list("aviso__tipo", flat=True)) == [
        "conflicto"
    ]
    estacion.responsable = ajeno
    estacion.save()
    assert not Recepcion.objects.for_user(propio).exists()


def test_clave_de_atencion_no_se_reutiliza_para_otro_motivo(pedido, crear_usuario):
    usuario = crear_usuario()
    emitir(clave="atencion", tipo="pedido_revision", pedido=pedido)
    procesar_pendientes()
    aviso = Aviso.objects.get()
    clave = uuid4()
    actuar(
        usuario=usuario,
        aviso_id=aviso.pk,
        accion="atender",
        version=1,
        clave=clave,
        motivo="Se revisará durante esta jornada",
    )
    with pytest.raises(ValidationError):
        actuar(
            usuario=usuario,
            aviso_id=aviso.pk,
            accion="atender",
            version=1,
            clave=clave,
            motivo="Otro motivo diferente al original",
        )


def test_configuracion_solo_dueno_y_umbral_positivo(crear_usuario, con_totp, client):
    admin = con_totp(crear_usuario(rol=Rol.ADMINISTRACION))
    client.force_login(admin)
    assert client.get(reverse("notificaciones:configurar")).status_code == 403
    dueno = con_totp(crear_usuario())
    client.force_login(dueno)
    respuesta = client.post(
        reverse("notificaciones:configurar"),
        {
            "intervalo_segundos": 5,
            "merma_critica_unidades": 0,
        },
    )
    assert respuesta.status_code == 200
    assert respuesta.context["formulario"].errors


def test_escalamiento_una_vez_por_episodio(pedido, crear_usuario):
    from datetime import timedelta

    from django.utils import timezone

    from apps.notificaciones.models import ConfiguracionNotificaciones
    from apps.notificaciones.services import escalar_pendientes

    crear_usuario()
    ConfiguracionNotificaciones.objects.create(escalamiento_horas=1)
    emitir(clave="plazo", tipo="pedido_revision", pedido=pedido)
    procesar_pendientes()
    Aviso.objects.update(episodio_iniciado_en=timezone.now() - timedelta(hours=2))
    escalar_pendientes()
    procesar_pendientes()
    escalar_pendientes()
    procesar_pendientes()
    assert Aviso.objects.get().prioridad == "critica"
    assert EventoNotificacion.objects.count() == 2


def test_historial_operativo_no_se_habilita_por_parametro_para_cliente(
    pedido, crear_usuario, con_totp, client
):
    emitir(clave="historial", tipo="pedido_revision", pedido=pedido)
    procesar_pendientes()
    cuenta = crear_usuario(rol=Rol.CONSUMIDOR)
    client.force_login(cuenta)
    response = client.get(reverse("notificaciones:centro") + "?historial=1")
    assert "Pedido por revisar" not in response.content.decode()


def test_cliente_tienda_se_aisla_por_cuenta_aunque_comparta_cliente(pedido, empresa, crear_usuario):
    from django.utils import timezone

    from apps.facturacion.models import Pago
    from apps.tienda.models import EncargoTienda

    propio = crear_usuario(rol=Rol.CONSUMIDOR)
    ajeno = crear_usuario(rol=Rol.CONSUMIDOR)
    pedido.canal = Canal.TIENDA
    pedido.save()
    pago = Pago.objects.create(pedido=pedido, medio="webpay", monto=1000)
    EncargoTienda.objects.create(
        pago=pago,
        usuario=propio,
        correo="sintetico@talabarteriachillan.test",
        telefono="123",
        ambiente="falso",
        vence_en=timezone.now(),
    )
    emitir(clave="tienda-propia", tipo="pago_validado", pedido=pedido)
    procesar_pendientes()
    assert Recepcion.objects.for_user(propio).count() == 1
    assert not Recepcion.objects.for_user(ajeno).exists()


def test_resolver_merma_exige_responsable_motivo_y_permiso(lote, crear_usuario):
    from django.core.exceptions import PermissionDenied

    usuario = crear_usuario()
    operario = crear_usuario(rol=Rol.OPERARIO)
    emitir(clave="merma", tipo="merma", lote=lote)
    procesar_pendientes()
    aviso = Aviso.objects.get()
    with pytest.raises((Aviso.DoesNotExist, PermissionDenied)):
        actuar(
            usuario=operario,
            aviso_id=aviso.pk,
            accion="resolver",
            version=1,
            clave=uuid4(),
            motivo="Se pretende cerrar sin permiso",
        )
    with pytest.raises(ValidationError):
        actuar(
            usuario=usuario,
            aviso_id=aviso.pk,
            accion="resolver",
            version=1,
            clave=uuid4(),
            motivo="breve",
        )
    actuar(
        usuario=usuario,
        aviso_id=aviso.pk,
        accion="resolver",
        version=1,
        clave=uuid4(),
        motivo="Se revisó la merma y su efecto en la orden",
    )
    aviso.refresh_from_db()
    assert aviso.estado == "resuelto" and aviso.prioridad == "confirmacion"


def test_post_actualiza_lectura_y_errores_no_cambian_estado(
    pedido, crear_usuario, con_totp, client
):
    usuario = con_totp(crear_usuario())
    emitir(clave="vista", tipo="pedido_revision", pedido=pedido)
    procesar_pendientes()
    aviso = Aviso.objects.get()
    client.force_login(usuario)
    ruta = reverse("notificaciones:accion", args=[aviso.pk])
    assert client.post(ruta, {"accion": "no-valida", "version": 1}).status_code == 400
    assert client.post(ruta, {"accion": "leer", "version": 1}).status_code == 302
    assert Recepcion.objects.get(usuario=usuario).leida_version == 1
    response = client.post(
        ruta,
        {
            "accion": "resolver",
            "version": 1,
            "clave": uuid4(),
            "motivo": "La solicitud todavía necesita una decisión",
        },
        follow=True,
    )
    assert "problema continúa abierto" in response.content.decode()
    aviso.refresh_from_db()
    assert aviso.estado == "abierto"


def test_configuracion_y_comandos_no_envian_correo(crear_usuario, con_totp, client, mailoutbox):
    from io import StringIO

    from django.core.management import call_command
    from django_celery_beat.models import PeriodicTask

    usuario = con_totp(crear_usuario())
    client.force_login(usuario)
    assert (
        client.post(
            reverse("notificaciones:configurar"),
            {
                "intervalo_segundos": 30,
                "merma_critica_unidades": 20,
                "escalamiento_horas": 8,
                "conservacion_dias": 90,
            },
        ).status_code
        == 302
    )
    call_command("programar_notificaciones", stdout=StringIO())
    call_command("programar_notificaciones", stdout=StringIO())
    call_command("procesar_notificaciones", stdout=StringIO())
    assert PeriodicTask.objects.filter(name="HU-81 distribución de notificaciones").count() == 1
    assert not mailoutbox


def test_filtros_fecha_lectura_area_y_archivo(pedido, crear_usuario, con_totp, client):
    usuario = con_totp(crear_usuario())
    emitir(clave="filtro", tipo="pedido_recibido", pedido=pedido)
    procesar_pendientes()
    aviso = Aviso.objects.get()
    actuar(usuario=usuario, aviso_id=aviso.pk, accion="archivar", version=1)
    client.force_login(usuario)
    centro = reverse("notificaciones:centro")
    assert "Solicitud recibida" not in client.get(centro).content.decode()
    assert "Solicitud recibida" in client.get(centro + "?archivo=1&area=pedidos").content.decode()
    assert "Solicitud recibida" not in client.get(centro + "?lectura=no_leidas").content.decode()
    assert client.get(centro + "?desde=2026-01-01&hasta=2026-12-31").status_code == 200


def test_avisos_sin_referencia_o_tipo_se_rechazan():
    with pytest.raises(ValidationError):
        emitir(clave="sin-objeto", tipo="pedido_recibido")
    with pytest.raises(ValidationError):
        emitir(clave="sin-tipo", tipo="desconocido")


def test_bandeja_distribuida_por_tarea(pedido, crear_usuario):
    from apps.notificaciones.tasks import distribuir_notificaciones

    crear_usuario()
    emitir(clave="tarea", tipo="pedido_revision", pedido=pedido)
    assert distribuir_notificaciones() == 1
    assert Aviso.objects.get().titulo == "Pedido por revisar"


def test_evento_atrasado_no_revierte_prioridad_ni_version(material):
    from apps.notificaciones.services import _distribuir

    anterior = emitir(
        clave="anterior",
        tipo="material_faltante",
        material=material,
        grupo="orden-eventos",
        prioridad="advertencia",
        despertar=False,
    )
    siguiente = emitir(
        clave="siguiente",
        tipo="material_faltante",
        material=material,
        grupo="orden-eventos",
        prioridad="critica",
        despertar=False,
    )
    with transaction.atomic():
        _distribuir(siguiente)
    procesar_pendientes()
    aviso = Aviso.objects.get()
    assert aviso.prioridad == "critica" and aviso.version == 1
    assert aviso.eventos.count() == 2
    assert aviso.ultimo_evento_id == siguiente.pk
    anterior.refresh_from_db()
    assert anterior.procesado_en
