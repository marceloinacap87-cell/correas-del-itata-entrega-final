"""HU-70 y HU-71: solicitud de cuenta mayorista y decisión del dueño."""

from decimal import Decimal
from uuid import uuid4

import pytest
from django.core import mail
from django.core.exceptions import PermissionDenied, ValidationError
from django.urls import reverse

from apps.cuentas.mayoristas import (
    aprobar_solicitud,
    crear_solicitud,
    rechazar_solicitud,
    solicitudes_pendientes,
)
from apps.cuentas.models import (
    ActividadPermitida,
    Bitacora,
    EstadoSolicitud,
    Rol,
    SolicitudMayorista,
    TipoNegocio,
)
from apps.ventas.models import Cliente, TipoCliente
from motores.rut import formatear_rut

pytestmark = pytest.mark.django_db

RUT = "76.100.001-2"  # Dígito verificador correcto (módulo 11).


def _datos(**extra):
    return {
        "rut": RUT,
        "razon_social": "Ferretería del Ñuble Ltda.",
        "giro": "Venta de artículos de ferretería",
        "tipo_negocio": TipoNegocio.TIENDA_FISICA,
        "direccion": "Av. Libertad 500",
        "comuna": "Chillán",
        "region": "XVI",
        "telefono": "+56 42 222 3333",
        "correo_facturacion": "facturas@ferreteria.test",
        "contacto_nombre": "Rosa Muñoz",
        "contacto_cargo": "Compras",
        "volumen_mensual": "120",
        "acepta_terminos": "on",
        "declara_mayoria_edad": "on",
        **extra,
    }


@pytest.fixture
def dueno(crear_usuario, con_totp):
    return con_totp(crear_usuario(rol=Rol.DUENO, nombre="Dueño"))


@pytest.fixture
def solicitante(crear_usuario):
    return crear_usuario(rol=Rol.CONSUMIDOR, nombre="Rosa Muñoz", correo="rosa@ferreteria.test")


def _solicitar(client, solicitante, **extra):
    client.force_login(solicitante)
    return client.post(reverse("solicitud_mayorista"), _datos(**extra))


def test_solicitud_valida_el_rut_y_queda_pendiente(client, solicitante, dueno):
    respuesta = _solicitar(client, solicitante, rut="76.100.001-3")
    assert respuesta.status_code == 200 and "RUT no es válido" in respuesta.content.decode()
    assert not SolicitudMayorista.objects.exists()
    respuesta = _solicitar(client, solicitante)
    assert respuesta["Location"] == reverse("mi_cuenta")
    solicitud = SolicitudMayorista.objects.get()
    assert solicitud.estado == EstadoSolicitud.PENDIENTE and solicitud.rut == "76100001-2"
    assert solicitud.terminos_aceptados_en is not None
    assert list(solicitudes_pendientes()) == [solicitud]
    solicitante.refresh_from_db()
    assert solicitante.rol == Rol.CONSUMIDOR
    assert Bitacora.objects.filter(accion="solicitar_cuenta_mayorista").count() == 1
    (aviso,) = mail.outbox
    assert aviso.to == [dueno.correo] and "Ferretería del Ñuble" in aviso.body
    # Un segundo envío no duplica la solicitud.
    _solicitar(client, solicitante)
    assert SolicitudMayorista.objects.count() == 1


def test_solicitud_exige_aceptar_terminos(client, solicitante):
    datos = _datos()
    datos.pop("acepta_terminos")
    client.force_login(solicitante)
    respuesta = client.post(reverse("solicitud_mayorista"), datos)
    assert "términos de venta" in respuesta.content.decode()
    assert not SolicitudMayorista.objects.exists()


def test_otros_datos_del_negocio_se_guardan_y_el_dueno_los_ve(client, solicitante, dueno):
    respuesta = _solicitar(
        client,
        solicitante,
        tipo_negocio=TipoNegocio.OTRO,
        tipo_negocio_otro="Venta en ferias",
        sitio_web="empresa.test",
        redes="@empresa.prueba",
    )
    assert respuesta.status_code == 302
    solicitud = SolicitudMayorista.objects.get(usuario=solicitante)
    assert solicitud.tipo_negocio == TipoNegocio.OTRO
    assert solicitud.sitio_web == "https://empresa.test"
    client.force_login(dueno)
    html = client.get(reverse("solicitud_mayorista_detalle", args=[solicitud.pk])).content.decode()
    for dato in ("Otro: Venta en ferias", "https://empresa.test", "@empresa.prueba", "Rosa Muñoz"):
        assert dato in html


