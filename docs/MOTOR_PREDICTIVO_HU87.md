# Motor predictivo y escenarios de decisión

Entrega local del 14-11-2026, HU87/RF27/I11. El dueño abre **Análisis → Motor predictivo y escenarios**, ruta `/analisis/motor/`. La demo local tiene una ejecución de presentación en `/analisis/motor/1/`.

## Uso

1. Elegir la referencia mensual del caso o las entregas registradas. Cada fuente se utiliza sola. Los datos del caso son suficientes para implementar, comparar y presentar el motor; no se exige que sean datos reales.
2. Seleccionar meses cerrados y consecutivos (24 a 120), horizonte de 1 a 6 meses y alfa del candidato suavizado. El color y la mezcla declarada afectan las necesidades adicionales, no la serie histórica global.
3. Opcionalmente ingresar mes comercial, porcentaje y motivo. El ajuste es un escenario explícito del dueño; no se interpreta como un efecto causal estimado.
4. Calcular. La pantalla conserva la ejecución y muestra métricas, cortes, gráfico, cantidades, demanda firme/adicional, capacidad agregada y materiales. Recalcular con otra clave crea una versión; no borra lo que se pronosticó antes.
5. Revisar abastecimiento en HU82. El enlace calcula pedidos vigentes: no transforma por sí solo la previsión adicional en compra. Esta entrega no aplica decisiones ni cambia stock o compromisos.

## Métodos y fundamento

El núcleo `motores/predictivo.py` es Python sin Django y usa Decimal. Compara:

- Referencia estacional: el mismo mes del año anterior.
- Motor vigente: promedio ponderado 0,5/0,3/0,2 con índices estacionales.
- Nivel suavizado: estimar efectos mensuales aditivos sobre los últimos 24 meses, quitarlos, actualizar el nivel exponencialmente y reponer el efecto del mes futuro. Alfa es editable; 0,3 es un punto de partida, no un óptimo demostrado. No se denomina AutoETS ni Holt-Winters completo.

Hyndman y Athanasopoulos (2021), capítulos 3, 5 y 8, fundamentan ajuste estacional, referencias, validación temporal y suavizamiento. Winters (1960) es un antecedente científico del pronóstico de ventas mediante promedios exponenciales. Las fórmulas propias y su combinación se documentan como diseño del proyecto, sin atribuir resultados del artículo a esta empresa.

La comparación de implementación D59 considera Statsmodels y StatsForecast. Para este incremento acotado se conserva el núcleo Python existente: no se incorporan dependencias para repetir unas pocas fórmulas; se verifica directamente su comportamiento. Esto no demuestra que Python o el código propio sean superiores universalmente. La auditoría académica de la pila y la posible ampliación de candidatos siguen abiertas.

## Evaluación reproducible

Todos los métodos elegibles se evalúan en los mismos orígenes, con 24 meses iniciales y todos los pasos del horizonte solicitado. Un método que falla un corte no compite usando solo sus casos favorables. MAE selecciona, con desempate por orden simple declarado; RMSE, sesgo y WAPE complementan la lectura. Con 24 meses sin cortes completos se puede proyectar usando respaldo estacional, informando la insuficiencia de comparación.

Experimento guardado en `backend/evidencia/hu87/experimento_caso.json`, reproducible mediante `python evidencia/hu87/ejecutar_caso.py` desde backend. El script exige perfil demo y respalda esa SQLite antes de migrar. No utiliza correo, pagos ni la base del servidor.

| Método | Casos evaluados | MAE en correas | RMSE | Sesgo | WAPE |
|---|---:|---:|---:|---:|---:|
| Mismo mes anterior | 30 | 403,83 | 410,25 | -403,83 | 31,39 % |
| Ponderado vigente | 30 | 208,28 | 260,67 | -25,10 | 16,19 % |
| Nivel suavizado y ajuste aditivo | 30 | 354,59 | 375,49 | -354,59 | 27,56 % |

Datos: 34 meses del caso; cinco orígenes y seis pasos por origen. El método vigente obtuvo el menor MAE y fue seleccionado. El incremento agrega comparación, versionado, escenarios y conciliación; no se afirma una mejora de precisión del candidato nuevo. Este WAPE multipaso no es el MAPE de la prueba histórica antigua y no debe compararse como si fueran la misma métrica.

En cinco ejecuciones del núcleo se midieron aproximadamente 1,18–1,34 ms por ejecución; la creación completa con fotografía operativa tomó 0,27 s en este equipo. Son mediciones locales de este conjunto, no una garantía de tiempos del servidor. No se promete exactitud futura: se mide comportamiento bajo los datos y escenarios elegidos.

## Conciliación y límites operativos

Adicional = max(0, previsión − entregado del mes − firme pendiente compatible). Total = firme + adicional. Un atraso con fecha pasa al mes actual; cantidades sin fecha y fuera del horizonte quedan advertidas. El estado actual no se utiliza como si fuera una reconstrucción operativa de un corte histórico.

El cálculo de materiales parte del disponible de HU82, que ya descuenta reservas y huecos; agrega las necesidades actuales sin reserva y solo el consumo adicional previsto. Descuenta compras pendientes una vez. Las cantidades por lote y proveedor son orientativas del horizonte; no garantizan fecha de recepción, crédito conjunto, espacio ni topes. La operación vigente puede incluir pedidos fuera de los meses pronosticados y solicitudes aún no aceptadas; esa cobertura más amplia se identifica como operación actual, no como demanda firme del pronóstico.

La capacidad mensual es teórica según la mezcla del caso y el calendario; no descuenta el trabajo ya ejecutado ni calcula una programación detallada por lote. Para el mes en curso considera capacidad de todo el mes, no únicamente los minutos restantes desde hoy. Una cifra «dentro del agregado» no constituye promesa de entrega.

El rango orientativo corresponde a la previsión base, usando ± máximo error absoluto observado por horizonte cuando hay al menos tres ejemplos. No tiene cobertura probabilística calibrada y no se traslada automáticamente a un ajuste comercial. Sin muestra suficiente aparece «sin rango».

## Verificación

Pruebas de referencia antes de implementar y propiedades con Hypothesis; integración de permisos, CSRF, falta de meses, ceros declarados, ajustes, idempotencia, rollback y snapshots; navegador en 390/800/1280 px. Los resultados exactos están en `backend/evidencia/hu87/` y en la bitácora. Se mantiene la verificación separada con PostgreSQL para el reintento simultáneo.

Las ejecuciones no tienen interfaz de edición o eliminación y el servicio conserva la versión original. Esto no se presenta como una garantía frente a un administrador que altere directamente SQL.

## Referencias

Hyndman, R. J., & Athanasopoulos, G. (2021). *Forecasting: Principles and practice* (3.ª ed.). OTexts. https://otexts.com/fpp3/

Winters, P. R. (1960). Forecasting sales by exponentially weighted moving averages. *Management Science, 6*(3), 324–342. https://doi.org/10.1287/mnsc.6.3.324

Consulta técnica el 14-11-2026. Se revisaron los capítulos en línea y los metadatos/resumen editorial del artículo de Winters. No se atribuye lectura de toda su versión de pago ni equivalencia exacta de implementación. La combinación propia se justifica adicionalmente mediante los experimentos y pruebas del proyecto.
