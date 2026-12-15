from django.contrib.auth.decorators import login_required, permission_required
from django.core.paginator import Paginator
from django.http import HttpRequest, HttpResponse
from django.shortcuts import render
from django.views.decorators.http import require_safe

from .models import Bitacora


@login_required
@permission_required("cuentas.ver_bitacora", raise_exception=True)
@require_safe
def bitacora(request: HttpRequest) -> HttpResponse:
    busqueda = request.GET.get("accion", "").strip()[:80]
    registros = Bitacora.objects.select_related("usuario")
    if busqueda:
        registros = registros.filter(accion__icontains=busqueda)
    pagina = Paginator(registros, 40).get_page(request.GET.get("pagina"))
    return render(request, "cuentas/bitacora.html", {"pagina": pagina, "busqueda": busqueda})
