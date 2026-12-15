"""Segundo paso por correo en desarrollo local y demostraciones autorizadas."""

from allauth.mfa.stages import AuthenticateStage
from django.conf import settings


def _cuenta_defensa(usuario):
    return bool(
        usuario
        and getattr(settings, "DEFENSA_DESTINATARIOS_CORREO", ())
        and usuario.correo.lower().endswith("@defensa.correas-itata.test")
    )


def enlace_defensa(usuario):
    """Cuenta de evaluación que confirma el ingreso con un enlace por correo."""
    return _cuenta_defensa(usuario) and getattr(settings, "DEFENSA_ENLACE_CORREO", True)


def defensa_sin_enlace(usuario):
    """Cuenta de evaluación con el enlace desactivado: ingresa solo con la contraseña."""
    return _cuenta_defensa(usuario) and not getattr(settings, "DEFENSA_ENLACE_CORREO", True)


class AutenticarConEnlaceDefensa(AuthenticateStage):
    def _should_handle(self, request):
        return not _cuenta_defensa(self.login.user) and super()._should_handle(request)


def acceso_directo_demo():
    """Excepción explícita de presentación; nunca se admite en producción habitual."""
    return bool(
        (
            getattr(settings, "ES_DEMO_LOCAL", False)
            or getattr(settings, "ES_DESARROLLO_LOCAL", False)
        )
        and getattr(settings, "DEMO_ACCESO_DIRECTO", False)
    )


def habilitado():
    return bool(
        (
            getattr(settings, "ES_DEMO_LOCAL", False)
            or getattr(settings, "ES_DESARROLLO_LOCAL", False)
        )
        and not acceso_directo_demo()
        and getattr(settings, "DEMO_SEGUNDO_FACTOR_CORREO", False)
        and getattr(settings, "DEMO_DESTINATARIOS_ACCESO", ())
    )
