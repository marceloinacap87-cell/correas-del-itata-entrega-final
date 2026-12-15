"""Rutas raíz del sitio."""

from allauth.account.decorators import secure_admin_login
from django.conf import settings
from django.conf.urls.static import static
from django.contrib import admin
from django.urls import include, path
from drf_spectacular.views import SpectacularAPIView

from apps.bi.views import redirigir_a_bi
from apps.compras import views as compras
from apps.compras import views_disponibilidad, views_ordenes
from apps.compras.cuentas import condiciones_proveedores, proveedores
from apps.compras.temporada import temporada
from apps.cuentas import views as cuentas
from apps.cuentas import views_ingreso as ingreso
from apps.cuentas import views_mayoristas as mayoristas
from apps.cuentas import views_roles
from apps.cuentas.views_bitacora import bitacora
from apps.facturacion.exportaciones import exportar
from apps.facturacion.views_buscar import buscar_facturas
from apps.facturacion.views_impresion import enviar_documento_correo, imprimir_documento
from apps.facturacion.views_periodo import factura_periodo
from apps.facturacion.views_resumen import resumen_facturacion
from apps.indicadores import views_analitica, views_predictivo
from apps.indicadores.operacion import tablero, tarifas_laborales
from apps.indicadores.views import comparacion
from apps.inventario import views_movimientos, views_pt
from apps.planificacion.api_programacion import programacion as api_programacion
from apps.produccion import sincronizacion, views_recepciones
from apps.sitio import views_publicas
from apps.tienda import views_cuenta as mi_cuenta
from apps.ventas.api_evaluacion import evaluacion as api_evaluacion
from apps.ventas.api_simulacion import simulacion as api_simulacion
from apps.ventas.courier_api import evento_courier
from apps.ventas.datos_personales import datos_personales

# El admin no tiene su propio ingreso: redirige a allauth, que exige MFA y limita intentos.
admin.site.login = secure_admin_login(admin.site.login)  # type: ignore[method-assign]

