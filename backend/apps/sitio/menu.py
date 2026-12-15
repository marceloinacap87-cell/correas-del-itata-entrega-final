"""Menú de trabajadores agrupado por área (HU-78).

Cada enlace conserva el permiso o rol que ya exigía la barra anterior de base.html; un grupo
sin enlaces visibles no se muestra, así cada rol ve solo sus áreas. La vista sigue revisando
el permiso: el menú solo evita mostrar lo que la persona no puede abrir.
"""

from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any, cast

from django.http import HttpRequest
from django.urls import reverse

from apps.cuentas.models import ROLES_TRABAJADORES, Rol, Usuario


@dataclass(frozen=True)
class Enlace:
    """Un enlace del menú: texto, nombre de URL y cuándo se marca como página actual."""

    texto: str
    url_name: str
    visible: Callable[[Any], bool]
    actual_urls: tuple[str, ...] = ()
    actual_apps: tuple[str, ...] = ()
    fragmento: str | None = None


@dataclass
class EnlaceMenu:
    texto: str
    url: str
    actual: bool


@dataclass
class GrupoMenu:
    nombre: str
    identificador: str
    enlaces: list[EnlaceMenu] = field(default_factory=list)

    @property
    def actual(self) -> bool:
        return any(enlace.actual for enlace in self.enlaces)


def _perm(permiso: str) -> Callable[[Any], bool]:
    return lambda u: u.has_perm(permiso)


GRUPOS: tuple[tuple[str, str, tuple[Enlace, ...]], ...] = (
    (
        "Ventas",
        "ventas",
        (
            Enlace(
                "Pedidos", "ventas:bandeja", _perm("ventas.ver_bandeja"), actual_apps=("ventas",)
            ),
            Enlace(
                "Precios",
                "catalogo:precios",
                _perm("catalogo.ver_precios"),
                actual_apps=("catalogo",),
            ),
            Enlace(
                "Catálogo web",
                "catalogo_web:lista",
                _perm("catalogo.gestionar_catalogo_web"),
                actual_apps=("catalogo_web",),
            ),
            Enlace(
                "Solicitudes mayoristas",
                "solicitudes_mayoristas",
                _perm("cuentas.revisar_solicitud_mayorista"),
                actual_urls=("solicitudes_mayoristas", "solicitud_mayorista_detalle"),
            ),
        ),
    ),
    (
        "Producción",
        "produccion",
        (
            Enlace(
                "Taller",
                "produccion:escanear",
                _perm("produccion.registrar_avance"),
                actual_urls=("escanear", "taller_lote"),
            ),
            Enlace(
                "Órdenes de producción",
                "produccion:bandeja",
                _perm("produccion.ver_ordenes"),
                actual_urls=("bandeja", "conflictos", "detalle", "corte", "etiqueta"),
            ),
            Enlace(
                "Planificación",
                "planificacion:configurar",
                _perm("planificacion.configurar_taller"),
                actual_urls=("configurar", "estacion", "recalibracion"),
            ),
            Enlace(
                "Gantt",
                "planificacion:gantt",
                _perm("planificacion.configurar_taller"),
                actual_urls=("gantt",),
            ),
        ),
    ),
    (
        "Abastecimiento",
        "abastecimiento",
        (
            Enlace(
                "Materiales",
                "materiales:lista",
                _perm("catalogo.ver_materiales"),
                actual_apps=("materiales",),
            ),
            Enlace(
                "Inventario",
                "inventario",
                _perm("inventario.registrar_movimiento"),
                actual_urls=("inventario", "conteos"),
            ),
            Enlace(
                "Recepción de terminados",
                "recepciones_bodega",
                _perm("produccion.recibir_lote"),
            ),
            Enlace(
                "Proyección",
                "proyeccion",
                _perm("compras.tramitar_orden"),
                actual_urls=("proyeccion", "temporada"),
            ),
            Enlace(
                "Compras",
                "ordenes_compra",
                _perm("compras.tramitar_orden"),
                actual_urls=("ordenes_compra",),
            ),
            Enlace(
                "Proveedores",
                "condiciones_proveedores",
                _perm("compras.tramitar_orden"),
            ),
        ),
    ),
    (
        "Configuración",
        "configuracion",
        (
            Enlace(
                "Privacidad y derechos",
                "privacidad:gestion",
                _perm("privacidad.gestionar"),
                actual_apps=("privacidad",),
            ),
            Enlace(
                "Usuarios",
                "usuarios:lista",
                _perm("cuentas.administrar_usuarios"),
                actual_apps=("usuarios",),
            ),
            Enlace(
                "Sitio público",
                "sitio:configurar",
                _perm("sitio.configurar_sitio"),
                actual_urls=("configurar",),
            ),
            Enlace(
                "Carga de datos",
                "cargas:inicio",
                _perm("inventario.cargar_datos"),
                actual_apps=("cargas",),
            ),
            Enlace(
                "Preguntas frecuentes",
                "sitio:preguntas",
                _perm("sitio.configurar_sitio"),
                actual_urls=("preguntas", "pregunta_editar"),
            ),
        ),
    ),
)