@pytest.mark.parametrize(
    "datos",
    [
        {"tipo_negocio": ""},
        {"tipo_negocio": TipoNegocio.OTRO, "tipo_negocio_otro": " "},
        {"contacto_nombre": " "},
        {"sitio_web": "ftp://empresa.test"},
    ],
)
def test_solicitud_rechaza_datos_comerciales_invalidos(client, solicitante, datos):
    respuesta = _solicitar(client, solicitante, **datos)
    assert respuesta.status_code == 200
    assert respuesta.context["formulario"].errors
    assert not SolicitudMayorista.objects.filter(usuario=solicitante).exists()


def test_no_admitida_muestra_ficha_y_motivo_al_dueno(client, solicitante, dueno):
    respuesta = _solicitar(client, solicitante, rut=formatear_rut(76_101_009))
    assert respuesta.url == reverse("solicitud_mayorista")
    solicitud = SolicitudMayorista.objects.get(usuario=solicitante)
    assert solicitud.estado == EstadoSolicitud.NO_ADMITIDA
    assert solicitud.verificacion["fuente"] == "simulado"
    assert "Sin inicio de actividades" in client.get(respuesta.url).content.decode()
    assert not mail.outbox
    client.force_login(dueno)
    bandeja = client.get(reverse("solicitudes_mayoristas"))
    assert solicitud in bandeja.context["no_admitidas"]
    assert solicitud not in bandeja.context["pendientes"]
    detalle = reverse("solicitud_mayorista_detalle", args=[solicitud.pk])
    pagina = client.get(detalle)
    assert pagina.status_code == 200
    html = pagina.content.decode()
    assert "Cueros Cautín SpA" in html
    assert "Temuco" in html
    assert 'text-peligro">Sin inicio de actividades.' in html
    assert "Aprobar cuenta mayorista" not in html


def test_error_tecnico_se_reintenta_y_solo_avisa_al_admitirse(
    client, solicitante, dueno, monkeypatch
):
    from celery.exceptions import Retry

    from apps.cuentas.tasks import verificar_solicitud
    from apps.integraciones.tributario import VerificadorSimulado

    _solicitar(client, solicitante, rut=formatear_rut(76_500_001))
    solicitud = SolicitudMayorista.objects.get(usuario=solicitante)
    assert solicitud.estado == EstadoSolicitud.VERIFICACION_PENDIENTE
    assert not mail.outbox

    def reintentar(*, exc, countdown):
        assert countdown == 60
        raise Retry(exc=exc, when=countdown)

    monkeypatch.setattr(verificar_solicitud, "retry", reintentar)
    with pytest.raises(Retry):
        verificar_solicitud.run(solicitud.pk)

    simulado = VerificadorSimulado()
    monkeypatch.setattr(
        simulado, "_casos", {solicitud.rut: simulado.consultar(formatear_rut(76_100_001))}
    )
    monkeypatch.setattr("apps.cuentas.mayoristas.obtener_verificador", lambda: simulado)
    verificar_solicitud.run(solicitud.pk)
    verificar_solicitud.run(solicitud.pk)
    solicitud.refresh_from_db()
    assert solicitud.estado == EstadoSolicitud.PENDIENTE
    assert len(solicitud.verificacion["reglas"]) == 4
    assert len(mail.outbox) == 1 and mail.outbox[0].to == [dueno.correo]


def test_comercial_comenta_y_solo_dueno_aprueba(client, solicitante, dueno, jefe_comercial):
    _solicitar(client, solicitante)
    solicitud = SolicitudMayorista.objects.get()
    detalle = reverse("solicitud_mayorista_detalle", args=[solicitud.pk])
    client.force_login(jefe_comercial)
    assert "Revisión previa" in client.get(reverse("solicitudes_mayoristas")).content.decode()
    assert "Aprobar cuenta mayorista" not in client.get(detalle).content.decode()
    assert client.post(detalle, {"accion": "aprobar"}).status_code == 403
    assert client.post(detalle, {"accion": "rechazar", "motivo": "Prueba"}).status_code == 403
    datos = {"accion": "comentar", "texto": "Verifiqué el sitio comercial.", "clave": uuid4()}
    assert client.post(detalle, datos).status_code == 302
    assert client.post(detalle, datos).status_code == 302
    assert solicitud.comentarios.count() == 1
    assert solicitud.comentarios.get().usuario == jefe_comercial
    assert client.get(reverse("actividades_mayoristas")).status_code == 403
    client.force_login(dueno)
    pagina = client.get(detalle).content.decode()
    assert "Aprobar cuenta mayorista" in pagina and datos["texto"] in pagina
    assert "simulado" in pagina


def test_dueno_edita_actividades_y_el_filtro_respeta_el_cambio(client, dueno, solicitante):
    client.force_login(dueno)
    assert (
        client.post(
            reverse("actividad_mayorista", args=["475201"]),
            {"codigo": "475201", "glosa": "Ferretería"},
        ).status_code
        == 302
    )
    assert not ActividadPermitida.objects.get(codigo="475201").activa
    _solicitar(client, solicitante)
    solicitud = SolicitudMayorista.objects.get()
    assert solicitud.estado == EstadoSolicitud.NO_ADMITIDA
    assert Bitacora.objects.filter(usuario=dueno, accion="guardar_actividad_mayorista").exists()


