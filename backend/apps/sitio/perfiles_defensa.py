"""Altas de cuentas de evaluación con los roles normales de la aplicación."""

import os

from allauth.account.models import EmailAddress
from django.contrib.auth.password_validation import validate_password
from django.core.management import CommandError

from apps.cuentas.models import Rol, Usuario
from apps.cuentas.roles import roles_de
from apps.sitio.clave_demo import CLAVE_PERFILES

DOMINIO = "defensa.correas-itata.test"
PERFILES = (
    ("dueno", "Dueño", Rol.DUENO),
    ("administracion", "Administración", Rol.ADMINISTRACION),
    ("operario", "Operario de corte", Rol.OPERARIO),
    ("operario2", "Operario de terminación", Rol.OPERARIO),
    ("comercial", "Comercial", Rol.JEFE_COMERCIAL),
    ("bodega", "Bodega", Rol.JEFE_BODEGA),
    ("produccion", "Producción", Rol.JEFE_PRODUCCION),
    ("finanzas", "Finanzas", Rol.FINANZAS),
    ("cliente", "Cliente empresa", Rol.CLIENTE_EMPRESA),
)


def preparar_perfiles(cliente, *, clave_compartida=False):
    perfiles = {}
    claves_nuevas = set()
    for alias, etiqueta, rol in PERFILES:
        correo = f"{alias}@{DOMINIO}"
        nombre = f"{etiqueta} de evaluación"
        vinculada = cliente if rol == Rol.CLIENTE_EMPRESA else None
        usuario = Usuario.objects.filter(correo__iexact=correo).first()
        if usuario is None:
            variable = f"DEFENSA_CLAVE_{alias.upper()}"
            clave = CLAVE_PERFILES if clave_compartida else os.environ.get(variable)
            if not clave_compartida:
                if not clave or clave in claves_nuevas:
                    raise CommandError(f"Define una contraseña distinta en {variable}.")
                validate_password(clave, Usuario(correo=correo, nombre=nombre))
                claves_nuevas.add(clave)
            usuario = Usuario.objects.create_user(
                correo, clave, nombre=nombre, rol=rol, cliente=vinculada
            )
            EmailAddress.objects.create(user=usuario, email=correo, verified=True, primary=True)
        elif (
            usuario.nombre != nombre
            or not usuario.is_active
            or roles_de(usuario) != [rol]
            or usuario.rol != rol
            or usuario.cliente_id != (vinculada.pk if vinculada else None)
            or usuario.is_superuser
            or (not clave_compartida and not usuario.has_usable_password())
        ):
            raise CommandError(f"La cuenta {correo} existe y no coincide con el perfil previsto.")
        elif clave_compartida and not usuario.check_password(CLAVE_PERFILES):
            usuario.set_password(CLAVE_PERFILES)
            usuario.save(update_fields=["password"])
        perfiles[alias] = usuario
    return perfiles
