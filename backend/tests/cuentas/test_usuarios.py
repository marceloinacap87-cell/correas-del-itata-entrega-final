"""HU-54: el dueño administra usuarios y roles (CU-28, CA-22, RF-08)."""

import pytest
from django.core import mail
from django.core.exceptions import PermissionDenied, ValidationError
from django.urls import reverse

from apps.cuentas.models import Bitacora, Rol, Usuario
from apps.cuentas.services import (
    activar_usuario,
    crear_usuario,
    desactivar_usuario,
    modificar_usuario,
    revocar_sesiones,
)
from apps.ventas.models import Cliente, TipoCliente

pytestmark = pytest.mark.django_db


@pytest.fixture
def dueno(crear_usuario):
    """Dueño que administra (sin TOTP; las pruebas de vistas lo activan aparte)."""
    return crear_usuario(rol=Rol.DUENO, nombre="Rodrigo Sepúlveda")


@pytest.fixture
def operario(crear_usuario):
    """Operario del taller."""
    return crear_usuario(rol=Rol.OPERARIO, nombre="Luis Fuentes")


def _crear(actor, **cambios):
    """Alta con datos válidos de un operario, salvo lo que se cambie."""
    datos = {
        "correo": "nuevo@talabarteriachillan.test",
        "nombre": "Persona Nueva",
        "rol": Rol.OPERARIO,
        "cliente": None,
        "motivo": "Ingreso al taller",
    }
    datos.update(cambios)
    return crear_usuario(actor=actor, **datos)


# --- Servicios


def test_crear_usuario_sin_clave_y_en_la_bitacora(dueno):
    usuario = _crear(dueno, correo="  Nuevo@TalabarteriaChillan.TEST ")
    assert usuario.correo == "nuevo@talabarteriachillan.test"
    assert not usuario.has_usable_password()  # la crea él mismo con el enlace
    assert not usuario.is_staff
    entrada = Bitacora.objects.get(accion="crear_usuario")
    assert (entrada.usuario, entrada.entidad_id) == (dueno, usuario.pk)
    assert "Operario" in entrada.motivo


def test_correo_repetido_se_rechaza(dueno, operario):
    with pytest.raises(ValidationError, match="Ya existe"):
        _crear(dueno, correo=operario.correo)


@pytest.mark.parametrize(
    ("rol", "cliente", "mensaje"),
    [
        (Rol.CLIENTE_EMPRESA, None, "debe estar asociado"),
        (Rol.CLIENTE_EMPRESA, "consumidor", "no es una empresa"),
        (Rol.CONSUMIDOR, "empresa", "un consumidor va con un consumidor"),
        (Rol.OPERARIO, "empresa", "no se asocian a un cliente"),
        ("jefe", None, "rol no es válido"),
    ],
)
def test_reglas_de_rol_y_cliente(dueno, rol, cliente, mensaje):
    clientes = {
        "empresa": Cliente(razon_social="Empresa", tipo=TipoCliente.EMPRESA),
        "consumidor": Cliente(razon_social="Ana", tipo=TipoCliente.CONSUMIDOR),
    }
    if cliente:
        clientes[cliente].save()
    with pytest.raises(ValidationError, match=mensaje):
        _crear(dueno, rol=rol, cliente=clientes.get(cliente))
    assert not Usuario.objects.filter(correo="nuevo@talabarteriachillan.test").exists()


def test_motivo_obligatorio(dueno, operario):
    with pytest.raises(ValidationError, match="motivo"):
        _crear(dueno, motivo=" ")
    with pytest.raises(ValidationError, match="motivo"):
        desactivar_usuario(actor=dueno, usuario=operario, motivo="")


@pytest.mark.parametrize("rol", [Rol.FINANZAS, Rol.OPERARIO, Rol.CLIENTE_EMPRESA])
def test_roles_ajenos_no_administran_cuentas(crear_usuario, operario, rol):
    actor = crear_usuario(rol=rol)
    with pytest.raises(PermissionDenied):
        _crear(actor)
    with pytest.raises(PermissionDenied):
        desactivar_usuario(actor=actor, usuario=operario, motivo="x")
    with pytest.raises(PermissionDenied):
        revocar_sesiones(actor=actor, usuario=operario, motivo="x")


def test_cambio_de_rol_queda_aparte_en_la_bitacora(dueno, operario):
    modificar_usuario(
        actor=dueno,
        usuario=operario,
        nombre="Luis Fuentes",
        rol=Rol.ADMINISTRACION,
        cliente=None,
        motivo="Pasa a ventas",
    )
    entrada = Bitacora.objects.get(accion="cambiar_rol")
    assert "Operario a Administración" in entrada.motivo
    operario.refresh_from_db()
    assert operario.rol == Rol.ADMINISTRACION and not operario.is_staff
    modificar_usuario(
        actor=dueno,
        usuario=operario,
        nombre="Luis A. Fuentes",
        rol=Rol.ADMINISTRACION,
        cliente=None,
        motivo="Corrección del nombre",
    )
    assert Bitacora.objects.filter(accion="modificar_usuario").count() == 1


