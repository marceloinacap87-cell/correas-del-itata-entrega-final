"""Matriz de acceso por rol activo para rutas, recursos y endpoints (HU-90, 01_DISENO.md §2)."""

from apps.cuentas.models import Rol

DUENO = frozenset({Rol.DUENO})
GESTION = DUENO | {Rol.ADMINISTRACION}
COMERCIAL = DUENO | {Rol.JEFE_COMERCIAL}
PRODUCCION = DUENO | {Rol.JEFE_PRODUCCION}
TALLER = PRODUCCION | {Rol.OPERARIO}
BODEGA = DUENO | {Rol.JEFE_BODEGA}
FINANZAS = DUENO | {Rol.FINANZAS}
EMPRESA = frozenset({Rol.CLIENTE_EMPRESA})
CLIENTES = frozenset({Rol.CONSUMIDOR, Rol.CLIENTE_EMPRESA})
TRABAJADORES = frozenset(Rol.values) - CLIENTES
TODOS = frozenset(Rol.values)

# Rutas GET sin parámetros: 200 si el rol activo está autorizado, 403 en caso contrario.
MATRIZ_RUTAS: dict[str, frozenset[str]] = {
    # Sistema y administración
    "usuarios:lista": GESTION,
    "usuarios:nuevo": GESTION,
    "sitio:configurar": GESTION,
    "sitio:hito_nuevo": GESTION,
    "sitio:preguntas": GESTION,
    "privacidad:gestion": GESTION,
    "cargas:inicio": GESTION,
    # Exclusivas del dueño
    "bitacora": DUENO,
    "actividades_mayoristas": DUENO,
    "conteos": DUENO,
    "temporada": DUENO,
    "notificaciones:configurar": DUENO,
    "tablero": DUENO,
    "analisis": DUENO,
    "exportar_historicos": DUENO,
    "calidad_historicos": DUENO,
    "tarifas_laborales": DUENO,
    "comparacion": DUENO,
    "api-schema": DUENO,
    # Motor predictivo: consulta restringida por área (CA-87.16)
    "motor_predictivo": GESTION | {Rol.JEFE_PRODUCCION, Rol.JEFE_BODEGA, Rol.JEFE_COMERCIAL},
    # Comercial
    "ventas:bandeja": COMERCIAL,
    "ventas:nuevo": COMERCIAL,
    "catalogo:precios": COMERCIAL,
    "catalogo:nuevo": COMERCIAL,
    "catalogo_web:lista": COMERCIAL,
    "catalogo_web:producto_nuevo": COMERCIAL,
    "catalogo_web:categorias": COMERCIAL,
    "catalogo_web:colores": COMERCIAL,
    "solicitudes_mayoristas": COMERCIAL,
    # Planificación y producción
    "planificacion:configurar": PRODUCCION,
    "planificacion:gantt": PRODUCCION,
    "planificacion:recalibracion": PRODUCCION,
    "produccion:bandeja": PRODUCCION,
    "produccion:conflictos": PRODUCCION,
    "produccion:escanear": TALLER,
    # Bodega y compras
    "materiales:lista": BODEGA,
    "inventario": BODEGA,
    "recepciones_bodega": BODEGA,
    "proyeccion": BODEGA,
    "disponibilidad_materiales": BODEGA,
    "ordenes_compra": BODEGA,
    "condiciones_proveedores": BODEGA,
    # Finanzas
    "finanzas": FINANZAS,
    "factura_periodo": FINANZAS,
    "resumen_facturacion": FINANZAS,
    "cuentas_proveedores": FINANZAS,
    "exportar_contabilidad": FINANZAS,
    # Portal y cuenta de clientes
    "portal:solicitar": EMPRESA,
    "portal:precios": EMPRESA,
    "portal:mis_pedidos": EMPRESA,
    "mi_cuenta": CLIENTES,
    "privacidad:centro": CLIENTES,
    # Centro de notificaciones personal y bandeja de traspasos
    "notificaciones:centro": TODOS,
    "notificaciones:resumen": TODOS,
    "flujo:por_atender": TRABAJADORES,
    "flujo:trabajos": TRABAJADORES,
    "flujo:tablero": DUENO | FINANZAS | PRODUCCION | BODEGA | COMERCIAL,
    "bi:panel": DUENO | FINANZAS | PRODUCCION | BODEGA | COMERCIAL,
}

# Pantallas GET que reciben un número de pedido.
TRAZABILIDAD = DUENO | FINANZAS | PRODUCCION | BODEGA | COMERCIAL
INTERNOS_TRABAJO = TRABAJADORES - {Rol.OPERARIO}
MATRIZ_PEDIDO_GET: dict[str, frozenset[str]] = {
    "ventas:detalle": COMERCIAL,
    "ventas:trazabilidad": TRAZABILIDAD,
    "flujo:trabajo_detalle": INTERNOS_TRABAJO,
    "flujo:doc_boleta_operativa": DUENO | COMERCIAL | BODEGA | FINANZAS,
    "ventas:despachos": COMERCIAL | BODEGA,
    "ventas:avisos": COMERCIAL,
    "ventas:alternativas": COMERCIAL,
    "ventas:simular": PRODUCCION,
    "ventas:cambios": DUENO,
    "ventas:documentos": FINANZAS,
    "ventas:cobranza": FINANZAS,
    "ventas:costo_real": FINANZAS,
    "produccion:preparar": PRODUCCION,
}

# Acciones POST que reciben un número de pedido (roles no autorizados reciben 403).
MATRIZ_PEDIDO_POST: dict[str, frozenset[str]] = {
    "ventas:evaluar": COMERCIAL,
    "ventas:decidir_propuesta": DUENO,
    "ventas:conciliar_webpay": FINANZAS,
    "revisar_materiales_pedido": BODEGA,
    "produccion:preparar": PRODUCCION,
}

# Endpoints API autenticados: (ruta, método, roles autorizados, código para no autorizados).
MATRIZ_API: tuple[tuple[str, str, frozenset[str], int], ...] = (
    ("api_programacion", "GET", PRODUCCION, 403),
    ("api_evaluacion", "POST", COMERCIAL, 403),
    ("api_simulacion", "POST", PRODUCCION, 403),
    ("taller_lotes_api", "GET", TALLER, 401),
    ("taller_sincronizar_api", "POST", TALLER, 401),
)
