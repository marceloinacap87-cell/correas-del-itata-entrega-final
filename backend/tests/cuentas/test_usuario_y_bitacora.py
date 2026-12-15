"""Usuario propio (correo y rol) y bitácora de solo inserción (RNF-10)."""

import pytest
from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction

from apps.cuentas.models import Bitacora, BitacoraInmutableError, Rol, Usuario
from apps.cuentas.services import registrar

pytestmark = pytest.mark.django_db


def test_usuario_se_identifica_por_correo_normalizado(crear_usuario):
    usuario = crear_usuario(correo="Rodrigo@TalabarteriaChillan.TEST")
    assert usuario.correo == "rodrigo@talabarteriachillan.test"
    assert Usuario.USERNAME_FIELD == "correo"
    assert usuario.check_password("clave-de-prueba-larga")


def test_correo_es_obligatorio_y_unico(crear_usuario):
    with pytest.raises(ValueError, match="correo"):
        Usuario.objects.create_user(correo="", nombre="X", rol=Rol.DUENO)
    crear_usuario(correo="a@talabarteriachillan.test")
    with pytest.raises(ValidationError):
        crear_usuario(correo="a@talabarteriachillan.test")


def test_rol_invalido_se_rechaza():
    with pytest.raises(ValidationError):
        Usuario.objects.create_user(correo="x@talabarteriachillan.test", nombre="X", rol="jefe")


def test_cliente_empresa_exige_cliente_en_la_base_de_datos(crear_usuario):
    usuario = crear_usuario(rol=Rol.OPERARIO)
    usuario.rol = Rol.CLIENTE_EMPRESA
    with pytest.raises(IntegrityError), transaction.atomic():
        usuario.save()


def test_superusuario_queda_como_dueno():
    usuario = Usuario.objects.create_superuser(correo="s@talabarteriachillan.test", nombre="S")
    assert usuario.rol == Rol.DUENO
    assert usuario.is_staff and usuario.is_superuser
    assert not usuario.has_usable_password()


def test_propiedades_de_rol(crear_usuario):
    dueno = crear_usuario(rol=Rol.DUENO, nombre="Rodrigo Sepúlveda")
    operario = crear_usuario(rol=Rol.OPERARIO)
    assert dueno.es_interno and dueno.exige_segundo_factor
    assert not operario.es_interno and not operario.exige_segundo_factor
    assert dueno.get_short_name() == "Rodrigo"
    assert dueno.get_full_name() == "Rodrigo Sepúlveda"
    assert "Rodrigo" in str(dueno)


def test_registrar_guarda_usuario_entidad_y_motivo(crear_usuario):
    dueno = crear_usuario()
    otro = crear_usuario(rol=Rol.OPERARIO)
    entrada = registrar(dueno, "desactivar_usuario", otro, motivo="  Dejó la empresa  ")
    assert entrada.usuario == dueno
    assert entrada.entidad == "cuentas.usuario"
    assert entrada.entidad_id == otro.pk
    assert entrada.motivo == "Dejó la empresa"
    assert entrada.creado_en is not None
    assert "desactivar_usuario" in str(entrada)


def test_registrar_acepta_par_y_rechaza_textos_largos(crear_usuario):
    dueno = crear_usuario()
    entrada = registrar(dueno, "ajuste", ("inventario.movimiento", 7), motivo="x" * 200)
    assert (entrada.entidad, entrada.entidad_id) == ("inventario.movimiento", 7)
    with pytest.raises(ValueError, match="motivo"):
        registrar(dueno, "ajuste", ("inventario.movimiento", 7), motivo="x" * 201)
    with pytest.raises(ValueError, match="acción"):
        registrar(dueno, "a" * 51, ("inventario.movimiento", 7))


def test_registrar_valida_entradas(crear_usuario):
    dueno = crear_usuario()
    with pytest.raises(ValueError, match="acción"):
        registrar(dueno, "", dueno)
    with pytest.raises(ValueError, match="guardada"):
        registrar(dueno, "crear", Usuario(correo="n@x.test", nombre="N", rol=Rol.DUENO))


def test_bitacora_es_inmutable(crear_usuario):
    dueno = crear_usuario()
    entrada = registrar(dueno, "aprobar", dueno)
    entrada.motivo = "cambiado"
    with pytest.raises(BitacoraInmutableError):
        entrada.save()
    with pytest.raises(BitacoraInmutableError):
        entrada.delete()
    with pytest.raises(BitacoraInmutableError):
        Bitacora.objects.all().update(motivo="x")
    with pytest.raises(BitacoraInmutableError):
        Bitacora.objects.all().delete()
    assert Bitacora.objects.get().motivo == ""


def test_bitacora_conserva_el_rol_de_cada_accion(crear_usuario):
    cuenta = crear_usuario(rol=Rol.DUENO)
    con_rol = registrar(cuenta, "registrar", cuenta)
    historica = Bitacora.objects.create(
        usuario=cuenta,
        accion="importar",
        entidad="cuentas.usuario",
        entidad_id=cuenta.pk,
    )
    automatica = registrar(None, "automatizar", cuenta)
    cuenta.rol = Rol.FINANZAS
    otra_accion = registrar(cuenta, "conciliar", cuenta)
    con_rol.refresh_from_db()
    assert con_rol.rol == Rol.DUENO
    assert otra_accion.rol == Rol.FINANZAS
    assert historica.rol == automatica.rol == ""