FINANZAS = (
    "Finanzas",
    "finanzas",
    (
        Enlace("Documentos y cobranza", "finanzas", _perm("facturacion.gestionar_documentos")),
        Enlace("Buscar facturas", "buscar_facturas", _perm("facturacion.gestionar_documentos")),
        Enlace("Facturar período", "factura_periodo", _perm("facturacion.emitir_periodo")),
        Enlace(
            "Resumen de facturación", "resumen_facturacion", _perm("facturacion.emitir_periodo")
        ),
        Enlace("Pagos a proveedores", "cuentas_proveedores", _perm("compras.gestionar_cuentas")),
        Enlace("Exportar contabilidad", "exportar_contabilidad", _perm("cuentas.ver_costos")),
    ),
)

MENU_POR_ROL: dict[str, tuple[str, ...]] = {
    # CA-91.1: el dueño ve solo Panel, Decisiones, BI, Bitácora y Usuarios. El pronóstico
    # sigue disponible por URL y desde su panel; Trabajos, bajo los roles de sección.
    Rol.DUENO: ("dueno",),
    Rol.ADMINISTRACION: ("configuracion", "pronostico"),
    Rol.OPERARIO: ("produccion",),
    Rol.FINANZAS: ("finanzas",),
    Rol.JEFE_PRODUCCION: ("produccion", "pronostico"),
    Rol.JEFE_BODEGA: ("abastecimiento", "pronostico"),
    Rol.JEFE_COMERCIAL: ("ventas", "pronostico"),
}
MENU_PRONOSTICO = (
    "Planificación",
    "pronostico",
    (
        Enlace(
            "Pronóstico y planificación",
            "motor_predictivo",
            lambda usuario: usuario.is_active,
            actual_urls=("motor_predictivo", "motor_predictivo_detalle"),
        ),
    ),
)

MENU_DUENO = (
    "Panel del dueño",
    "dueno",
    (
        Enlace("Panel", "inicio", lambda usuario: usuario.is_active),
        Enlace("Decisiones", "decisiones", _perm("ventas.aprobar_pedido")),
        Enlace("BI", "bi:panel", _perm("bi.ver_panel"), actual_apps=("bi",)),
        Enlace("Bitácora", "bitacora", _perm("cuentas.ver_bitacora")),
        # D-73: sexta entrada pedida por el usuario; abre el análisis visual y se marca
        # también en sus subpáginas y en el motor predictivo.
        Enlace(
            "Gráficos",
            "analisis",
            _perm("cuentas.ver_bitacora"),
            actual_urls=(
                "analisis",
                "calidad_historicos",
                "motor_predictivo",
                "motor_predictivo_detalle",
                "comparacion",
                "comparacion_detalle",
            ),
        ),
        Enlace(
            "Usuarios",
            "usuarios:lista",
            _perm("cuentas.administrar_usuarios"),
            actual_apps=("usuarios",),
        ),
    ),
)


def _es_actual(enlace: Enlace, request: HttpRequest) -> bool:
    coincidencia = getattr(request, "resolver_match", None)
    if coincidencia is None or enlace.fragmento:
        return False
    app = coincidencia.app_name
    nombre = coincidencia.url_name
    if enlace.actual_urls:
        # Con app: "configurar" existe en sitio y en planificación; se compara el nombre completo.
        espacio, _, _ = enlace.url_name.rpartition(":")
        return nombre in enlace.actual_urls and app == espacio
    if enlace.actual_apps:
        return app in enlace.actual_apps
    return coincidencia.view_name == enlace.url_name


def es_trabajador(usuario: Any) -> bool:
    """Personal de la empresa (todo usuario con sesión que no es cliente)."""
    return bool(usuario.is_authenticated) and usuario.rol in ROLES_TRABAJADORES


def menu_trabajador(request: HttpRequest) -> list[GrupoMenu]:
    """Grupos con los enlaces que el usuario puede abrir; vacío para visitantes y clientes."""
    usuario = request.user
    if not es_trabajador(usuario):
        return []
    grupos = []
    grupos_del_rol = MENU_POR_ROL.get(cast(Usuario, usuario).rol, ())
    for nombre, identificador, enlaces in (*GRUPOS, FINANZAS, MENU_DUENO, MENU_PRONOSTICO):
        if identificador not in grupos_del_rol:
            continue
        grupo = GrupoMenu(nombre, identificador)
        for enlace in enlaces:
            if enlace.visible(usuario):
                grupo.enlaces.append(
                    EnlaceMenu(
                        enlace.texto,
                        reverse(enlace.url_name, fragment=enlace.fragmento),
                        _es_actual(enlace, request),
                    )
                )
        if grupo.enlaces:
            grupos.append(grupo)
    return grupos
