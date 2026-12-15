"""Derivación al dueño cuando una sección no tiene cuentas asignadas."""

from apps.cuentas.models import AsignacionRol, Rol


def responsable_de(rol: Rol) -> Rol:
    existe = AsignacionRol.objects.filter(
        rol=rol, revocado_en__isnull=True, usuario__is_active=True
    ).exists()
    return rol if existe else Rol.DUENO
