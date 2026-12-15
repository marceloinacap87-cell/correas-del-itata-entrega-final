"""Sitio público (HU-65 a HU-68): portada, catálogo, Nosotros, contacto, legales y SEO.

Todo se lee de la configuración del sitio (procesador `sitio`) y del catálogo web
(`apps.catalogo.catalogo_web`): las plantillas no tienen datos escritos a mano. Las páginas
públicas solo muestran el precio para consumidores o el rango para cotizar; nunca precios por
cliente o canal empresa, costos ni datos internos.
"""

from collections import defaultdict

from django.http import Http404, HttpRequest, HttpResponse
from django.shortcuts import render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_safe

from apps.catalogo.catalogo_web import catalogo_publico, categorias_publicas, productos_publicos
from apps.catalogo.models import Categoria, nombre_color
from apps.cuentas import views as cuentas
from apps.cuentas.mayoristas import destino_mayorista

from .models import HitoHistoria

# La portada muestra a lo más estas tarjetas; el resto queda en /catalogo/.
LIMITE_PORTADA = 12

# Páginas que van en el sitemap (nombre de URL), en el orden en que se listan.
PAGINAS_PUBLICAS = (
    "inicio",
    "sitio:catalogo",
    "sitio:nosotros",
    "sitio:contacto",
    "tienda:inicio",
    "sitio:privacidad",
    "sitio:terminos",
)


def _categoria_pedida(request: HttpRequest, categorias: list[Categoria]) -> Categoria | None:
    """La categoría de `?categoria=slug`; 404 si no es una categoría pública."""
    slug = request.GET.get("categoria", "").strip()
    if not slug:
        return None
    for categoria in categorias:
        if categoria.slug == slug:
            return categoria
    raise Http404("No existe esa categoría.")


def portada(request: HttpRequest) -> HttpResponse:
    """Portada para visitantes y clientes; el equipo conserva su pantalla de trabajo."""
    if request.user.is_authenticated and getattr(request.user, "es_trabajador", False):
        return cuentas.inicio(request)
    if request.method not in ("GET", "HEAD"):
        return HttpResponse(status=405, headers={"Allow": "GET, HEAD"})
    categorias = categorias_publicas()
    tarjetas = catalogo_publico(timezone.localdate())
    return render(
        request,
        "sitio/portada.html",
        {
            "categorias": categorias,
            "tarjetas": tarjetas[:LIMITE_PORTADA],
            "catalogo_completo": len(tarjetas) <= LIMITE_PORTADA,
            "hay_mas": len(tarjetas) > LIMITE_PORTADA,
        },
    )


@require_safe
def catalogo(request: HttpRequest) -> HttpResponse:
    """Catálogo completo con filtro por categoría (`?categoria=slug`, funciona sin JavaScript)."""
    categorias = categorias_publicas()
    categoria = _categoria_pedida(request, categorias)
    return render(
        request,
        "sitio/catalogo.html",
        {
            "categorias": categorias,
            "categoria": categoria,
            "tarjetas": catalogo_publico(timezone.localdate(), categoria),
            "catalogo_completo": categoria is None,
        },
    )


@require_safe
@never_cache
def producto(request: HttpRequest, slug: str) -> HttpResponse:
    fichas = catalogo_publico(timezone.localdate(), slug=slug)
    if not fichas:
        raise Http404("No encontramos ese producto.")
    tarjeta = fichas[0]
    url_mayorista, estado_mayorista = destino_mayorista(request.user, tarjeta.producto)
    variantes_por_color = defaultdict(list)
    for color, largo in (
        tarjeta.producto.variantes.filter(activa=True)
        .order_by("color", "largo_cm")
        .values_list("color", "largo_cm")
    ):
        variantes_por_color[color].append(largo)
    return render(
        request,
        "sitio/producto.html",
        {
            "tarjeta": tarjeta,
            "url_mayorista": url_mayorista,
            "estado_mayorista": estado_mayorista,
            "variantes": [
                (nombre_color(color), largos) for color, largos in variantes_por_color.items()
            ],
        },
    )


@require_safe
def nosotros(request: HttpRequest) -> HttpResponse:
    return render(
        request, "sitio/nosotros.html", {"hitos": HitoHistoria.objects.filter(activo=True)}
    )


@require_safe
def contacto(request: HttpRequest) -> HttpResponse:
    return render(request, "sitio/contacto.html")


@require_safe
def privacidad(request: HttpRequest) -> HttpResponse:
    from apps.privacidad.views import politica

    return politica(request)


@require_safe
def terminos(request: HttpRequest) -> HttpResponse:
    return render(request, "sitio/legal.html", {"pagina": "terminos"})


@require_safe
def robots(request: HttpRequest) -> HttpResponse:
    """robots.txt: permite todo lo público y apunta al sitemap.

    No lista rutas internas: nombrarlas aquí las daría a conocer. Las páginas internas exigen
    sesión y llevan `noindex`.
    """
    lineas = [
        "User-agent: *",
        f"Disallow: {reverse('tienda:checkout')}",
        "Allow: /",
        f"Sitemap: {request.build_absolute_uri(reverse('sitio:sitemap'))}",
    ]
    return HttpResponse("\n".join(lineas) + "\n", content_type="text/plain; charset=utf-8")


@require_safe
def sitemap(request: HttpRequest) -> HttpResponse:
    """sitemap.xml con las páginas públicas (sin filtros ni páginas internas)."""
    direcciones = [request.build_absolute_uri(reverse(nombre)) for nombre in PAGINAS_PUBLICAS]
    direcciones += [
        request.build_absolute_uri(reverse("sitio:producto", args=[slug]))
        for slug in productos_publicos().order_by("slug").values_list("slug", flat=True)
    ]
    return render(
        request,
        "sitio/sitemap.xml",
        {"direcciones": direcciones},
        content_type="application/xml; charset=utf-8",
    )
