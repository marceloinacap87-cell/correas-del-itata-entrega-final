import pytest
from django.core.exceptions import PermissionDenied, ValidationError
from django.urls import reverse

from apps.cuentas.models import Bitacora, Rol
from apps.cuentas.roles import asignar_rol, cambiar_rol_activo, revocar_rol, roles_de

pytestmark = pytest.mark.django_db


@pytest.fixture
def dueno(crear_usuario):
    return crear_usuario(rol=Rol.DUENO)


def test_roles_asignados_no_suman_permisos_y_el_cambio_queda_auditado(dueno, crear_usuario):
    usuario = crear_usuario(rol=Rol.OPERARIO)
    assert roles_de(usuario) == [Rol.OPERARIO]
    for _ in range(2):
        asignar_rol(dueno, usuario, Rol.DUENO, "Cubrir decisiones")
    usuario.refresh_from_db()
    assert not usuario.has_perm("cuentas.administrar_usuarios")
    usuario = cambiar_rol_activo(usuario, Rol.DUENO)
    assert usuario.has_perm("cuentas.administrar_usuarios")
    usuario = cambiar_rol_activo(usuario, Rol.OPERARIO)
    assert not usuario.has_perm("cuentas.administrar_usuarios")
    assert not usuario.is_staff and not usuario.is_superuser
    assert Bitacora.objects.filter(accion="asignar_rol", usuario=dueno).count() == 1
    assert Bitacora.objects.filter(accion="cambiar_rol_activo", usuario=usuario).count() == 2


def test_solo_el_dueno_asigna_y_un_rol_no_asignado_no_se_puede_activar(dueno, crear_usuario):
    usuario = crear_usuario(rol=Rol.OPERARIO)
    with pytest.raises(PermissionDenied):
        asignar_rol(usuario, usuario, Rol.DUENO, "Prueba")
    with pytest.raises(PermissionDenied):
        cambiar_rol_activo(usuario, Rol.DUENO)
    with pytest.raises(ValidationError):
        revocar_rol(dueno, usuario, Rol.OPERARIO, "Prueba")


def test_revocar_rol_activo_conserva_historial_y_cierra_sesiones(dueno, crear_usuario):
    usuario = crear_usuario(rol=Rol.OPERARIO)
    asignar_rol(dueno, usuario, Rol.FINANZAS, "Turno")
    usuario.refresh_from_db()
    usuario = cambiar_rol_activo(usuario, Rol.FINANZAS)
    hash_anterior = usuario.get_session_auth_hash()
    for _ in range(2):
        revocar_rol(dueno, usuario, Rol.FINANZAS, "Fin del turno")
    usuario.refresh_from_db()
    assert usuario.rol == Rol.OPERARIO
    assert usuario.get_session_auth_hash() != hash_anterior
    assert not usuario.exige_segundo_factor
    assert usuario.asignaciones_rol.get(rol=Rol.FINANZAS).revocado_en is not None
    assert Bitacora.objects.filter(accion="revocar_rol", usuario=dueno).count() == 1


def test_finanzas_exige_totp_aun_con_otro_rol_activo(client, dueno, crear_usuario):
    usuario = crear_usuario(rol=Rol.OPERARIO)
    hash_anterior = usuario.get_session_auth_hash()
    asignar_rol(dueno, usuario, Rol.FINANZAS, "Turno")
    usuario.refresh_from_db()
    assert usuario.exige_segundo_factor and usuario.rol == Rol.OPERARIO
    assert usuario.get_session_auth_hash() != hash_anterior
    client.force_login(usuario)
    assert client.get("/api/v1/").status_code == 403
    respuesta_html = client.get(reverse("produccion:escanear"))
    assert respuesta_html.status_code == 302
    assert reverse("mfa_activate_totp") in respuesta_html["Location"]


def test_no_combina_cuentas_de_cliente_con_roles_del_equipo(dueno, crear_usuario):
    consumidor = crear_usuario(rol=Rol.CONSUMIDOR)
    with pytest.raises(ValidationError):
        asignar_rol(dueno, consumidor, Rol.OPERARIO, "Cruce")
    with pytest.raises(ValidationError):
        asignar_rol(dueno, dueno, Rol.CONSUMIDOR, "Cruce")


def test_eleccion_al_ingresar_rotacion_de_sesion_y_rol_no_asignado(
    client, dueno, crear_usuario, settings
):
    settings.ES_DEMO_LOCAL = True
    settings.DEMO_ACCESO_DIRECTO = True
    usuario = crear_usuario(rol=Rol.OPERARIO)
    usuario.set_password("clave-para-prueba")
    usuario.save(update_fields=["password"])
    asignar_rol(dueno, usuario, Rol.JEFE_BODEGA, "Turno")

    selector = reverse("elegir_rol")
    cambio = reverse("cambiar_rol_activo")
    respuesta = client.post(
        reverse("ingreso_trabajadores"),
        {"login": usuario.correo, "password": "clave-para-prueba", "next": "/inventario/"},
        follow=True,
    )
    assert respuesta.request["PATH_INFO"] == selector
    assert respuesta.status_code == 200
    assert "Jefe de bodega" in respuesta.content.decode()
    assert 'data-rol="operario"' in respuesta.content.decode()
    llave_anterior = client.session.session_key
    assert client.post(cambio, {"rol": Rol.DUENO}).status_code == 403
    assert client.get(cambio).status_code == 405
    assert client.post(cambio, {"rol": Rol.JEFE_BODEGA}).url == reverse("inicio")
    assert client.session.session_key != llave_anterior
    usuario.refresh_from_db()
    assert usuario.rol == Rol.JEFE_BODEGA
    pagina = client.get(reverse("inicio")).content.decode()
    assert "Cambiar rol" in pagina
    assert 'data-rol="jefe_bodega"' in pagina
    assert reverse("inventario") in pagina
    assert reverse("usuarios:lista") not in pagina


