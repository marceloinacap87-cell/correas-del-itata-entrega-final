"""allauth omite reautenticación sin contraseña; aquí Google también debe ser reciente."""

import time
from functools import wraps
from urllib.parse import urlencode

from allauth.account.decorators import reauthentication_required
from allauth.account.internal.flows.login import get_authentication_records
from django.shortcuts import render
from django.urls import reverse


def identidad_reciente(vista):
    @wraps(vista)
    def comprobar(request, *args, **kwargs):
        if request.user.has_usable_password():
            return reauthentication_required(vista)(request, *args, **kwargs)
        registros = get_authentication_records(request, request.user)
        recientes = [
            r
            for r in registros
            if r.get("method") == "socialaccount"
            and r.get("provider") == "google"
            and 0 <= time.time() - r.get("at", 0) < 300
        ]
        if recientes:
            return vista(request, *args, **kwargs)
        consulta = urlencode({"next": request.path, "action": "reauthenticate"})
        return render(
            request,
            "privacidad/reauth_google.html",
            {
                "url_google": reverse("google_login") + "?" + consulta,
            },
            status=403,
        )

    return comprobar
