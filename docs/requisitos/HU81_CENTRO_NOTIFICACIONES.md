# HU-81 Centro de notificaciones por perfil

Estado al 12 de noviembre de 2026: HU-81 implementada y verificada en local antes del nuevo motor; sin despliegue remoto. Evidencia técnica y operación en docs/CENTRO_NOTIFICACIONES_HU81.md y docs/BITACORA_DESARROLLO.md. Pendientes: aceptación en tablet física, definición empresarial de umbrales y política de atención, estimación y calendario. El backlog vigente conserva 82 historias: 79 estimadas por 311 puntos; HU-80, HU-81 y HU-82 sin estimación.

| ID | Historia | Criterio de aceptación | Necesidad | RF | Prioridad | Puntos | Incremento |
|---|---|---|---|---|---|---|---|
| HU-81 | Como usuario autenticado, quiero un centro de notificaciones con eventos y alertas según mi perfil y mis permisos, para conocer lo que ocurre y atender a tiempo las acciones que me corresponden. | Campana, bandeja e historial por cuenta; prioridades con texto e icono; lectura independiente de resolución; responsable, agrupación, enlaces autorizados y eventos confirmados sin duplicados (CA-81.1 a CA-81.12). | N-05, N-06, N-09 y N-12 | RF-21; RF-08, RF-09 y RF-20 relacionados | Must | Por estimar | I7 (Centro de notificaciones; implementado en local) |

## Criterios de aceptación

- **CA-81.1 — Acceso y aislamiento:** Cada cuenta autenticada consulta solo avisos permitidos por su rol, responsabilidad y vínculo con el objeto. Se comprueban la bandeja, el detalle y el acceso directo; un cliente no ve pedidos ajenos ni eventos internos y un operario no ve costos, márgenes ni datos comerciales. Los permisos se revalidan si cambia el rol o el acceso.
- **CA-81.2 — Bandeja e historial:** La navegación muestra una campana con el número de avisos personales no leídos. El centro permite filtrar por lectura, atención pendiente, área, prioridad y fecha; cada aviso muestra título, descripción, fecha, estado y enlace al recurso autorizado. El dueño puede consultar el historial operativo permitido sin recibir una interrupción por cada movimiento normal.
- **CA-81.3 — Eventos y destinatarios:** La matriz de distribución cubre solicitudes y compras de clientes, pagos validados, compras de materiales, recepciones, avances de producción, mermas, bloqueos, despachos y conflictos de sincronización. Dueño y administración reciben decisiones y riesgos según responsabilidad; operarios, tareas y bloqueos propios; clientes, solo estados comunicables de sus operaciones. No se presenta una solicitud como pago confirmado.
- **CA-81.4 — Prioridad accesible:** Los niveles crítica, advertencia, informativa y confirmación usan rojo, ámbar, azul/neutro y verde, acompañados de texto e icono. La gravedad depende del impacto y del plazo de acción; una merma o pedido nuevo no es crítico automáticamente. Los criterios y umbrales configurables quedan documentados antes de activarse.
- **CA-81.5 — Lectura personal:** Leer o archivar un aviso afecta únicamente al destinatario y no resuelve la alerta compartida. Dos destinatarios conservan estados de lectura independientes; una alerta crítica abierta sigue visible en el bloque de pendientes aunque ya haya sido leída.
- **CA-81.6 — Atención y resolución:** Una alerta permite identificar responsable y estados abierto, en atención y resuelto, con fecha y decisión pertinente. La resolución exige evidencia del cambio operativo o una decisión autorizada. Aprobar una compra no resuelve por sí solo un faltante: debe verificarse la recepción y el saldo o una solución alternativa válida. La reaparición conserva el antecedente y registra reapertura o nuevo episodio.
- **CA-81.7 — Agrupación y deduplicación:** Las actualizaciones del mismo problema se agrupan por objeto y episodio; reintentos del mismo evento no crean avisos duplicados. Un cambio relevante de gravedad o la resolución se incorpora al historial. Los eventos normales se agrupan sin ocultar nuevas situaciones críticas.
- **CA-81.8 — Integridad y recuperación:** Solo generan avisos los cambios de negocio confirmados. Una bandeja transaccional conserva el evento junto con la operación; ante rollback no se publica y ante caída del procesamiento se reintenta sin duplicarlo. Se distingue la fecha del evento de la fecha de generación del aviso y no se garantiza que un usuario ya lo haya visto.
- **CA-81.9 — Acciones seguras:** Los enlaces llevan al servicio de negocio correspondiente, que revalida permisos y estado actual, aplica idempotencia y registra las acciones críticas en la bitácora. Abrir o leer un aviso no aprueba compras, cambia stock ni modifica fechas comprometidas. Una acción sobre un objeto ya actualizado se rechaza o exige reevaluación.
- **CA-81.10 — Interrupciones y conectividad:** Los avisos comunes llegan a la bandeja y los críticos permanecen destacados; un diálogo bloqueante se reserva para una operación inviable y el rechazo existe también en el servidor. La interfaz diferencia problemas urgentes de avisos no leídos. Sin conexión muestra pendientes locales y la última actualización, sin afirmar que posee información reciente del servidor.
- **CA-81.11 — Privacidad y canales:** Se guardan únicamente datos necesarios, sin secretos ni copias indiscriminadas de la bitácora. El contenido respeta el perfil y la cuenta. La primera entrega usa avisos internos; correo, WhatsApp, SMS y push externos quedan fuera de alcance. Conservación, responsables, escalamiento y actualización de la bandeja se documentan como parámetros operativos antes de la puesta en marcha.
- **CA-81.12 — Evidencia y cierre:** Las pruebas verifican cuentas propias/ajenas, cambios de rol, lectura independiente, resolución y reapertura, concurrencia, duplicados, rollback, recuperación y navegación accesible en computador/tablet/móvil. Se documentan eventos y destinatarios de cada prueba. La historia no se cierra por disponer de una campana sin estos controles ni depende de que esté implementado el nuevo motor.

## Distribución inicial de eventos

| Perfil | Eventos permitidos |
|---|---|
| Dueño | Decisiones, excepciones, riesgos y acceso al historial operativo permitido |
| Administración | Pedidos, pagos, compras, recepción, abastecimiento, mermas pertinentes y despachos |
| Operario | Lotes y tareas asignados, bloqueos propios y sincronización |
| Cliente empresa/consumidor | Solicitudes, pagos, pedidos y despachos propios; sin inventario, costos ni datos ajenos |

## Secuencia y definición de terminado

Secuencia de construcción: contratos de eventos y permisos; bandeja transaccional y distribución; campana/centro e historial; integración de eventos existentes; pruebas de aislamiento, concurrencia y recuperación; revisión visual y validación por rol. El motor nuevo podrá generar eventos adicionales posteriormente, sin ser dependencia para cerrar esta historia.

Dependencias y límites: confirmar umbrales, responsables, retención y política de escalamiento; estimar el esfuerzo y ajustar la carta Gantt antes de comprometer fechas. Se mantiene el correo como canal separado de autenticación. No se modifican políticas jurídicas, contratos ni configuración externa por registrar HU-81.

Diseño ampliado: `Propuestas/Propuesta_centro_notificaciones_por_perfil.md` en la carpeta superior del proyecto. No se implementa código por esta actualización documental.
