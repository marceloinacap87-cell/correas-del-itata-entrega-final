# Plan técnico I17

## 1. Lista, ficha y permisos (HU-112)

Usar `Pedido` como raíz. Extender las consultas de ventas y flujo con filtros paginados y reutilizar `_etapas_en_lote()` de `apps/flujo/tablero.py` para etapa y sección sin consultas N+1. Definir explícitamente para cada filtro su fecha fuente y los valores ausentes (los límites usan `America/Santiago`):

- **Creación:** `Pedido.creado_en`.
- **Finalización:** último `RegistroAvance` con `tipo=TERMINO` en órdenes en estado `TERMINADO` (via `Exists` / subconsulta).
- **Entrega confirmada:** `Despacho.resuelto_en` con `estado=ENTREGADO` usando `Exists` (coincide si alguna entrega confirmada cae en el rango `Desde/Hasta`, evitando duplicar filas al paginar).
- **Emisión:** `DocumentoTributario.fecha_emision` de documentos base emitidos (`FACTURA`/`BOLETA`, excluyendo guías), vinculados tanto por `despacho__pedido` como por `DocumentoDespacho__despacho__pedido`, usando `Exists`.

Mantener un destino canónico por pedido e incorporar enlaces desde las vistas de cada área. La ficha reutiliza etapa, trazabilidad y enlaces existentes. Incorporar un permiso de consulta de trabajos/ficha separado de `ventas.consultar_pedidos_internos` (no ampliar ese permiso a `Operario` ni a `Administración` para no abrir vistas existentes por efecto colateral), con alcance por rol y pedido:

- **Operario:** acotado a pedidos con lotes activos o históricos en las estaciones donde es responsable (`Estacion.responsable_id`). En la vista en línea muestra nombre del cliente (`razon_social`), productos y cantidades, omitiendo importes, costos, RUT, contacto y datos de envío (D-68). La cola sin conexión de la tablet sigue sin guardar datos de cliente ni precios.
- **Administración:** resumen general de estado y trazabilidad sin acciones operativas, importes ni datos de envío.

Cada acción invoca el servicio de su área y mantiene su control de estado, transacción y bitácora. Validar la matriz también por URL y POST directos y actualizar `tests/cuentas/matriz_roles.py`.

## 2. Documentos operativos (HU-113)

Preparar contextos de lectura desde `Pedido`, `Cliente` y `Despacho`, y plantillas de impresión compartidas. Reutilizar `generar_pdf` de `apps/produccion/etiquetas.py` (manteniendo el `URLFetcher` restringido a `data:`). La vista previa HTML admite impresión directa y, si `generar_pdf` devuelve `None` (ej. Windows sin Pango), el endpoint PDF responde con redirección o aviso controlado hacia la vista imprimible; en Docker/Linux se valida la generación real de bytes PDF.

- **Ficha de trabajo:** disponible desde `CONFIRMADO`; muestra código, cliente, fecha comprometida, productos/variantes, cantidades, fases y observaciones/plan de corte existentes, siempre sin importes.
- **Boleta operativa:** una representación por pedido derivada de entregas confirmadas y sus líneas, con saldo pendiente, rótulo inequívoco de documento interno sin validez tributaria y sin crear ni invocar DTE. Los importes solo se renderizan si el rol tiene `ventas.ver_importes`.
- **Datos de envío:** por despacho desde que se prepara; valida que el despacho pertenezca al pedido y toma destinatario y dirección desde la cuenta del cliente (consumidor o mayorista) o el punto de retiro del taller cuando `medio == RETIRO`, junto a medio, bultos y seguimiento del despacho. Restringido a Dueño, Jefe Comercial y Jefe de Bodega.

Probar permisos y omisión de datos restringidos tanto en HTML como en PDF y comprobar legibilidad impresa.

## 3. Facturación agrupada (HU-114)

Extender la entrada de facturación con un filtro inclusivo `Desde/Hasta` por entrega confirmada (`resuelto_en`), manteniendo el modo mensual de HU-92 y reutilizando `facturable.py`, la preparación de montos y `DocumentoDespacho`. Un filtro de consulta no altera la fecha tributaria ni las guías de origen.

Se adopta la regla tributaria mensual del SII (D.L. 825, art. 55; D-68): la búsqueda `Desde/Hasta` puede cruzar meses, pero la emisión se agrupa por mes calendario conservando `DocumentoTributario.periodo` (`day=1`), `fecha_emision` y compatibilidad total con portal, resumen mensual y BI sin migraciones disruptivas. Si la selección incluye despachos de meses distintos, la vista previa lo explica claramente y presenta los grupos separados por mes para revisar y emitir cada uno.

Revalidar selección, cliente, mes y guías dentro de una transacción con bloqueo de despachos en orden estable (`select_for_update().order_by("pk")`). Conservar el vínculo único de cada despacho y la clave de idempotencia. Probar reintentos y carreras en PostgreSQL.

La corrección posterior a la emisión se diseña por separado en `T17.8`, considerando explícitamente los dos límites actuales del modelo: (a) el `CheckConstraint` `dte_despacho_o_periodo_valido` hoy no admite Notas de Crédito (`tipo=61, original__isnull=False`) sobre facturas con `despacho__isnull=True`, y (b) `DocumentoDespacho` tiene unicidad sobre `(despacho)` con `es_base=True`, lo que requiere diseñar cómo liberar o versionar el vínculo al anular y reemitir.

## 4. Validación y entrega

Probar el recorrido por roles desde lista a ficha, transición y descarga. Probar con el emisor simulado la agrupación por rango y por mes, el acceso desde cada pedido y el aislamiento del portal. Revisar listado y documentos en móvil, tablet (`800 × 1280`), escritorio e impresión. Ejecutar `ruff`, `mypy`, `bandit` y cobertura según `CLAUDE.md`, y actualizar la bitácora con resultados antes de cualquier publicación autorizada por separado.
