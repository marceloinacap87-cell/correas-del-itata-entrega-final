# Evaluación de materiales y propuesta de abastecimiento

## Uso

Dueño y administración acceden a `/compras/disponibilidad/`, desde el detalle de pedidos o las órdenes de compra. La consulta muestra el estado actual; «Guardar evaluación y revisar propuestas» conserva una fotografía con autor y fecha. En su detalle, solo el dueño puede elegir una alternativa de proveedor e indicar el motivo de la compra.

Se evalúan globalmente los pedidos activos, aunque se llegue desde uno particular: se evita ofrecer varias veces el mismo saldo libre. Se muestran primero los compromisos y luego las solicitudes, por número dentro de cada grupo. Esta distribución es orientativa; no cambia la prioridad de fabricación ni hace una reserva. Pagos pendientes y pedidos cerrados no generan demanda nueva. Los faltantes de cortes anteriores continúan visibles hasta conciliarlos.

## Cómo interpretar el cálculo

Disponible real = físico − reservado − cortado sin existencia por conciliar. Puede ser negativo y se muestra como tal para explicar el déficit registrado; no se habilitan movimientos negativos. La necesidad adicional incluye requerimientos sin reservar y cortes pendientes que la reserva dejó de cubrir. El faltante actual incorpora el hueco una sola vez. Se descuentan las compras pendientes del faltante para calcular lo que todavía se debe comprar.

Las compras aprobadas sin emitir, emitidas y parcialmente recibidas se distinguen por estado. Su saldo pendiente evita duplicar compras pero nunca cuenta como stock presente. Una fecha de llegada vencida permanece marcada y exige revisar la compra con el proveedor. La recepción aceptada modifica el stock y concilia faltantes mediante el flujo de compras existente.

La cantidad propuesta se redondea al múltiplo del proveedor. La pantalla muestra las alternativas, costo neto, plazo normal o peak y llegada orientativa; la evaluación no fija la fecha de producción ni optimiza la elección de proveedor. La aprobación vuelve a validar capacidad de bodega, tope mensual, cupo y deuda confirmada. Puede rechazarse una alternativa por esos límites; no se reduce automáticamente a una compra parcial.

## Pedido y lote

Las reservas conservan los requisitos congelados del pedido. Cambiar la lista activa no reescribe su historia. Los pedidos sin reserva usan la lista activa y su holgura. Una variante sin lista deja la evaluación incompleta y bloquea la aprobación.

Por pedido se separan requisito original, reserva pendiente, necesidad adicional, cobertura orientativa y faltante. El consumo liquidado de reserva no es todo el consumo real: puede haber consumo de stock libre y consumo diferido. La merma que descontó reserva tampoco equivale a toda la merma real. Los enlaces a la historia del lote permiten consultar avances y defectos; el dueño dispone además del detalle existente de consumos y mermas registrados por pedido, incluyendo stock libre y consumo diferido.

Los lotes muestran cantidades teóricas proporcionales a su línea, con redondeo hacia arriba a centésimas; pequeños excesos de redondeo son orientativos y no cambian la reserva. Cuando existe, se usa la distribución congelada por línea. La reserva sigue siendo compartida por pedido; no se afirma que cada lote tenga físicamente apartado su material.

## Vigencia, integridad y límites

Antes de aprobar, se bloquean la evaluación, el proveedor y los materiales en el orden de los servicios existentes, y se recalcula la huella. Cambios de datos o de día exigen guardar una evaluación nueva. La evaluación no es una promesa de stock; la aprobación de compra tampoco reserva materiales. Las operaciones de inventario conservan sus propias validaciones concurrentes.

Una alternativa aplicada conserva evaluación, material, oferta, motivo, actor y orden. Repetir exactamente la misma decisión devuelve la misma orden. Otra alternativa para el mismo material exige reevaluación. Una compra creada desde una evaluación invalida otras fotografías anteriores; no se debe intentar aprobar varias alternativas antiguas sin revisar el nuevo conjunto. No se emite ni recibe automáticamente y HU-81 comunica la aprobación mediante el evento de compras existente.

No hay aprendizaje automático ni pronóstico nuevo en HU-82. No se agregan dependencias, canales externos ni compras automáticas. Los datos financieros permanecen en el servidor y fuera de la PWA del operario.

## Activación y evidencia

Respaldar la base y ejecutar `python manage.py migrate compras` usando explícitamente el perfil del entorno. La migración `0006_evaluacionabastecimiento_aplicacionabastecimiento` solo crea las dos tablas de fotografías y aplicaciones; no reconstruye ni altera reservas existentes. Reiniciar el servidor después de compilar Vite para cargar el manifest vigente.

La evidencia local queda en `backend/evidencia/hu82/` y en `BITACORA_DESARROLLO.md`. Las pruebas usan datos sintéticos y adaptadores falsos. El script `tests/compras/verificar_postgres_hu82.ps1` crea PostgreSQL 17 temporal a partir de una imagen local y retira únicamente su contenedor etiquetado. La validación en navegador no sustituye la aceptación en tablet física ni la prueba del entorno productivo.
