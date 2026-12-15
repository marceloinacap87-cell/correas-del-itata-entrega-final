# HU-82 Evaluar materiales y proponer abastecimiento

Estado: diseño autorizado el 12-11-2026; implementación local verificada. RF-22, prioridad Must, incremento I8 previo al nuevo motor. Sin estimación de puntos ni calendario comprometido.

Como dueño o administrador, quiero evaluar la disponibilidad de materiales de los pedidos y sus lotes, comparando necesidades, reservas, consumo registrado y compras pendientes, para identificar faltantes y preparar una compra fundamentada que apruebe el dueño.

Se reutilizan HU-08/09/11/17, listas versionadas, reservas congeladas, consumos, conciliación y órdenes de compra. No se implementa una segunda contabilidad de stock ni se entrenan modelos predictivos.

## Criterios de aceptación

- **CA-82.1 Acceso:** dueño y administración consultan y guardan evaluaciones; solo dueño convierte una alternativa en orden aprobada. Clientes y operarios no acceden a existencias globales, proveedores ni costos. Permisos comprobados en vistas y servicios.
- **CA-82.2 Demanda:** se consolidan pedidos pendientes de revisión, evaluados, aprobados, confirmados, en producción y parcialmente despachados. Pagos pendientes, cancelados, rechazados y terminados no generan nueva demanda. Las solicitudes aún no aprobadas se identifican como tales. La demanda comprometida se atiende antes que las solicitudes; dentro de cada grupo se usa número de pedido. Es una asignación orientativa, no una reserva ni una prioridad de fabricación nueva.
- **CA-82.3 Recetas:** pedidos sin reservas usan listas activas, holgura y redondeo de reservas existentes. Los que ya tienen reservas utilizan sus cantidades congeladas y consumo, sin recalcular por cambios de receta. Una lista faltante se muestra y bloquea convertir la evaluación incompleta en compra.
- **CA-82.4 Saldos:** se presentan físico, reservado, cortado sin existencia pendiente de conciliación, disponible real y necesidad sin reserva. Nunca se vuelve a ofrecer stock reservado a otro pedido. El hueco físico se resta una sola vez; se conserva aunque el pedido original haya terminado.
- **CA-82.5 Cobertura:** cada pedido muestra reserva pendiente, necesidad adicional, cobertura orientativa y faltante actual por material. Los lotes enlazan a su trazabilidad; su consumo teórico se prorratea desde la distribución congelada por línea cuando existe. La reserva es compartida por pedido: no se afirma una asignación física exclusiva por lote.
- **CA-82.6 Ejecución:** se distinguen consumo liquidado de reserva, merma que descontó la reserva y material cortado sin cubrir. No se presenta holgura planificada como merma real ni el consumo de reserva como todo el consumo real. Se enlazan avances y defectos del lote para el detalle operativo.
- **CA-82.7 Compras:** se descuentan del saldo por comprar las cantidades pendientes de órdenes aprobadas, emitidas y parciales. Se separan aprobadas sin emitir de las emitidas/parciales; se muestran fecha y atraso. Ninguna compra pendiente cuenta como existencia disponible hoy. Una orden atrasada se mantiene como compromiso y exige revisión antes de comprar de nuevo.
- **CA-82.8 Alternativas:** faltante neto = máximo entre cero y necesidad sin reserva menos disponible real menos compras pendientes. La cantidad propuesta se redondea al múltiplo de lote mínimo del proveedor existente. Se muestran oferta, costo neto estimado, plazo normal/peak y llegada orientativa. Sin proveedor no se inventa una oferta. La llegada no promete fecha de fabricación ni sustituye al evaluador de capacidad.
- **CA-82.9 Revisión:** evaluación y alternativas se guardan como fotografía con fecha, autor y huella; no cambian stock ni crean compras al consultar. Guardar exige POST/CSRF y clave idempotente. El historial es interno y no permite editar la fotografía.
- **CA-82.10 Aprobación:** el dueño elige una alternativa guardada e indica motivo. El servidor vuelve a calcular bajo bloqueo y rechaza cambios de saldos, recetas, pedidos, compras, ofertas o parámetros. Reutiliza aprobar_orden: cupo, deuda confirmada, capacidad, tope y múltiplos. La compra queda aprobada, sin emitirse ni recibirse automáticamente.
- **CA-82.11 Integridad:** claves idempotentes, transacción atómica, unicidad evaluación/material y bloqueo por proveedor/material evitan duplicar compras por reintento o evaluaciones concurrentes. La bitácora relaciona evaluación, autor, motivo y orden; HU-81 notifica la aprobación existente sin duplicar eventos.
- **CA-82.12 Verificación:** pruebas de referencia y propiedades de cálculo, permisos negativos, recetas ausentes/cambiadas, reservas consumidas, faltantes y conciliación, pedidos excluidos, recepción parcial, compras atrasadas, propuestas desactualizadas, rollback, idempotencia y concurrencia PostgreSQL; navegador a 390/800/1280 px. Se registra lo ejecutado y se deja pendiente la aceptación en tablet física.

## Diseño

Motor determinista Python puro para repartir disponible y netear compras, con Decimal. Servicio de compras arma una fotografía global para proteger compromisos de otros pedidos, aunque se navegue desde un pedido particular. EvaluacionAbastecimiento conserva JSON y huella; AplicacionAbastecimiento relaciona una alternativa aplicada con la orden existente. No se usan datos del navegador para fijar cantidad, precio o proveedor. Las ofertas son alternativas excluyentes por material; al aplicar una, se exige reevaluar el resto del conjunto.

Pantalla interna `/compras/disponibilidad/`, accesos desde pedidos y compras; detalle histórico con confirmación explícita por alternativa. No se agregan dependencias ni canales externos. Un faltante solo deja de estar abierto tras recepción/conciliación real o decisión permitida por el flujo existente. El motor avanzado de estacionalidad, proyección y aprendizaje queda fuera de HU-82.

## Pendientes empresariales

Validar con el dueño la priorización orientativa y las condiciones de proveedores; aceptar en tablet física; estimar el incremento y actualizar calendario. No se inventan nuevos stocks de seguridad, proveedores, fechas especiales ni metas de ahorro.
