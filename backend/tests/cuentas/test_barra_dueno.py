"""Barra lateral del dueño: cambiar entre las vistas de cada rol del equipo."""

import re

import pytest
from django.urls import reverse

from apps.cuentas.models import Bitacora, Rol
from apps.cuentas.roles import ORDEN_VISTAS_DUENO, asignar_rol, cambiar_vista_dueno, roles_de

pytestmark = pytest.mark.django_db

ORDEN_ESPERADO = [
    "Dueño",
    "Administración",
    "Jefe comercial",
    "Jefe de bodega",
    "Jefe de producción",
    "Finanzas",
    "Operario",
]


def _barra(html: str) -> str:
    assert 'aria-label="Vistas por rol"' in html
    return html.split('aria-label="Vistas por rol"', 1)[1].split("</nav>", 1)[0]


def _nombres(barra: str) -> list[str]:
    return re.findall(
        r'class="barra-dueno-punto" aria-hidden="true"></span>\s*<span>([^<]+)<', barra
    )


def test_dueno_ve_la_barra_con_todas_las_vistas_en_orden(client, crear_usuario, con_totp):
    client.force_login(con_totp(crear_usuario(rol=Rol.DUENO)))
    html = client.get(reverse("inicio")).content.decode()
    barra = _barra(html)
    assert _nombres(barra) == ORDEN_ESPERADO
    assert barra.count('aria-current="page"') == 1
    assert re.search(r'value="dueno">\s*<button[^>]*aria-current="page"', barra)
    # El menú de arriba se mantiene y el selector de rol no se duplica.
    assert 'aria-label="Áreas de trabajo"' in html
    assert 'id="rol-encabezado"' not in html


@pytest.mark.parametrize("rol", [r for r in Rol.values if r != Rol.DUENO])
def test_otros_roles_no_ven_la_barra(client, crear_usuario, con_totp, rol):
    if rol in (Rol.CLIENTE_EMPRESA, Rol.CONSUMIDOR):
        usuario = crear_usuario(rol=rol)
    else:
        usuario = con_totp(crear_usuario(rol=rol))
    client.force_login(usuario)
    html = client.get(reverse("inicio")).content.decode()
    assert 'aria-label="Vistas por rol"' not in html


def test_dueno_cambia_a_jefe_de_bodega_y_la_barra_sigue_visible(client, crear_usuario, con_totp):
    dueno = con_totp(crear_usuario(rol=Rol.DUENO))
    client.force_login(dueno)
    respuesta = client.post(reverse("cambiar_vista_dueno"), {"rol": Rol.JEFE_BODEGA})
    assert respuesta.status_code == 302
    assert respuesta.url == reverse("inicio")
    dueno.refresh_from_db()
    assert dueno.rol == Rol.JEFE_BODEGA
    assert Rol.JEFE_BODEGA in roles_de(dueno)
    html = client.get(reverse("inicio")).content.decode()
    assert 'data-rol="jefe_bodega"' in html  # tema y menú de arriba del jefe de bodega
    barra = _barra(html)
    assert re.search(r'value="jefe_bodega">\s*<button[^>]*aria-current="page"', barra)
    # Vuelve a la vista del dueño desde la misma barra.
    assert client.post(reverse("cambiar_vista_dueno"), {"rol": Rol.DUENO}).status_code == 302
    dueno.refresh_from_db()
    assert dueno.rol == Rol.DUENO


def test_cambio_de_vista_queda_en_la_bitacora(crear_usuario):
    dueno = crear_usuario(rol=Rol.DUENO)
    dueno = cambiar_vista_dueno(dueno, Rol.OPERARIO)
    assert dueno.rol == Rol.OPERARIO
    assert Bitacora.objects.filter(usuario=dueno, accion="asignar_rol").count() == 1
    assert Bitacora.objects.filter(usuario=dueno, accion="cambiar_rol_activo").count() == 1
    # Volver a una vista ya habilitada no repite la asignación.
    dueno = cambiar_vista_dueno(dueno, Rol.DUENO)
    dueno = cambiar_vista_dueno(dueno, Rol.OPERARIO)
    assert Bitacora.objects.filter(usuario=dueno, accion="asignar_rol").count() == 1


def test_quien_no_es_dueno_no_puede_cambiar_de_vista(client, crear_usuario, con_totp):
    admin = con_totp(crear_usuario(rol=Rol.ADMINISTRACION))
    client.force_login(admin)
    assert client.post(reverse("cambiar_vista_dueno"), {"rol": Rol.JEFE_BODEGA}).status_code == 403
    assert client.get(reverse("cambiar_vista_dueno")).status_code == 405
    admin.refresh_from_db()
    assert admin.rol == Rol.ADMINISTRACION
    assert roles_de(admin) == [Rol.ADMINISTRACION]


def test_jefe_con_rol_dueno_revocado_pierde_la_barra(client, crear_usuario, con_totp):
    otro_dueno = crear_usuario(rol=Rol.DUENO)
    dueno = con_totp(crear_usuario(rol=Rol.DUENO))
    dueno = cambiar_vista_dueno(dueno, Rol.JEFE_COMERCIAL)
    from apps.cuentas.roles import revocar_rol

    revocar_rol(otro_dueno, dueno, Rol.DUENO, "Deja la empresa")
    client.force_login(dueno)
    html = client.get(reverse("inicio")).content.decode()
    assert 'aria-label="Vistas por rol"' not in html
    assert client.post(reverse("cambiar_vista_dueno"), {"rol": Rol.DUENO}).status_code == 403


def test_no_se_puede_pasar_a_un_rol_de_cliente(client, crear_usuario, con_totp):
    client.force_login(con_totp(crear_usuario(rol=Rol.DUENO)))
    for rol in (Rol.CONSUMIDOR, Rol.CLIENTE_EMPRESA, "inventado"):
        assert client.post(reverse("cambiar_vista_dueno"), {"rol": rol}).status_code == 403
    assert set(ORDEN_VISTAS_DUENO) == {
        Rol.DUENO,
        Rol.ADMINISTRACION,
        Rol.JEFE_COMERCIAL,
        Rol.JEFE_BODEGA,
        Rol.JEFE_PRODUCCION,
        Rol.FINANZAS,
        Rol.OPERARIO,
    }


def test_dueno_con_varios_roles_no_pasa_por_elegir_rol(client, crear_usuario, con_totp):
    dueno = con_totp(crear_usuario(rol=Rol.DUENO))
    asignar_rol(dueno, dueno, Rol.FINANZAS, "Apoyo")
    dueno.set_password("clave-para-prueba")
    dueno.save(update_fields=["password"])
    respuesta = client.post(
        reverse("ingreso_trabajadores"),
        {"login": dueno.correo, "password": "clave-para-prueba"},
    )
    assert respuesta.status_code == 302
    assert respuesta.url != reverse("elegir_rol")
