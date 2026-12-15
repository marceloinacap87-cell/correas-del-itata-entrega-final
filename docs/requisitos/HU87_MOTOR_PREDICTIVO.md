# HU-87 — Motor predictivo y escenarios de decisión

14-11-2026. RF-27, I11, Must, puntos por estimar. Necesidades N-04, N-05 y N-07; amplía RF-12/RF-22/RF-24. Estado: primera entrega local implementada y verificada. Evidencia en backend/evidencia/hu87/ y bitácora del 14-11-2026. Optimización avanzada separada; no desplegada al servidor.

Como dueño, quiero comparar métodos con los datos de partida, conservar pronósticos y explorar demanda adicional, materiales y capacidad, para anticipar decisiones con explicaciones y supuestos visibles.

No se requieren datos reales como condición de implementación o evaluación del caso. El origen se conserva: referencia mensual del caso o entregas registradas (incluida demo). No se espera coincidencia exacta con el futuro. Evaluar fuera de muestra significa reservar períodos del conjunto elegido, no exigir un futuro empresarial observado.

## Aceptación

1. CA-87.1: solo dueño activo; GET consulta sin escribir y POST con CSRF, clave de idempotencia y auditoría crea una ejecución inmutable del servicio. Una clave reutilizada con parámetros distintos se rechaza.
2. CA-87.2: fuente explícita y única, cierre mensual seleccionado, mínimo 24 meses consecutivos, cantidades finitas no negativas. No mezclar DemandaHistorica y transacciones, ni inventar ceros para meses ausentes. El último mes debe estar cerrado al crear la ejecución.
3. CA-87.3: comparar referencia estacional, motor vigente y suavizamiento exponencial de nivel sobre serie ajustada con componentes estacionales aditivos. Este último es una implementación propia, no AutoETS ni una red neuronal. Alfa editable; métodos calculados solo con datos anteriores a cada origen.
4. CA-87.4: todos los métodos comparables usan los mismos orígenes y horizontes (1 a 6 meses). MAE, sesgo, RMSE y WAPE con denominador válido. Si un método falla en un origen, no se selecciona a partir de una muestra más favorable. Desempate determinista. Sin cortes evaluables, referencia estacional con aviso; no anunciar ganador demostrado.
5. CA-87.5: guardar datos, parámetros, versión del algoritmo, predicciones, errores por corte y motivo de elección. Preservar ejecución antigua al cambiar los datos. Solo huellas agregadas y datos sin identificación de clientes.
6. CA-87.6: meses futuros con cantidades y rango orientativo basado en errores del horizonte si hay tres o más ejemplos. No presentar cobertura probabilística calibrada. Si no hay suficientes errores, mostrar «sin rango».
7. CA-87.7: ajuste opcional de escenario por porcentaje, mes comercial y motivo. Es una decisión explícita del dueño; no se presenta como efecto aprendido de fiestas o campañas. El ajuste no altera el ranking histórico.
8. CA-87.8: para el mes en curso, demanda adicional = max(0, previsión total - entregado del mes - cantidades firmes pendientes compatibles); demanda a planificar = firme + adicional. Los compromisos se mantienen aunque superen la previsión. Pendientes atrasados pasan al mes actual; sin fecha se muestran aparte. No reconstruir un estado operativo pasado: las predicciones históricas y la fotografía operativa actual se distinguen.
9. CA-87.9: necesidades futuras de material = necesidades vigentes de HU82 + componente adicional previsto mediante mezcla declarada. No volver a descontar reservas ni consumos. Compras pendientes se descuentan una vez; órdenes atrasadas no se presentan como recibidas. Propuesta de cantidad total por material con lote mínimo y oferta, sin convertir todas las alternativas en compras simultáneas ni aprobar automáticamente.
10. CA-87.10: capacidad agregada por mes para demanda firme y adicional. Identificar mezcla/colores/largos como supuestos y no garantizar programación detallada, suministro ni cupos por mostrar capacidad agregada.
11. CA-87.11: pantalla privada con historial, métricas, períodos de prueba, escenario, tablas accesibles y enlace a HU82 para revisión de compras; gráfico con componentes existentes. POST no modifica inventario, pedidos, precios ni fechas comprometidas.
12. CA-87.12: pruebas de referencia primero y propiedades, ausencia/ceros, no fuga temporal, escenarios, conservación de compromisos, permisos negativos, CSRF, idempotencia y rollback. Evidencia del caso y de rendimiento. No publicar en servidor ni cambiar motores previos por esta entrega.

## Investigación y decisiones

Hyndman y Athanasopoulos (2021), *Forecasting: Principles and practice*, capítulos 3, 5 y 8: ajuste estacional, referencia estacional, evaluación temporal y suavizamiento. https://otexts.com/fpp3/