def test_pendiente_no_ve_precios_mayoristas_ni_pide_en_el_portal(client, solicitante):
    _solicitar(client, solicitante)
    assert client.get(reverse("portal:solicitar")).status_code == 403
    assert client.get(reverse("portal:mis_pedidos")).status_code == 403
    assert "Tu solicitud está en revisión" in client.get(reverse("mi_cuenta")).content.decode()
    pagina = client.get(reverse("solicitud_mayorista")).content.decode()
    assert "Tu solicitud está en revisión" in pagina
    # Sigue pudiendo comprar al por menor.
    assert solicitante.has_perm("tienda.comprar")


@pytest.mark.parametrize("rol", [Rol.DUENO, Rol.ADMINISTRACION, Rol.OPERARIO])
def test_trabajadores_no_solicitan_cuenta_mayorista(client, crear_usuario, con_totp, rol):
    client.force_login(con_totp(crear_usuario(rol=rol)))
    assert client.get(reverse("solicitud_mayorista")).status_code == 403


def test_solicitud_exige_sesion(client):
    respuesta = client.get(reverse("solicitud_mayorista"))
    assert respuesta.status_code == 302 and reverse("account_login") in respuesta["Location"]


# --- Bandeja del dueño (HU-71)


@pytest.mark.parametrize(
    "rol", [Rol.ADMINISTRACION, Rol.OPERARIO, Rol.CONSUMIDOR, Rol.CLIENTE_EMPRESA]
)
def test_solo_el_dueno_ve_la_bandeja(client, crear_usuario, con_totp, solicitante, rol):
    solicitud = crear_solicitud(usuario=solicitante, datos=_campos())
    client.force_login(con_totp(crear_usuario(rol=rol)))
    assert client.get(reverse("solicitudes_mayoristas")).status_code == 403
    url = reverse("solicitud_mayorista_detalle", args=[solicitud.pk])
    assert client.get(url).status_code == 403
    assert client.post(url, {"accion": "rechazar", "motivo": "x"}).status_code == 403
    solicitud.refresh_from_db()
    assert solicitud.estado == EstadoSolicitud.PENDIENTE


def _campos(**extra):
    datos = _datos(**extra)
    datos["volumen_mensual"] = int(datos["volumen_mensual"])
    return datos


def test_aprobar_crea_el_cliente_empresa_y_cambia_el_rol(client, dueno, solicitante):
    solicitud = crear_solicitud(usuario=solicitante, datos=_campos())
    mail.outbox.clear()
    client.force_login(dueno)
    assert "Ferretería del Ñuble" in client.get(reverse("solicitudes_mayoristas")).content.decode()
    url = reverse("solicitud_mayorista_detalle", args=[solicitud.pk])
    datos = {
        "accion": "aprobar",
        "categoria": "B",
        "plazo_pago_dias": "30",
        "cupo_credito": "500000",
    }
    assert client.post(url, datos)["Location"] == url
    solicitud.refresh_from_db()
    solicitante.refresh_from_db()
    cliente = solicitud.cliente
    assert solicitud.estado == EstadoSolicitud.APROBADA and solicitud.decidida_por == dueno
    assert cliente.tipo == TipoCliente.EMPRESA and cliente.rut == "76100001-2"
    assert (cliente.categoria, cliente.plazo_pago_dias, cliente.cupo_credito) == (
        "B",
        30,
        Decimal("500000"),
    )
    assert solicitante.rol == Rol.CLIENTE_EMPRESA and solicitante.cliente == cliente
    assert solicitante.has_perm("ventas.solicitar_pedido")
    acciones = set(Bitacora.objects.values_list("accion", flat=True))
    assert {"crear_cliente_mayorista", "cambiar_rol", "aprobar_solicitud_mayorista"} <= acciones
    (aviso,) = mail.outbox
    assert aviso.to == [solicitante.correo] and "aprobada" in aviso.subject
    # Idempotente: repetir no duplica el cliente ni la bitácora.
    client.post(url, datos)
    aprobar_solicitud(
        actor=dueno,
        solicitud_id=solicitud.pk,
        categoria="A",
        plazo_pago_dias=0,
        cupo_credito=Decimal(0),
    )
    assert Cliente.objects.filter(rut="76100001-2").count() == 1
    assert Bitacora.objects.filter(accion="aprobar_solicitud_mayorista").count() == 1
    cliente.refresh_from_db()
    assert cliente.categoria == "B"