def test_gestion_de_roles_requiere_permiso_y_motivo(client, dueno, crear_usuario, con_totp):
    usuario = crear_usuario(rol=Rol.OPERARIO)
    url = reverse("usuarios:gestionar_rol", args=[usuario.pk])
    datos = {"accion": "asignar", "rol": Rol.FINANZAS, "motivo": "Turno"}
    client.force_login(usuario)
    assert client.post(url, datos).status_code == 403
    con_totp(dueno)
    client.force_login(dueno)
    assert client.post(url, {**datos, "motivo": ""}).status_code == 200
    assert roles_de(usuario) == [Rol.OPERARIO]
    assert client.post(url, datos).status_code == 302
    assert Rol.FINANZAS in roles_de(usuario)
    assert client.post(url, {**datos, "accion": "retirar"}).status_code == 302
    assert roles_de(usuario) == [Rol.OPERARIO]


@pytest.mark.parametrize("rol", [None, Rol.CONSUMIDOR, Rol.CLIENTE_EMPRESA])
def test_portada_y_clientes_conservan_su_tema(client, crear_usuario, rol):
    if rol:
        client.force_login(crear_usuario(rol=rol))
    pagina = client.get(reverse("inicio")).content.decode()
    assert "tema-publico" in pagina
    assert "data-rol=" not in pagina


def test_proteccion_ultimo_dueno_segun_asignaciones_vigentes(dueno, crear_usuario):
    """M1: protege al último dueño aunque opere bajo otro rol, y permite con dos dueños."""
    from apps.cuentas.services import _proteger_ultimo_dueno

    asignar_rol(dueno, dueno, Rol.JEFE_BODEGA, "Apoyo bodega")
    dueno.refresh_from_db()
    dueno_en_bodega = cambiar_rol_activo(dueno, Rol.JEFE_BODEGA)
    otro_dueno = crear_usuario(rol=Rol.DUENO)
    # Con dos dueños vigentes (uno operando en bodega), revocar a uno funciona.
    revocar_rol(otro_dueno, dueno_en_bodega, Rol.DUENO, "Queda solo en bodega")
    assert Rol.DUENO not in roles_de(dueno_en_bodega)
    # Ahora otro_dueno es el único dueño; aunque cambie a Finanzas, sigue protegido.
    asignar_rol(otro_dueno, otro_dueno, Rol.FINANZAS, "Apoyo finanzas")
    otro_dueno.refresh_from_db()
    unico_en_finanzas = cambiar_rol_activo(otro_dueno, Rol.FINANZAS)
    with pytest.raises(ValidationError):
        _proteger_ultimo_dueno(unico_en_finanzas)


def test_admin_no_puede_autoasignarse_roles_y_dueno_no_retira_rol_activo(
    client, dueno, crear_usuario, con_totp
):
    """M2: Administración no escala sus propios roles; nadie retira su rol activo propio."""
    admin = con_totp(crear_usuario(rol=Rol.ADMINISTRACION))
    with pytest.raises(PermissionDenied):
        asignar_rol(admin, admin, Rol.FINANZAS, "Autoescalada")
    asignar_rol(dueno, dueno, Rol.JEFE_BODEGA, "Apoyo")
    with pytest.raises(ValidationError):
        revocar_rol(dueno, dueno, Rol.DUENO, "Retiro propio activo")
    client.force_login(admin)
    assert (
        client.post(
            reverse("usuarios:gestionar_rol", args=[admin.pk]),
            {"accion": "asignar", "rol": Rol.FINANZAS, "motivo": "Prueba"},
        ).status_code
        == 403
    )


def test_lista_usuarios_muestra_mfa_finanzas_y_filtra_por_rol_asignado(
    client, dueno, crear_usuario, con_totp
):
    """M3: /usuarios/ muestra estado MFA de Finanzas/multi-rol y filtra por rol vigente."""
    crear_usuario(rol=Rol.FINANZAS, nombre="Ana Finanzas")
    mixto = crear_usuario(rol=Rol.OPERARIO, nombre="Luis Mixto")
    asignar_rol(dueno, mixto, Rol.FINANZAS, "Suplencia")
    client.force_login(con_totp(dueno))
    html = client.get(reverse("usuarios:lista"), {"rol": Rol.FINANZAS}).content.decode()
    assert "Ana Finanzas" in html
    assert "Luis Mixto" in html
    assert html.count("Sin segundo factor") >= 2


@pytest.mark.parametrize("rol", [Rol.CONSUMIDOR, Rol.CLIENTE_EMPRESA])
def test_clientes_no_acceden_a_selector_de_rol(client, crear_usuario, rol):
    client.force_login(crear_usuario(rol=rol))
    assert client.get(reverse("elegir_rol")).status_code == 403
    assert client.post(reverse("cambiar_rol_activo"), {"rol": Rol.OPERARIO}).status_code == 403
