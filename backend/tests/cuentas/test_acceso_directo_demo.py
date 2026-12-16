"""Excepción autorizada para la presentación, aislada de producción habitual."""

from io import StringIO
from unittest.mock import patch

import pytest
from allauth.account.models import EmailAddress
from django.core import mail
from django.core.management import CommandError, call_command
from django.urls import reverse

from apps.cuentas.models import Rol
from apps.cuentas.segundo_factor_correo import acceso_directo_demo, habilitado
from apps.sitio.clave_demo import CLAVE_PERFILES
from apps.sitio.management.commands.configurar_accesos_demo import Command

pytestmark = pytest.mark.django_db


@pytest.mark.parametrize("rol", list(Rol.values))
def test_ingreso_directo_para_cada_rol(client, crear_usuario, settings, rol, con_totp):
    settings.ES_DEMO_LOCAL = True
    settings.DEMO_ACCESO_DIRECTO = True
    # Aun si queda configuración antigua, no se solicita correo ni TOTP.
    settings.DEMO_SEGUNDO_FACTOR_CORREO = True
    settings.DEMO_DESTINATARIOS_ACCESO = ("prueba@example.test",)
    usuario = crear_usuario(rol=rol)
    usuario.set_password(CLAVE_PERFILES)
    usuario.save(update_fields=["password"])
    con_totp(usuario)
    EmailAddress.objects.create(user=usuario, email=usuario.correo, verified=False, primary=True)
    ruta = "ingreso_trabajadores" if usuario.es_trabajador else "ingreso_clientes"
    respuesta = client.post(reverse(ruta), {"login": usuario.correo, "password": CLAVE_PERFILES})
    assert respuesta.status_code == 302
    assert client.session["_auth_user_id"] == str(usuario.pk)
    assert "confirm" not in respuesta.url and "2fa" not in respuesta.url
    assert not mail.outbox
    assert client.get(respuesta.url).status_code == 200


def test_produccion_ignora_excepcion_sin_marca(settings):
    settings.DEMO_ACCESO_DIRECTO = True
    settings.ES_DEMO_LOCAL = False
    settings.ES_DESARROLLO_LOCAL = False
    assert not acceso_directo_demo()


def test_correo_no_se_activa_en_demo_directa(settings):
    settings.ES_DEMO_LOCAL = True
    settings.DEMO_ACCESO_DIRECTO = True
    settings.DEMO_SEGUNDO_FACTOR_CORREO = True
    settings.DEMO_DESTINATARIOS_ACCESO = ("prueba@example.test",)
    assert not habilitado()


def test_comando_rechaza_base_habitual(settings):
    settings.ES_DEMO_LOCAL = True
    with pytest.raises(CommandError, match="base separada"):
        call_command("configurar_accesos_demo", stdout=StringIO())


def test_comando_todas_las_cuentas_e_idempotencia(crear_usuario, settings, tmp_path):
    from apps.cuentas.models import Bitacora, Usuario

    settings.BASE_DIR = tmp_path
    (tmp_path / "datos_demo").mkdir()
    for rol in Rol.values:
        crear_usuario(rol=rol)
    comando = Command(stdout=StringIO())
    with patch("apps.sitio.management.commands.configurar_accesos_demo.exigir_base_demo"):
        comando.handle()
        hashes = list(Usuario.objects.values_list("pk", "password"))
        auditoria = Bitacora.objects.count()
        comando.handle()
    assert all(u.check_password(CLAVE_PERFILES) for u in Usuario.objects.all())
    assert not EmailAddress.objects.filter(verified=False).exists()
    assert hashes == list(Usuario.objects.values_list("pk", "password"))
    assert Bitacora.objects.count() == auditoria


def test_preparar_demo_crea_los_nueve_perfiles_y_preserva_el_rol_elegido(
    settings, tmp_path, empresa
):
    from apps.cuentas.management.commands.cargar_caso import DOMINIO
    from apps.cuentas.models import Usuario
    from apps.cuentas.roles import cambiar_rol_activo, roles_de
    from apps.sitio.management.commands.preparar_demo import Command as PrepararDemo

    settings.ES_DEMO_LOCAL = True
    empresa.codigo = "CL-01"
    empresa.save(update_fields=["codigo"])
    preparar = PrepararDemo(stdout=StringIO())
    preparar._preparar_perfiles(tmp_path)
    assert set(Usuario.objects.values_list("rol", flat=True)) == set(Rol.values)
    administracion = Usuario.objects.get(correo=f"carolina.riquelme@{DOMINIO}")
    assert set(roles_de(administracion)) == {Rol.ADMINISTRACION, Rol.JEFE_COMERCIAL}
    cambiar_rol_activo(administracion, Rol.JEFE_COMERCIAL)
    total = Usuario.objects.count()
    preparar._preparar_perfiles(tmp_path)
    administracion.refresh_from_db()
    assert administracion.rol == Rol.JEFE_COMERCIAL
    assert Usuario.objects.count() == total
    assert administracion.asignaciones_rol.count() == 2


def test_preparar_demo_crea_pedido_de_100_correas_cl01_en_evaluado_sin_duplicados(
    settings, tmp_path, monkeypatch
):
    """CA-111.1 y T16.13: pedido de 100 correas de CL-01 en EVALUADO con materiales suficientes."""
    from django.db.models import Sum

    from apps.catalogo.services import materiales_de_pedido
    from apps.cuentas.models import Bitacora
    from apps.sitio.management.commands.preparar_demo import (
        CANTIDAD_PEDIDO_DEMO_FLUJO,
        CLAVE_PEDIDO_DEMO_FLUJO,
    )
    from apps.sitio.management.commands.preparar_demo import (
        Command as PrepararDemo,
    )
    from apps.ventas.models import EstadoPedido, Pedido

    settings.ES_DEMO_LOCAL = True
    monkeypatch.delenv("CLAVE_DEMO", raising=False)
    call_command("cargar_caso", forzar=True, stdout=StringIO())

    preparar = PrepararDemo(stdout=StringIO())
    preparar._preparar_perfiles(tmp_path)
    pedido = preparar._preparar_pedido_flujo()

    assert pedido.clave_operacion == CLAVE_PEDIDO_DEMO_FLUJO
    assert pedido.cliente.codigo == "CL-01"
    assert pedido.estado == EstadoPedido.EVALUADO
    assert pedido.fecha_sugerida is not None
    total_correas = pedido.lineas.aggregate(total=Sum("cantidad"))["total"]
    assert total_correas == CANTIDAD_PEDIDO_DEMO_FLUJO == 100

    # Materiales suficientes para dar visto bueno y reservar sin faltantes.
    desglose = materiales_de_pedido(pedido)
    assert desglose is not None and desglose.lineas
    assert not desglose.hay_faltantes
    assert all(fila.faltante == 0 for fila in desglose.lineas)

    total_pedidos = Pedido.objects.count()
    total_bitacora = Bitacora.objects.filter(
        entidad="ventas.pedido", entidad_id=str(pedido.pk)
    ).count()
    assert total_bitacora == 2

    # Reintento idempotente sin duplicados.
    segundo = preparar._preparar_pedido_flujo()
    assert segundo.pk == pedido.pk
    assert Pedido.objects.count() == total_pedidos
    assert (
        Bitacora.objects.filter(entidad="ventas.pedido", entidad_id=str(pedido.pk)).count()
        == total_bitacora
    )