def test_rut_existente_ofrece_vincular_al_cliente_del_caso(client, dueno, solicitante):
    caso = Cliente.objects.create(
        codigo="CL-03",
        rut="76100001-2",
        razon_social="Ferretería del caso",
        tipo=TipoCliente.EMPRESA,
        categoria="A",
        plazo_pago_dias=45,
    )
    solicitud = crear_solicitud(usuario=solicitante, datos=_campos())
    client.force_login(dueno)
    url = reverse("solicitud_mayorista_detalle", args=[solicitud.pk])
    pagina = client.get(url)
    assert pagina.context["existente"] == caso and "CL-03" in pagina.content.decode()
    assert pagina.context["aprobar"].initial["plazo_pago_dias"] == 45
    datos = {"accion": "aprobar", "categoria": "A", "plazo_pago_dias": "45", "cupo_credito": "0"}
    sin_confirmar = client.post(url, datos)
    assert "Confirma que la cuenta se vincula" in sin_confirmar.content.decode()
    solicitud.refresh_from_db()
    assert solicitud.estado == EstadoSolicitud.PENDIENTE
    client.post(url, {**datos, "vincular": "on"})
    solicitud.refresh_from_db()
    solicitante.refresh_from_db()
    assert solicitud.cliente == caso and solicitante.cliente == caso
    assert Cliente.objects.filter(tipo=TipoCliente.EMPRESA).count() == 1
    assert Bitacora.objects.filter(accion="vincular_cliente_mayorista", entidad_id=caso.pk).exists()


def test_rechazar_exige_motivo_y_avisa(client, dueno, solicitante):
    solicitud = crear_solicitud(usuario=solicitante, datos=_campos())
    mail.outbox.clear()
    client.force_login(dueno)
    url = reverse("solicitud_mayorista_detalle", args=[solicitud.pk])
    assert client.post(url, {"accion": "rechazar", "motivo": ""}).status_code == 200
    solicitud.refresh_from_db()
    assert solicitud.estado == EstadoSolicitud.PENDIENTE
    client.post(url, {"accion": "rechazar", "motivo": "No pudimos validar el giro"})
    solicitud.refresh_from_db()
    solicitante.refresh_from_db()
    assert solicitud.estado == EstadoSolicitud.RECHAZADA and solicitud.decidida_en
    assert solicitante.rol == Rol.CONSUMIDOR and solicitante.cliente is None
    (aviso,) = mail.outbox
    assert aviso.to == [solicitante.correo] and "No pudimos validar el giro" in aviso.body
    assert Bitacora.objects.filter(accion="rechazar_solicitud_mayorista").count() == 1
    with pytest.raises(ValidationError, match="ya fue rechazada"):
        aprobar_solicitud(
            actor=dueno,
            solicitud_id=solicitud.pk,
            categoria="A",
            plazo_pago_dias=0,
            cupo_credito=Decimal(0),
        )
    # Puede enviar una nueva y ve el motivo anterior.
    client.force_login(solicitante)
    assert (
        "No pudimos validar el giro" in client.get(reverse("solicitud_mayorista")).content.decode()
    )


def test_servicios_exigen_al_dueno(administracion, solicitante):
    solicitud = crear_solicitud(usuario=solicitante, datos=_campos())
    with pytest.raises(PermissionDenied):
        aprobar_solicitud(
            actor=administracion,
            solicitud_id=solicitud.pk,
            categoria="A",
            plazo_pago_dias=0,
            cupo_credito=Decimal(0),
        )
    with pytest.raises(PermissionDenied):
        rechazar_solicitud(actor=administracion, solicitud_id=solicitud.pk, motivo="x")
    with pytest.raises(PermissionDenied):
        crear_solicitud(usuario=administracion, datos=_campos())


def test_no_aprueba_si_la_cuenta_ya_no_es_consumidor(dueno, solicitante):
    solicitud = crear_solicitud(usuario=solicitante, datos=_campos())
    solicitante.is_active = False
    solicitante.save()
    with pytest.raises(ValidationError, match="ya no es de un cliente"):
        aprobar_solicitud(
            actor=dueno,
            solicitud_id=solicitud.pk,
            categoria="A",
            plazo_pago_dias=0,
            cupo_credito=Decimal(0),
        )
    assert not Cliente.objects.exists()


def test_rut_de_un_consumidor_no_se_vincula(dueno, solicitante):
    Cliente.objects.create(rut="76100001-2", razon_social="X", tipo=TipoCliente.CONSUMIDOR)
    solicitud = crear_solicitud(usuario=solicitante, datos=_campos())
    with pytest.raises(ValidationError, match="cliente consumidor"):
        aprobar_solicitud(
            actor=dueno,
            solicitud_id=solicitud.pk,
            categoria="A",
            plazo_pago_dias=0,
            cupo_credito=Decimal(0),
            vincular=True,
        )
