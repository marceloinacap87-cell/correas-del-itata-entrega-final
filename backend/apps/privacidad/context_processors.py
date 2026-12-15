from django.conf import settings

from .models import Aceptacion
from .services import vigente


def aviso(request):
    if not settings.PRIVACIDAD_EXIGIR_POLITICA or not getattr(request.user, "es_cliente", False):
        return {}
    politica = vigente()
    pendiente = (
        politica and not Aceptacion.objects.filter(usuario=request.user, politica=politica).exists()
    )
    return {"privacidad_pendiente": politica if pendiente else None}
