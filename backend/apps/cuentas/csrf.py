"""Respuesta a los rechazos CSRF: JSON en la API y la página 403 habitual en el resto."""

from django.http import HttpRequest, HttpResponse, JsonResponse
from django.shortcuts import render

MENSAJE_API = "La página quedó desactualizada. Recárgala para continuar."
# En HTML, el 403 habitual habla de permisos y confunde cuando la causa es un token vencido.
MENSAJE_HTML = "La página quedó desactualizada. Recárgala e intenta de nuevo."


def rechazo_csrf(request: HttpRequest, reason: str = "") -> HttpResponse:
    """Vista de `CSRF_FAILURE_VIEW`.

    Las islas React y la PWA leen `detalle` de las respuestas JSON de /api/; una página HTML
    de Django no se puede mostrar ahí. El motivo técnico (`reason`) no se expone: Django ya lo
    registra en el logger `django.security.csrf`.
    """
    if request.path_info.startswith("/api/"):
        return JsonResponse({"detalle": MENSAJE_API}, status=403)
    return render(request, "403.html", {"mensaje_rechazo": MENSAJE_HTML}, status=403)
