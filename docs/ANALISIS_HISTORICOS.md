# Análisis visual y calidad de históricos

HU-83/RF-23 y HU-84/RF-24 forman I9, antes del nuevo motor. El dueño dispone de `/analisis/` y `/analisis/calidad/` en el menú Indicadores. Administración, operarios y clientes no acceden a estas vistas globales ni a la exportación. No se agregan dependencias: Chart.js ya estaba instalado.

## Recorrido del dueño

Seleccionar de uno a 36 meses, producto y color; por defecto se muestran los últimos 24 meses cerrados. Los gráficos de ventas y producción obedecen esos filtros. Los saldos de inventario son actuales/globales, consumo corresponde a la cohorte global de pedidos creados en el período y proveedores a las recepciones del período; estas vistas declaran su alcance y no simulan filtros por variante sin atribución fiable.

Las tarjetas separan unidades entregadas del período y estado operativo actual. Las líneas muestran entregas/devoluciones y comparación de meses entre años. El mapa de intensidad conserva celdas desconocidas. Los gráficos de materiales separan unidades de medida, y los de proveedores usan días. Las leyendas permiten ocultar/mostrar series; las tablas conservan los valores exactos. Los enlaces conducen a HU-82, recepción, producción y calidad. Sin JavaScript, los filtros y las tablas siguen disponibles.

La tabla mensual permite abrir la calidad de un mes. El dueño registra área, estado completo/parcial declarado, fuente, motivo y si revisó la disponibilidad. Cada revisión nueva conserva su autora/autor, fecha, clave y huella; no hay operación de edición en la aplicación. Datos nuevos o corregidos invalidan su vigencia. No se puede declarar completo el mes actual. Marcar completo es una declaración sustentada del responsable, no una auditoría externa.

Los intervalos de falta de material se registran con fuente y fechas, sin cambiar stock. Ausencia de intervalos no demuestra disponibilidad continua. Las revisiones de ventas se invalidan si se incorporan intervalos pertinentes. No se calculan ventas perdidas ni demanda no atendida a partir de estos datos.

## Diccionario de medición

| Medida | Población y fecha | Límites |
|---|---|---|
| Correas entregadas | LineaDespacho de despachos entregados, por resuelto_en local | Sin fecha efectiva no se incluye y se señala el problema; no es solicitud ni cobro |
| Devueltas | ReclamoEntrega de tipo devolución aceptado, por resuelto_en | Garantías y rechazos no se restan; una devolución sin fecha impide preparar ventas mientras no pueda atribuirse |
| Valor neto | Cantidad entregada/devuelta × precio neto congelado de su línea | CLP sin IVA; no representa facturación, caja ni margen |
| Estados de solicitudes | Pedidos creados en el período y su estado actual | No reconstruye fechas históricas de aprobación/cancelación |
| Inventario | Físico, reservado y necesidad adicional de HU-82 al corte | No es inventario histórico diario ni material futuro recibido |
| Producción | Lotes por mes de creación de orden; cantidad planificada y terminada por estado al corte | No prueba fecha de término ni horas de trabajo |
| Consumo y merma | Misma cohorte de pedidos; movimientos acumulados ligados por avance, reserva diferida y defecto | Plan congelado no implica ejecución completa; consumo faltante no se inventa; merma medida no es holgura |
| Proveedores | Recepciones del período, por proveedor/material; plazo esperado/real desde aprobación | Ponderado por cantidad aceptada del mismo material; rechazo sin cantidad aceptada no genera plazo medio; fechas negativas se excluyen y señalan |
| Referencia del caso | DemandaHistorica mensual sin desglose | Se muestra por separado, sin sumar transacciones ni inventar producto/color |

Se utiliza America/Santiago y límites de meses semiabiertos. Los totales parten de líneas de despacho y devoluciones independientes, para no multiplicar ventas al unir otras tablas. Se conserva Decimal en el servidor; JavaScript convierte a números únicamente para dibujar magnitudes, sin decidir stock, precios o estados.

## Preparación y exportación

Sin hechos y sin revisión, un mes es «sin datos». Una revisión completa/vigente de ventas permite declarar cero; el mes actual sigue parcial. Para considerar un mes preparado se requieren las cuatro áreas completas y vigentes, disponibilidad revisada y ausencia de bloqueos automáticos. La preparación no demuestra capacidad predictiva ni autoriza entrenar o desplegar un modelo.

El CSV de observaciones corresponde al filtro visible y conserva cantidades, valores, corte, estado, clasificación sintética, revisión/huella de ventas, disponibilidad e intervalos declarados. No contiene contactos de clientes, datos de pago ni texto libre susceptible de ejecutarse como fórmula. La exportación de entrenamiento solo admite meses reales preparados; si no existen devuelve 409 con explicación. Nunca se exporta la demo como entrenamiento real. Los pedidos marcados importar_historico_demo se identifican y excluyen fuera de demo; el entorno demo etiqueta todo el tablero como sintético. Una exportación revisada es una fotografía al corte, no un conjunto inmutable de entrenamiento ya versionado.

No se dibujan pronósticos ni bandas de incertidumbre inexistentes. La proyección anterior sigue disponible como herramienta separada. Calendario comercial validado y evaluación retrospectiva del nuevo motor siguen siendo trabajo posterior; las fechas de campañas del histórico sintético no son evidencia causal.

## Operación local

Respaldar la base y aplicar `python manage.py migrate indicadores` con el perfil apropiado. La migración `0003_revisionhistorico_ventanasinstock` crea dos tablas de evidencia; no modifica ventas, reservas ni compras. Compilar Vite y reiniciar el servidor para cargar el manifest. La entrada analitica se excluye del precache del taller; los datos privados van en el HTML autenticado con no-store, fuera de IndexedDB y del service worker.

Pruebas en tests/indicadores/test_analitica.py, test_revision_concurrencia.py, tests/e2e/test_analitica.py y frontend/src/analitica/series.test.ts. Evidencia en backend/evidencia/hu84 y bitácora. La aceptación empresarial de las definiciones, fuentes reales, revisión en tablet física y despliegue requieren verificación separada. No se enviaron datos a una plataforma BI externa.
