# I17 — Trabajos, documentos operativos y facturación agrupada

Estado al 21-11-2026. Implementado y verificado localmente (SQLite, PostgreSQL 17, WeasyPrint en Docker Linux y E2E en Edge; publicado en la demo HTTPS el 21-11-2026). Depende de I12, I16 e I13.

## HU-112 — Lista y ficha de trabajos compartidas

Como integrante del equipo, quiero abrir la misma ficha desde las vistas de mi área, consultar en qué etapa está el trabajo y ejecutar las acciones habilitadas para mi rol, para colaborar sin perder el historial.

- **CA-112.1** La entrada «Trabajos» y los enlaces por número de pedido de las vistas internas autorizadas llevan a una lista y a una ficha común. La lista muestra pedido, cliente, etapa, sección responsable y fecha comprometida.
- **CA-112.2** La lista permite buscar por número o cliente y filtrar por etapa y por rango inclusivo Desde/Hasta. La persona elige qué fecha filtrar, entre creación, finalización, entrega confirmada y emisión. La ficha conserva el acceso al listado.
- **CA-112.3** La ficha reúne resumen, producción, entregas, documentos y trazabilidad. Muestra la próxima acción y su sección responsable cuando existan. Los controles de edición y transición dependen del rol activo, la asignación y el estado del trabajo.
- **CA-112.4** Los servicios rechazan las ediciones y transiciones directas sin permiso o fuera de orden. El historial registra responsable, rol, fecha y acción. Un operario accede a los trabajos asignados a sus estaciones y ve nombre del cliente, productos y cantidades, sin importes, costos ni datos de contacto o envío. El portal cliente conserva el acceso a sus propios pedidos.

## HU-113 — Documentos operativos imprimibles

Como integrante autorizado del equipo, quiero previsualizar, imprimir y descargar los documentos operativos de un trabajo, para preparar la producción, acreditar la entrega y coordinar el envío.

- **CA-113.1** La ficha de trabajo está disponible desde la confirmación del pedido e incluye código, nombre del cliente, fecha comprometida, productos, variantes, cantidades, observaciones/plan de corte disponibles y fases disponibles, sin importes.
- **CA-113.2** Hay un comprobante operativo («boleta operativa») por pedido, disponible desde su primera entrega confirmada. Si hay entregas parciales, el mismo documento muestra cada entrega confirmada y el saldo pendiente. Lleva rótulo visible de documento interno sin validez tributaria, no genera folio tributario ni llama al emisor DTE. Los importes solo se muestran si el rol activo tiene `ventas.ver_importes`.
- **CA-113.3** Los datos de envío se consultan por despacho desde que se prepara. Se construyen a partir de los datos registrados del pedido/cuenta del cliente (consumidor o mayorista) y del despacho: destinatario, dirección o punto de retiro del taller según el medio, medio, bultos y seguimiento si están registrados.
- **CA-113.4** Los tres documentos tienen versión imprimible y descarga PDF. Las rutas validan acceso al pedido y permiso por documento. Los datos de envío se limitan a los roles autorizados (Dueño, Jefe Comercial y Jefe de Bodega) y los importes usan `ventas.ver_importes`. Los documentos operativos y los tributarios se distinguen claramente en la ficha.

## HU-114 — Factura agrupada y consulta por rango

Como integrante de Finanzas, quiero buscar entregas por cliente y rango de fechas, seleccionar entregas de uno o varios pedidos y revisar el neto, IVA y total antes de emitir una sola factura, para consolidar trabajos y conservar el vínculo con cada pedido.

- **CA-114.1** Finanzas y Dueño pueden consultar entregas por cliente y fechas inclusivas `Desde/Hasta`, incluso si cruzan meses. La interfaz deja claro que se filtra por entrega confirmada y conserva la consulta mensual existente (HU-92).
- **CA-114.2** La vista previa agrupa despachos seleccionados del mismo cliente e indica pedido, guía, fecha, neto, IVA y total. Se puede ajustar la selección antes de emitir.
- **CA-114.3** En la emisión se revalidan las guías y la regla de HU-107, se conservan los vínculos a todos los pedidos y se impide duplicar despachos incluso con solicitudes concurrentes. Si un envío falla, la reanudación conserva la idempotencia. El portal mayorista solo muestra los documentos emitidos de su empresa.
- **CA-114.4** Un despacho omitido que siga pendiente se puede seleccionar consultando su rango. Conforme a la regla tributaria mensual del SII (D.L. 825, art. 55), la consulta puede cruzar meses, pero la emisión se agrupa por mes calendario: si la selección incluye entregas de meses distintos, la interfaz lo explica antes de emitir y presenta los grupos separados por mes para su revisión y emisión.
- **CA-114.5** La factura emitida y sus vínculos quedan disponibles para consulta. La corrección después de emitir requiere un flujo separado de documentos de ajuste (Nota de Crédito/Débito). Se deja como decisión pendiente definir sus casos, efecto sobre los despachos y tratamiento de la reemisión antes de implementarlo.

## Permisos de referencia

| Perfil | Alcance y acciones |
|---|---|
| Dueño | Consulta global, aprobación, excepciones autorizadas y documentos según permisos existentes. |
| Jefe Comercial | Consulta interna, registro y edición cuando el estado lo permite, evaluación, despacho y datos de envío. |
| Jefe de Producción | Consulta interna operativa, generación de órdenes, coordinación de producción y ficha de trabajo (sin importes ni datos de envío). |
| Operario | Trabajos asignados a sus estaciones (nombre del cliente, productos, cantidades y ficha de trabajo sin valores, costos ni datos de envío) y avances de las fases autorizadas. |
| Jefe de Bodega | Consulta interna operativa, revisión de materiales, recepción, despacho, datos de envío y boleta operativa sin importes. |
| Finanzas | Consulta interna, importes, documentos tributarios y facturación agrupada. |
| Administración | Consulta general de estado, sin acciones operativas ni acceso automático a importes o datos de envío. |
| Cliente | Pedidos y documentos propios en el portal según los permisos existentes. |

Referencias funcionales. HU-92, HU-104 a HU-109 y la revisión de solo lectura del flujo de Vevi Dental. La interfaz mantendrá el diseño propio de Correas del Itata.