La decisión D-59 compara implementación propia sobre Python existente con Statsmodels/StatsForecast y justifica un primer incremento sin dependencias nuevas. Se conserva el motor vigente como referencia; una implementación propia no se atribuye a AutoETS. Los resultados comparativos forman parte de la justificación empírica del caso, no de una promesa previa de superioridad. Investigación de bibliotecas y alternativas: `Propuestas/Matriz_respaldo_academico_tecnologias_motor.md`.

Python/Decimal y servicios existentes se reutilizan; no se declara que el libro pruebe la superioridad del lenguaje. CP-SAT y aprendizaje automático quedan fuera de este incremento, no descartados definitivamente. La revisión académica transversal anterior continúa abierta: HU87 no corrige por sí sola todas las elecciones de los dos informes.

## Incremento HU-87 · Regresión supervisada y planificación por rol

**Historia.** Como dueño o administrador quiero comparar la demanda del motor vigente con un pronóstico corregido por regresión y ver sus efectos sobre capacidad y materiales. Como responsable de producción, bodega o comercial quiero consultar las estimaciones que necesito para mi área.

### Especificación y aceptación

- CA-87.13. Ridge residual para el primer mes. Entradas: pronóstico base, demanda disponible en los tres rezagos definidos respecto del primer mes objetivo (1, 2 y 12), y calendario cíclico. El objetivo es la diferencia observada menos pronosticada. Python y Decimal, con estandarización por corte e intercepto libre.
- CA-87.14. Cada ejemplo usa la estimación emitida con el historial anterior a su objetivo. La comparación exploratoria registra MAE pareado del motor, Ridge directa y corrección residual; usa al menos ocho ejemplos previos como mínimo técnico de ajuste. Con menos datos se informa la limitación. Este mínimo no constituye tamaño de muestra para inferencia.
- CA-87.15. El tablero compara la demanda base, el ajuste comercial y la alternativa Ridge. Usa la misma fotografía operativa para calcular carga y faltantes bajo ambos escenarios. El pronóstico vigente sigue siendo el operativo hasta la validación externa.
- CA-87.16. Dueño genera y consulta sus ejecuciones. Administración consulta todas las ejecuciones del dueño. Jefaturas de Producción, Bodega y Comercial consultan respectivamente carga, materiales sin precios ni proveedores, y demanda. Las restricciones se verifican en el servidor, tanto para la página como para sus datos gráficos. El resto de los roles carece de acceso por este incremento.
- CA-87.17. Se versionan los resultados nuevos. Las ejecuciones anteriores siguen consultables. CA-87.1 conserva la escritura exclusiva del dueño y su consulta particular. CA-87.11 se amplía con vistas internas de lectura.

### Plan y tareas

1. Implementar reconstrucción por corte, Ridge residual y Ridge directa con Python estándar. Calcular el candidato a un mes y registrar pérdidas comparables.
2. Integrar el candidato en las ejecuciones guardadas y proyectar carga y faltantes con las mismas entradas operativas.
3. Exponer el tablero mediante Django y Chart.js y enlazarlo desde el menú interno según el rol.
4. Verificar idempotencia, accesos, ausencia de datos futuros y comportamiento con historiales antiguos o insuficientes.
5. Acordar horizonte operativo y umbral de mejora. Guardar pronósticos antes de observar nuevos cierres con ventas verificadas y medir errores pareados con incertidumbre que considere la dependencia temporal. Activar por horizonte mediante un incremento posterior si la evidencia es suficiente.

### Bitácora

- 26-11-2026. Implementación local del piloto HU-87. Se eligió un mes, Ridge con penalización fija y una comparación de solo lectura para las jefaturas. El tablero conserva la recomendación vigente y permite observar el impacto de la candidata con una misma fotografía operativa.
- 26-11-2026. Verificados 50 tests de motor, integración, permisos y menú. TypeScript comprobado con tsc.
- Pendiente. Validación prospectiva con ventas externas verificadas y decisión de activación. El MAE exploratorio de los datos disponibles no sustituye esa validación.

- 26-11-2026. Validación local de entrega. PostgreSQL 17 y Redis quedaron saludables en Docker. Pasaron 51 pruebas en PostgreSQL, incluida la concurrencia, y 3 pruebas en Chrome a 390, 800 y 1280 px. Se verificó la integridad del paquete de entrega y la inclusión del manifiesto de Vite y el módulo de regresión. Despliegue y comprobación en el entorno destino pendientes.
- 26-11-2026. HU-87 publicado en el servidor de Correas del Itata. Respaldo previo en `/var/backups/correas-itata/hu87-20261126`. Django y estado de migraciones comprobados, servicios activos, salud HTTP 200, archivo del tablero HTTP 200 con contenido verificado y acceso anónimo redirigido al inicio de sesión. Ridge sigue en evaluación.
- 26-11-2026. Rediseño del tablero publicado. Se verificaron la plantilla de Django, los servicios, el estado HTTP 200 de salud, los archivos JavaScript y CSS en destino y la redirección para visitantes sin sesión. Respaldo en `/var/backups/correas-itata/hu87-tablero-20261126`.
