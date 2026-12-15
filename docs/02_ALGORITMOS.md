# Motores de decisión

Viven en `backend/motores/`, en Python puro sin Django. Cada motor recibe dataclasses inmutables y devuelve un resultado con su **explicación**. Los servicios de Django arman las entradas desde la base de datos y persisten lo que corresponda.

Las heurísticas son deliberadas: deben ser rápidas (evaluación ≤ 3 s y simulación ≤ 5 s con 30 órdenes activas, RNF-03) y explicables al dueño. No se usa OR-Tools ni aprendizaje automático. Todos los números marcados como **parámetro** se guardan en la base de datos y se editan desde la pantalla de parámetros; los valores iniciales están en `05_DATOS_SEMILLA.md`.

---

## 1. Capacidad (`motores/capacidad.py`)

**Recursos**: las personas. Cada estación tiene un responsable y un reemplazo (Tabla B.5): Luis hace corte, virado, descarnado, perforado y teñido; Daniela, costura y remachado; Rodrigo, control y empaque.

**Minutos disponibles por recurso y día** = `jornada_minutos` (parámetro, inicial 480, de lunes a viernes) × `eficiencia` (parámetro, inicial 0,70). Se descuentan:
- los feriados de Chile (`holidays.Chile()`), más las excepciones de `Calendario` (ausencias o máquina detenida, por estación o persona);
- la **reserva para consumidores** (RN-09): 46 correas por semana (70 en septiembre y diciembre), convertidas a minutos con el tiempo estándar promedio y repartidas en los días hábiles de la semana. Este cupo protege los encargos de 7 días; si no se usa, no se libera para empresas en la misma semana (decisión conservadora, configurable).

**Tiempo de una operación** = `minutos_100u[estacion, producto] × cantidad / 100`. Además, se agregan `preparacion_min` (parámetro, inicial 60) por pedido, cargados a la primera estación de cada responsable.

**Prueba de calibración obligatoria**: con 22 días hábiles, 480 minutos y 0,70, la capacidad del cuello de botella (Luis: 465 min/100 correas) da ≈ 1.590 correas al mes. Debe quedar a ±2 % de las 1.603 declaradas por la empresa. Si no, revisar el modelo antes de seguir.

## 2. Promesa de fecha (`motores/promesa.py`), RF-02

Es una programación **hacia adelante con capacidad finita**, por lotes y estaciones.

**Entradas**: pedidos programados (aprobados y confirmados con trabajo pendiente), el pedido a evaluar, tiempos, calendario, recursos, disponibilidad de materiales (stock disponible + compras en tránsito con fecha de llegada), topes de proveedor y fecha y hora de cálculo.

**Orden de la cola** (RN-07): `prioridad_manual` (solo el dueño la fija), luego fecha comprometida, luego categoría del cliente y, por último, el número de pedido. El pedido evaluado entra con su fecha solicitada como fecha comprometida provisional.

**Procedimiento**:
1. Dividir cada línea de pedido en lotes de hasta `lote_max` (parámetro, inicial 50 correas, una caja).
2. Para cada pedido en orden y cada lote, recorrer las 8 estaciones en secuencia:
   - `inicio = max(fin de la estación anterior del lote, próximo minuto libre del recurso, llegada de materiales si es corte)`;
   - asignar los minutos en los días hábiles del recurso, que pueden abarcar varios días. Se modela la hora del día porque la regla de secado la necesita;
   - **secado** (RN-11): tras el teñido, el lote espera `secado_horas` (inicial 4). Si el teñido termina después de `corte_secado_hora` (inicial 14:00), el lote continúa recién al día hábil siguiente.
3. **Materiales**: calcular la necesidad con la lista de materiales vigente. El cuero lleva un 5 % de holgura (RN-04). Si `disponible < necesidad`, la fecha de corte es la de llegada de la compra en tránsito o, si no hay, `hoy + plazo del proveedor` (plazo en peak durante septiembre y diciembre), redondeando la compra al lote mínimo.
4. **Tope de hebillas de fragua** (RN-10): las C4-F consumen el cupo mensual de 200. Si se excede, el lote pasa al mes siguiente con cupo.
5. **Fecha de entrega** = fin de control y empaque + `dias_despacho` (parámetro por destino, inicial 1 día hábil).

**Salida** (`ResultadoPromesa`): fecha sugerida, fecha solicitada, **holgura** (días), **limitante principal** (`capacidad:<recurso>`, `material:<código>`, `tope_fragua`, `secado` o `calendario`) con un texto explicativo, materiales requeridos frente a disponibles, el cupo del cliente (RN-13: si se excede, exige autorización), el margen estimado (precio − costo de materiales) y una lista de **alternativas**, cada una con su fecha resultante:
- comprar al proveedor de respaldo (por ejemplo, cuero de Concepción en 2 días a $145.000);
- entrega parcial (cantidad posible a la fecha solicitada);
- adelantar en la cola, que remite al simulador.

**Restricciones del motor**: no persiste nada, es determinista (misma entrada, misma salida) y tiene complejidad O(lotes × estaciones × días).