def test_un_dueno_nuevo_entra_al_admin(dueno, operario):
    modificar_usuario(
        actor=dueno, usuario=operario, nombre="Luis", rol=Rol.DUENO, cliente=None, motivo="Socio"
    )
    operario.refresh_from_db()
    assert operario.is_staff and operario.is_superuser


def test_el_dueno_no_cambia_su_propio_rol_ni_se_desactiva(dueno):
    with pytest.raises(ValidationError, match="propio rol"):
        modificar_usuario(
            actor=dueno, usuario=dueno, nombre="R", rol=Rol.OPERARIO, cliente=None, motivo="x"
        )
    with pytest.raises(ValidationError, match="propia cuenta"):
        desactivar_usuario(actor=dueno, usuario=dueno, motivo="x")


def test_nunca_queda_sin_un_dueno_activo(dueno, crear_usuario):
    socio = crear_usuario(rol=Rol.DUENO, nombre="Socio")
    desactivar_usuario(actor=dueno, usuario=socio, motivo="Deja la empresa")
    activar_usuario(actor=dueno, usuario=socio, motivo="Vuelve")
    # El socio no puede dejar a la empresa sin dueños: el único otro dueño activo es él mismo.
    desactivar_usuario(actor=socio, usuario=dueno, motivo="Prueba")
    with pytest.raises(ValidationError, match="único dueño activo"):
        modificar_usuario(
            actor=dueno, usuario=socio, nombre="Socio", rol=Rol.OPERARIO, cliente=None, motivo="x"
        )


def test_desactivar_y_activar(dueno, operario):
    version = operario.version_sesion
    desactivar_usuario(actor=dueno, usuario=operario, motivo="Dejó la empresa")
    operario.refresh_from_db()
    assert not operario.is_active
    assert operario.version_sesion == version + 1
    desactivar_usuario(actor=dueno, usuario=operario, motivo="Repetido")  # sin efecto
    activar_usuario(actor=dueno, usuario=operario, motivo="Vuelve")
    activar_usuario(actor=dueno, usuario=operario, motivo="Repetido")  # sin efecto
    operario.refresh_from_db()
    assert operario.is_active
    acciones = list(Bitacora.objects.order_by("id").values_list("accion", flat=True))
    assert acciones == ["desactivar_usuario", "activar_usuario"]


# --- CA-22 y revocación de sesiones (con sesiones reales)


def _ingresar(client, usuario):
    """Abre una sesión real del usuario y comprueba que funciona."""
    client.force_login(usuario)
    assert client.get(reverse("produccion:escanear")).status_code == 200


def test_ca22_desactivar_corta_la_sesion_abierta_y_queda_registrado(client, dueno, operario):
    _ingresar(client, operario)
    desactivar_usuario(actor=dueno, usuario=operario, motivo="Dejó la empresa")
    respuesta = client.get(reverse("produccion:escanear"))
    assert respuesta.status_code == 302
    assert reverse("account_login") in respuesta["Location"]
    assert Bitacora.objects.filter(accion="desactivar_usuario", entidad_id=operario.pk).exists()


def test_revocar_cierra_sesiones_sin_quitar_el_acceso(client, dueno, operario):
    _ingresar(client, operario)
    revocar_sesiones(actor=dueno, usuario=operario, motivo="Tablet perdida")
    assert client.get(reverse("produccion:escanear")).status_code == 302  # la sesión cae
    operario.refresh_from_db()
    assert operario.is_active
    _ingresar(client, operario)  # puede volver a ingresar
    assert Bitacora.objects.get(accion="revocar_sesiones").motivo == "Tablet perdida"


# --- Vistas


@pytest.fixture
def navegador_dueno(client, dueno, con_totp):
    """Cliente con sesión del dueño (con TOTP)."""
    client.force_login(con_totp(dueno))
    return client


def test_lista_de_usuarios_y_filtros(navegador_dueno, dueno, operario, crear_usuario):
    sin_totp = crear_usuario(rol=Rol.ADMINISTRACION, nombre="Carolina")
    respuesta = navegador_dueno.get(reverse("usuarios:lista"))
    assert respuesta.status_code == 200
    usuarios = {u.pk: u for u in respuesta.context["usuarios"]}
    assert usuarios[dueno.pk].tiene_segundo_factor
    assert not usuarios[sin_totp.pk].tiene_segundo_factor
    solo_operarios = navegador_dueno.get(reverse("usuarios:lista"), {"rol": "operario"})
    assert [u.pk for u in solo_operarios.context["usuarios"]] == [operario.pk]
    desactivar_usuario(actor=dueno, usuario=operario, motivo="x")
    inactivos = navegador_dueno.get(reverse("usuarios:lista"), {"estado": "desactivados"})
    assert [u.pk for u in inactivos.context["usuarios"]] == [operario.pk]