urlpatterns = [
    path("notificaciones/", include("apps.notificaciones.urls")),
    path("", include("apps.privacidad.urls")),
    # Portada pública; con sesión iniciada delega en cuentas.inicio (pantalla de cada rol).
    path("", views_publicas.portada, name="inicio"),
    # Sitio público (catálogo, Nosotros, contacto, legales, robots y sitemap) y /sitio/configurar/.
    path("", include("apps.sitio.urls")),
    path("salud/", cuentas.salud, name="salud"),
    # Accesos separados (HU-72) y cuentas de clientes (HU-69, HU-70, HU-74).
    path("ingresar/", ingreso.ingreso_clientes, name="ingreso_clientes"),
    path("equipo/ingresar/", ingreso.ingreso_trabajadores, name="ingreso_trabajadores"),
    path("equipo/elegir-rol/", views_roles.elegir, name="elegir_rol"),
    path("equipo/rol/", views_roles.cambiar, name="cambiar_rol_activo"),
    path("equipo/vista/", views_roles.cambiar_vista, name="cambiar_vista_dueno"),
    path("equipo/", include("apps.flujo.urls")),
    path("crear-cuenta/", ingreso.crear_cuenta, name="crear_cuenta"),
    path("crear-cuenta/por-menor/", ingreso.crear_cuenta_por_menor, name="crear_cuenta_por_menor"),
    path("crear-cuenta/mayorista/", ingreso.crear_cuenta_mayorista, name="crear_cuenta_mayorista"),
    path("solicitud-mayorista/", mayoristas.solicitud_mayorista, name="solicitud_mayorista"),
    path("mi-cuenta/", mi_cuenta.mi_cuenta, name="mi_cuenta"),
    path("mi-cuenta/encargos/<int:numero>/", mi_cuenta.mi_encargo, name="mi_encargo"),
    path("cuentas-mayoristas/", mayoristas.solicitudes_mayoristas, name="solicitudes_mayoristas"),
    path(
        "cuentas-mayoristas/actividades/",
        mayoristas.actividades_mayoristas,
        name="actividades_mayoristas",
    ),
    path(
        "cuentas-mayoristas/actividades/<str:codigo>/",
        mayoristas.actividades_mayoristas,
        name="actividad_mayorista",
    ),
    path(
        "cuentas-mayoristas/<int:solicitud_id>/",
        mayoristas.solicitud_mayorista_detalle,
        name="solicitud_mayorista_detalle",
    ),
    path("bitacora/", bitacora, name="bitacora"),
    path("decisiones/", cuentas.decisiones, name="decisiones"),
    path("clientes/<int:cliente_id>/datos/", datos_personales, name="datos_personales"),
    path("contabilidad/exportar/", exportar, name="exportar_contabilidad"),
    path("facturacion/buscar/", buscar_facturas, name="buscar_facturas"),
    path("facturacion/periodo/", factura_periodo, name="factura_periodo"),
    path(
        "facturacion/documento/<int:pk>/",
        imprimir_documento,
        name="imprimir_documento",
    ),
    path(
        "facturacion/documento/<int:pk>/enviar/",
        enviar_documento_correo,
        name="enviar_documento_correo",
    ),
    path("facturacion/resumen/", resumen_facturacion, name="resumen_facturacion"),
    path("finanzas/", cuentas.finanzas, name="finanzas"),
    path("pedidos/", include("apps.ventas.urls")),
    path("planificacion/", include("apps.planificacion.urls")),
    path("produccion/", include("apps.produccion.urls")),
    path("api/taller/lotes/", sincronizacion.lotes, name="taller_lotes_api"),
    path("api/courier/eventos/", evento_courier, name="evento_courier"),
    path("api/v1/pedidos/<int:numero>/evaluacion/", api_evaluacion, name="api_evaluacion"),
    path("api/v1/simulaciones/", api_simulacion, name="api_simulacion"),
    path("api/v1/programacion/", api_programacion, name="api_programacion"),
    path("api/taller/sincronizar/", sincronizacion.sincronizar, name="taller_sincronizar_api"),
    path("precios/", include("apps.catalogo.urls")),
    path("catalogo-web/", include("apps.catalogo.urls_web")),
    path("materiales/", include("apps.catalogo.urls_materiales")),
    path("portal/", include("apps.portal.urls")),
    path("bi/", include("apps.bi.urls")),
    path("analisis/bi/", redirigir_a_bi, {"area": "general"}, name="analisis_redirigir_bi"),
    path(
        "indicadores/bi/", redirigir_a_bi, {"area": "produccion"}, name="indicadores_redirigir_bi"
    ),
    path("indicadores/comparacion/", comparacion, name="comparacion"),
    path("indicadores/", tablero, name="tablero"),
    path("analisis/", views_analitica.analisis, name="analisis"),
    path("analisis/motor/", views_predictivo.motor, name="motor_predictivo"),
    path(
        "analisis/motor/<int:ejecucion_id>/",
        views_predictivo.motor,
        name="motor_predictivo_detalle",
    ),
    path("analisis/exportar/", views_analitica.exportar, name="exportar_historicos"),
    path("analisis/calidad/", views_analitica.centro_calidad, name="calidad_historicos"),
    path("analisis/calidad/revisar/", views_analitica.guardar_revision, name="revisar_historico"),
    path("analisis/calidad/sin-stock/", views_analitica.guardar_ventana, name="ventana_sin_stock"),
    path("indicadores/tarifas/", tarifas_laborales, name="tarifas_laborales"),
    path("indicadores/comparacion/<int:corrida_id>/", comparacion, name="comparacion_detalle"),
    path("tienda/", include("apps.tienda.urls")),
    path("usuarios/", include("apps.cuentas.urls_usuarios")),
    path("cargas/", include("apps.inventario.urls")),
    path("compras/proyeccion/", compras.proyeccion, name="proyeccion"),
    path(
        "compras/disponibilidad/",
        views_disponibilidad.disponibilidad,
        name="disponibilidad_materiales",
    ),
    path(
        "compras/disponibilidad/<int:evaluacion_id>/",
        views_disponibilidad.detalle,
        name="evaluacion_abastecimiento",
    ),
    path(
        "compras/disponibilidad/<int:evaluacion_id>/aplicar/",
        views_disponibilidad.aplicar,
        name="aplicar_abastecimiento",
    ),
    path("compras/temporada/", temporada, name="temporada"),
    path("compras/cuentas/", proveedores, name="cuentas_proveedores"),
    path("compras/proveedores/", condiciones_proveedores, name="condiciones_proveedores"),
    path("compras/ordenes/", views_ordenes.ordenes, name="ordenes_compra"),
    path("compras/ordenes/aprobar/", views_ordenes.aprobar, name="aprobar_orden_compra"),
    path("compras/mezcla/", views_ordenes.configurar_mezcla, name="configurar_mezcla_compras"),
    path("compras/deuda/", views_ordenes.confirmar_deuda, name="confirmar_deuda_proveedor"),
    path(
        "compras/ordenes/<int:orden_id>/emitir/", views_ordenes.emitir, name="emitir_orden_compra"
    ),
    path(
        "compras/lineas/<int:linea_id>/recibir/", views_ordenes.recibir, name="recibir_linea_compra"
    ),
    path("inventario/", views_movimientos.inventario, name="inventario"),
    path(
        "inventario/terminados/",
        views_pt.productos_terminados,
        name="inventario_terminados",
    ),
    path("bodega/recepciones/", views_recepciones.recepciones, name="recepciones_bodega"),
    path("inventario/conteos/", views_movimientos.conteos, name="conteos"),
    path(
        "inventario/pedidos/<int:numero>/revisar/",
        views_movimientos.revisar_pedido,
        name="revisar_materiales_pedido",
    ),
    path(
        "inventario/<int:movimiento_id>/aprobar/", views_movimientos.aprobar, name="aprobar_ajuste"
    ),
    # Va antes de allauth para anular su pantalla de cambio de correo (D-22).
    path("cuentas/email/", cuentas.correo_bloqueado, name="correo_bloqueado"),
    # Antes de allauth: /cuentas/login/ reparte entre los dos accesos, /cuentas/signup/ va al
    # registro de clientes y el inicio con Google lleva la CSP que admite el envío a Google.
    path("cuentas/login/", ingreso.ingreso_allauth, name="account_login"),
    path("cuentas/signup/", ingreso.registro_allauth, name="account_signup"),
    path(
        "cuentas/2fa/totp/activate/",
        ingreso.ActivarAutenticador.as_view(),
        name="mfa_activate_totp",
    ),
    path("cuentas/google/login/", ingreso.google_login, name="google_login"),
    path(
        "cuentas/login/code/confirm/",
        ingreso.ConfirmarAcceso.as_view(),
        name="account_confirm_login_code",
    ),
    path("cuentas/", include("allauth.urls")),
    path("administracion-sitio/", admin.site.urls),
    path("api/v1/schema/", SpectacularAPIView.as_view(), name="api-schema"),
]

# Fotos y video del catálogo: en desarrollo los sirve Django; en producción, Nginx o Spaces.
if settings.DEBUG:
    urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)

if settings.DEBUG and "debug_toolbar" in settings.INSTALLED_APPS:
    urlpatterns.append(path("__debug__/", include("debug_toolbar.urls")))