**Pruebas mínimas**:
- **CA-02**: un pedido C4-F que excede las 200 hebillas al mes indica `tope_fragua` y propone alternativas.
- **CA-03**: un pedido café con el stock de la Tabla B.12 detecta el faltante de 5,3 pieles y sugiere comprar en múltiplos de 10.
- **Propiedad**: ningún recurso supera sus minutos diarios y ningún corte empieza antes de que haya material.
- **Propiedad**: agregar un pedido nunca adelanta las fechas de los pedidos que van antes en la cola.

## 3. Simulador de urgencias (`motores/simulador.py`), RF-11

Ejecuta la promesa dos veces: con la cola vigente y con la cola modificada (pedido urgente insertado o prioridad cambiada). Devuelve, por cada pedido, la fecha vigente, la fecha nueva, los días de diferencia y si queda fuera de su fecha comprometida.

**Nunca persiste** (propiedad probada). Aplicar una simulación es un servicio aparte, que exige un motivo, vuelve a ejecutar la promesa en una transacción, actualiza las fechas planificadas y registra en la bitácora. Las fechas confirmadas al cliente no cambian solas: se generan avisos de atraso (HU-28).

**CA-04**: simular un pedido urgente de CL-02 muestra los pedidos desplazados, como CL-04, sin guardar cambios.

## 4. Reservas (`apps/inventario/services.py`), RF-05

- `disponible = físico − reservas vigentes` (RN-02). El saldo físico se mantiene en `Material` (columna con `CHECK >= 0`) y cada cambio crea un `MovimientoInventario`.
- **Reservar** (al aprobar): en una transacción, `select_for_update()` sobre las filas de `Material` ordenadas por id (para evitar *deadlocks*). Se verifica que el disponible alcance y se crean las `Reserva`. Si no alcanza, se rechaza y se pide reevaluar (CU-06).
- **Consumir**: al registrarse el término del corte de un lote, se convierte la reserva en un movimiento de consumo.
- **Liberar**: al cancelar o rechazar, se libera solo lo no consumido (RN-05).
- **Idempotencia**: `clave_operacion` única por operación (RN-06).
- **Prueba RNF-06**: 20 reservas simultáneas con hilos y conexiones reales a PostgreSQL no dejan stock negativo (`pytest` con `transaction=True`).

## 5. Proyección de demanda (`motores/proyeccion.py`), RF-12

**Promedio móvil ponderado con índice estacional**:
- índice del mes `m` = promedio, sobre los años completos disponibles antes del año proyectado, de `demanda(m) / promedio mensual de ese año`;
- base = `0,5·d(t−1)/I(t−1) + 0,3·d(t−2)/I(t−2) + 0,2·d(t−3)/I(t−3)` (desestacionalizada);
- pronóstico `F(t) = base × I(t)`;
- error mostrado: MAPE de los últimos 12 meses (meta ≤ 15 %).

La proyección se hace por producto, distribuyendo el total con la mezcla de la Tabla B.3, y luego por material con la lista de materiales.

**Prueba de referencia**: con la serie de la Tabla B.8 (índices calculados con 2024 y 2025), el pronóstico de enero a octubre de 2026 da un **MAPE ≈ 10,4 %**. Enero de 2026 tiene un 39,8 % de error porque viene después del peak de diciembre. El valor exacto depende de los redondeos, así que la prueba debe aceptar ±0,5 puntos.

**CA-11**: ejecutada en julio o agosto, la proyección debe alertar la falta de capacidad y materiales para septiembre.

## 6. Reorden y compra sugerida (`motores/reorden.py`), RF-12

Por material y proveedor principal:
- `consumo_diario` = proyección del período convertida a material ÷ días hábiles;
- `plazo` = plazo normal o en peak, según el mes de llegada;
- `punto_reorden = consumo_diario × (plazo + dias_seguridad)` (`dias_seguridad` es parámetro, inicial 3);
- `fecha_quiebre` = primer día en que `disponible + llegadas − consumo acumulado < 0`;
- alerta cuando `disponible + en_transito ≤ punto_reorden` o cuando la fecha de quiebre ocurre antes de `hoy + plazo`;
- `cantidad_sugerida = max(0, necesidad(hasta hoy + plazo + cobertura_dias) − disponible − en_transito)`, redondeada hacia arriba al **lote mínimo** (`cobertura_dias` es parámetro, inicial 30).

Restricciones:
- **bodega**: 60 pieles en total (RN-15);
- **cupo de crédito** de la curtiembre: $20 M menos la deuda vigente;
- **tope de fragua**: 200 al mes.

Si una compra no cabe, se propone dividirla en entregas o usar el proveedor de respaldo, indicando el costo extra. El dueño aprueba o descarta (CU-12), y la administración emite la OC.

## 7. Corte de cuero (`motores/corte.py`), RF-13

