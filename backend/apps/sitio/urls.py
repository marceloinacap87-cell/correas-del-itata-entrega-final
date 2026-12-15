"""Rutas del sitio público (HU-65 a HU-68) y de su configuración por el dueño (HU-60).

Se incluye en la raíz: las páginas públicas quedan en /catalogo/, /nosotros/, /contacto/,
/privacidad/, /terminos/, /robots.txt y /sitemap.xml, y la configuración en /sitio/configurar/.
La portada es la ruta raíz "inicio" (config/urls.py), porque con sesión lleva a cada rol.
"""

from django.urls import path

from . import views, views_preguntas, views_publicas

app_name = "sitio"

urlpatterns = [
    path("sitio/configurar/", views.configurar, name="configurar"),
    path("sitio/preguntas/", views_preguntas.administrar_preguntas, name="preguntas"),
    path(
        "sitio/preguntas/<int:pk>/", views_preguntas.administrar_preguntas, name="pregunta_editar"
    ),
    path("api/v1/preguntas/", views_preguntas.buscar_preguntas, name="buscar_preguntas"),
    path("sitio/configurar/hitos/nuevo/", views.hito_historia, name="hito_nuevo"),
    path("sitio/configurar/hitos/<int:pk>/", views.hito_historia, name="hito_editar"),
    path("catalogo/", views_publicas.catalogo, name="catalogo"),
    path("catalogo/<slug:slug>/", views_publicas.producto, name="producto"),
    path("nosotros/", views_publicas.nosotros, name="nosotros"),
    path("contacto/", views_publicas.contacto, name="contacto"),
    path("privacidad/", views_publicas.privacidad, name="privacidad"),
    path("terminos/", views_publicas.terminos, name="terminos"),
    path("robots.txt", views_publicas.robots, name="robots"),
    path("sitemap.xml", views_publicas.sitemap, name="sitemap"),
]