def test_crear_por_formulario_envia_el_enlace_de_clave(navegador_dueno):
    datos = {
        "correo": "daniela.toro@talabarteriachillan.test",
        "nombre": "Daniela Toro",
        "rol": Rol.OPERARIO,
        "cliente": "",
        "motivo": "Ingreso a confección",
    }
    respuesta = navegador_dueno.post(reverse("usuarios:nuevo"), datos, follow=True)
    usuario = Usuario.objects.get(correo="daniela.toro@talabarteriachillan.test")
    assert respuesta.redirect_chain[-1][0] == reverse("usuarios:detalle", args=[usuario.pk])
    assert "recibirá un correo" in respuesta.content.decode()
    assert len(mail.outbox) == 1
    assert mail.outbox[0].to == ["daniela.toro@talabarteriachillan.test"]


def test_formulario_explica_reglas(navegador_dueno):
    datos = {
        "correo": "x@talabarteriachillan.test",
        "nombre": "X",
        "rol": Rol.CLIENTE_EMPRESA,
        "cliente": "",
        "motivo": "Alta",
    }
    respuesta = navegador_dueno.post(reverse("usuarios:nuevo"), datos)
    assert "debe estar asociado a un cliente" in respuesta.content.decode()
    assert not Usuario.objects.filter(correo="x@talabarteriachillan.test").exists()


def test_editar_no_permite_cambiar_el_correo(navegador_dueno, operario):
    url = reverse("usuarios:editar", args=[operario.pk])
    assert "correo" not in navegador_dueno.get(url).context["formulario"].fields
    datos = {"nombre": "Luis Fuentes P.", "rol": Rol.OPERARIO, "cliente": "", "motivo": "Nombre"}
    navegador_dueno.post(url, {**datos, "correo": "otro@x.test"})
    operario.refresh_from_db()
    assert operario.nombre == "Luis Fuentes P."
    assert operario.correo != "otro@x.test"


def test_acciones_de_acceso_por_formulario(navegador_dueno, operario):
    url = reverse("usuarios:desactivar", args=[operario.pk])
    sin_motivo = navegador_dueno.post(url, {"motivo": ""})
    assert "Indica el motivo" in sin_motivo.content.decode()
    navegador_dueno.post(url, {"motivo": "Dejó la empresa"})
    operario.refresh_from_db()
    assert not operario.is_active
    navegador_dueno.post(reverse("usuarios:activar", args=[operario.pk]), {"motivo": "Vuelve"})
    navegador_dueno.post(reverse("usuarios:revocar", args=[operario.pk]), {"motivo": "Tablet"})
    detalle = navegador_dueno.get(reverse("usuarios:detalle", args=[operario.pk]))
    acciones = [b.accion for b in detalle.context["bitacora"]]
    assert acciones == ["revocar_sesiones", "activar_usuario", "desactivar_usuario"]


def test_el_dueno_no_se_desactiva_desde_la_pantalla(navegador_dueno, dueno):
    respuesta = navegador_dueno.post(
        reverse("usuarios:desactivar", args=[dueno.pk]), {"motivo": "x"}
    )
    assert "propia cuenta" in respuesta.content.decode()
    assert respuesta.context["es_uno_mismo"] is True


def test_acciones_de_acceso_solo_por_post(navegador_dueno, operario):
    for nombre in ("usuarios:desactivar", "usuarios:activar", "usuarios:revocar"):
        assert navegador_dueno.get(reverse(nombre, args=[operario.pk])).status_code == 405


@pytest.mark.parametrize("rol", [Rol.FINANZAS, Rol.OPERARIO, Rol.CLIENTE_EMPRESA, Rol.CONSUMIDOR])
def test_otros_roles_no_entran_a_usuarios(client, crear_usuario, con_totp, operario, rol):
    usuario = crear_usuario(rol=rol)
    if usuario.exige_segundo_factor:
        con_totp(usuario)
    client.force_login(usuario)
    for url in (
        reverse("usuarios:lista"),
        reverse("usuarios:nuevo"),
        reverse("usuarios:detalle", args=[operario.pk]),
        reverse("usuarios:editar", args=[operario.pk]),
    ):
        assert client.get(url).status_code == 403
    respuesta = client.post(reverse("usuarios:desactivar", args=[operario.pk]), {"motivo": "x"})
    assert respuesta.status_code == 403
    operario.refresh_from_db()
    assert operario.is_active