- Zona útil por piel: 250 × 63 cm (parámetro). `columnas_por_piel`: 15 para correas de 4 cm y 20 para 3 cm (Tabla B.6, parámetros).
- **Largo de tira** = largo de la correa + 12 cm.
- Dos tiras comparten una columna si suman ≤ 250 cm (RN-12).
- **Heurística**: ordenar las tiras de mayor a menor y emparejar con dos punteros: la más larga con la más corta que quepa; si no cabe ninguna, la tira usa una columna sola. Se agrupa por ancho y color (no se mezclan pieles de distinto color).
- `pieles_estimadas = ceil(columnas / columnas_por_piel) × (1 + holgura 5 %)`, con `retazo_pct` estimado por área no usada.
- La salida es un `PlanCorte` con sus `ColumnaCorte` (largo A, largo B y cantidad de columnas iguales), más las correas por piel.

**Prueba de referencia**: 1.000 correas de 4 cm con la mezcla de largos 15 / 35 / 30 / 20 % (90, 100, 110 y 120 cm) emparejan todo y dan **30,0 correas por piel teóricas**, sin holgura. La empresa obtiene hoy 27,2, y la meta con el sistema es 28,6.

**Propiedad**: ninguna columna supera los 250 cm y la cantidad de tiras es igual a la cantidad pedida.

**CA-12**: con un pedido de varios largos, el plan respeta los 250 cm y estima las pieles.

## 8. Comparación con y sin sistema (`motores/comparacion.py`), RF-17 y HU-58

Repite una serie de pedidos (por ejemplo, la de 2026 con la demanda de la Tabla B.8 y la mezcla de la Tabla B.3) en dos escenarios con **la misma capacidad simulada**:
- **Sin sistema**: se promete la fecha que pide el cliente según su plazo exigido (Tabla B.1), sin revisar capacidad ni materiales. Las compras se hacen al detectar la falta (plazo completo) y la prioridad es por orden de llegada con urgencias.
- **Con sistema**: se promete con el motor de promesa, se compra con reorden y se respetan los topes.

En ambos escenarios se ejecuta la producción con el mismo modelo de capacidad y se calculan OTIF, error de fecha, fechas acertadas (±1 día) y faltas de material. Los parámetros y el resultado de cada corrida se guardan (CU-27). Esta es una **evidencia de diseño**: no reemplaza la medición en la operación real, y la pantalla debe decirlo.

## 9. Indicadores (`apps/indicadores`)

Las fórmulas, el origen de los datos, la frecuencia y los umbrales están en `docs/requisitos/requisitos.md` ("Implementación de los indicadores de negocio" y "Umbrales de seguimiento"). Cada indicador muestra la línea base, el valor actual, la meta, el estado (normal, en alerta o crítico) y el **porcentaje de datos faltantes**. Por ejemplo, un pedido entregado sin despacho registrado se cuenta como faltante y no como cumplido.

## HU-82 Disponibilidad consolidada

Disponible real = físico − reservado − cortado sin existencia sin conciliar. Necesidad adicional = suma de requerimientos sin reserva y por_cortar de las reservas. Faltante actual = max(0, necesidad adicional − disponible real). Neto por comprar = max(0, faltante actual − compras pendientes). Redondear al múltiplo de lote_minimo del proveedor. El hueco ya descontado del disponible no se suma otra vez a demanda. El reparto orientativo consume stock libre una sola vez, primero compromisos y después solicitudes, por número. La propiedad de conservación y el ejemplo 4 necesarias/1 libre/3 faltantes se prueban en tests/motores/test_disponibilidad.py. Ninguna de estas operaciones reserva o recibe material.

## HU-83 y HU-84 Definiciones de medición

Entregadas = suma de LineaDespacho.cantidad en despachos entregados por resuelto_en local. Devoluciones = cantidades aceptadas por resuelto_en local; valor neto a precio de línea sin IVA. No usar la fecha de creación del pedido como fecha de venta entregada. Producción = cohorte de lotes por creación de orden, plan vs estado terminado al corte. Consumo = movimientos ligados por avance/reserva/defecto a los pedidos de la cohorte; sin mezclar unidades. Proveedores = plazos en días corridos ponderados por cantidad aceptada del mismo material/proveedor; fechas inconsistentes se excluyen del promedio y se advierten. Revisión = huella ordenada de hechos y datos pertinentes del mes; cambio invalida su vigencia. DemandaHistorica no se suma al histórico transaccional.

## HU-87 Evaluación temporal y escenarios

motores/predictivo.py compara tres métodos con cortes comunes completos. Mínimo 24 meses, máximo 120, horizonte 1–6. Suavizado: calcular efectos mensuales aditivos sobre últimos 24 meses, retirar esos efectos, actualizar nivel = alfa × dato ajustado + (1−alfa) × nivel anterior y reponer efecto al predecir; truncar cantidades a cero. La selección usa MAE; fallar un corte excluye al método, no reduce su muestra. Sin cortes suficientes se informa respaldo estacional, sin ganador probado. Conciliar: adicional=max(0,previsión−entregado−firme); total=firme+adicional. Código previo y metas de referencia se conservan.