def test_admin_de_django_no_edita_usuarios(navegador_dueno, operario, dueno):
    dueno.is_staff = dueno.is_superuser = True
    dueno.save()
    assert navegador_dueno.get(reverse("admin:cuentas_usuario_add")).status_code == 403
    respuesta = navegador_dueno.post(
        reverse("admin:cuentas_usuario_change", args=[operario.pk]), {"rol": Rol.DUENO}
    )
    assert respuesta.status_code == 403
    operario.refresh_from_db()
    assert operario.rol == Rol.OPERARIO


def test_navegacion_muestra_usuarios_al_dueno_y_administracion(
    navegador_dueno, client, crear_usuario, con_totp
):
    assert (
        f'href="{reverse("usuarios:lista")}"'
        in navegador_dueno.get(reverse("inicio")).content.decode()
    )
    administracion = con_totp(crear_usuario(rol=Rol.ADMINISTRACION))
    client.force_login(administracion)
    assert reverse("usuarios:lista") in client.get(reverse("inicio")).content.decode()


def test_administracion_gestiona_equipo_pero_no_cuentas_con_rol_dueno(
    administracion, dueno, operario
):
    from apps.cuentas.roles import asignar_rol, cambiar_rol_activo

    with pytest.raises(PermissionDenied):
        asignar_rol(administracion, operario, Rol.DUENO, "Apoyo")
    nueva = _crear(administracion)
    assert nueva.pk
    asignar_rol(dueno, dueno, Rol.JEFE_BODEGA, "Apoyo en bodega")
    dueno = cambiar_rol_activo(dueno, Rol.JEFE_BODEGA)
    with pytest.raises(PermissionDenied):
        desactivar_usuario(actor=administracion, usuario=dueno, motivo="Cuenta protegida")
    with pytest.raises(PermissionDenied):
        revocar_sesiones(actor=administracion, usuario=dueno, motivo="Cuenta protegida")


# --- Revisión: vías fuera de la bitácora y detalles


def test_el_correo_de_ingreso_no_se_cambia_por_allauth(client, operario):
    client.force_login(operario)
    assert client.get("/cuentas/email/").status_code == 403
    respuesta = client.post("/cuentas/email/", {"email": "nuevo@x.test", "action_add": ""})
    assert respuesta.status_code == 403
    operario.refresh_from_db()
    assert operario.correo != "nuevo@x.test"


def test_el_admin_no_ofrece_correos_autenticadores_ni_grupos(navegador_dueno, dueno):
    dueno.is_staff = dueno.is_superuser = True
    dueno.save()
    for ruta in (
        "/administracion-sitio/account/emailaddress/add/",
        "/administracion-sitio/mfa/authenticator/",
        "/administracion-sitio/auth/group/",
    ):
        assert navegador_dueno.get(ruta).status_code == 404, ruta


def test_motivo_largo_de_acceso_se_acepta_hasta_el_limite(navegador_dueno, operario):
    url = reverse("usuarios:desactivar", args=[operario.pk])
    navegador_dueno.post(url, {"motivo": "m" * 150})
    operario.refresh_from_db()
    assert not operario.is_active
    demasiado = navegador_dueno.post(
        reverse("usuarios:activar", args=[operario.pk]), {"motivo": "m" * 201}
    )
    assert "200" in demasiado.content.decode()


def test_el_dueno_cierra_sus_otras_sesiones_sin_perder_la_actual(navegador_dueno, dueno):
    navegador_dueno.post(reverse("usuarios:revocar", args=[dueno.pk]), {"motivo": "Tablet perdida"})
    assert navegador_dueno.get(reverse("usuarios:lista")).status_code == 200
    dueno.refresh_from_db()
    assert dueno.version_sesion == 1


def test_el_hash_de_respaldo_tambien_incluye_la_version(settings, operario):
    settings.SECRET_KEY_FALLBACKS = ["clave-anterior-de-prueba"]
    antes = list(operario.get_session_auth_fallback_hash())  # el generador se evalúa ya
    operario.version_sesion += 1
    assert list(operario.get_session_auth_fallback_hash()) != antes


def test_superusuario_solo_puede_ser_dueno():
    with pytest.raises(ValueError, match="dueño"):
        Usuario.objects.create_superuser(correo="s@x.test", nombre="S", rol=Rol.OPERARIO)


def test_motivo_largo_al_crear_se_recorta(dueno):
    _crear(dueno, motivo="m" * 199)
    motivo = Bitacora.objects.get(accion="crear_usuario").motivo
    assert len(motivo) == 200 and motivo.endswith("…")


def test_historial_muestra_acciones_legibles(navegador_dueno, operario):
    navegador_dueno.post(reverse("usuarios:revocar", args=[operario.pk]), {"motivo": "Tablet"})
    detalle = navegador_dueno.get(reverse("usuarios:detalle", args=[operario.pk]))
    assert detalle.context["bitacora"][0].accion_legible == "Sesiones cerradas"
    assert "Sesiones cerradas" in detalle.content.decode()
