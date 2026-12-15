# Hoja de ruta de desarrollo

Base: Informe 1 (metodología) e Informe 2 (pruebas e implementación). El curso dura 18 semanas: formulación (S1 a S5), **construcción (S6 a S15, 300 h, cinco incrementos de dos semanas)** y validación y cierre (S16 a S18, 90 h). El equipo dedica 30 horas por semana entre dos personas. Las 40 historias Must (174 puntos) van primero. Las Should y Could solo entran si un incremento termina antes, en el orden recomendado más abajo.

## Reglas de avance

1. Un incremento termina solo cuando cumple su **definición de terminado** (ver `CLAUDE.md`) y sus escenarios CA pasan en una prueba automatizada.
2. No se empieza el incremento siguiente con pruebas rojas o cobertura bajo la meta.
3. Si un incremento se atrasa más de media semana, se recorta alcance Should o Could; nunca las reglas críticas ni sus pruebas.
4. Al cerrar cada incremento: demostración, etiqueta git `vI<n>`, nota en `docs/BITACORA_DESARROLLO.md` (qué se hizo, qué quedó, qué decisiones se tomaron) y actualización de `06_DECISIONES.md` si hubo desvíos.

## Resumen

| Incremento | Semanas | Contenido | Pts Must | Resultado verificable |
|---|---|---|---|---|
| I1 | 6 y 7 | Base, pedidos y catálogo | 38 | Pedido registrado con materiales calculados |
| I2 | 8 y 9 | Inventario y abastecimiento | 32 | Reservas seguras y compra sugerida |
| I3 | 10 y 11 | Planificación y simulador | 32 | Fecha calculada y urgencia simulada |
| I4 | 12 y 13 | Producción y sin conexión | 36 | Lote registrado con y sin señal |
| I5 | 14 y 15 | Venta, documentos y comparación | 36 | Flujo completo y comparación anual |
| I6 | Ampliación | Sitio público, cuentas y paneles | 53 | Portada y catálogo públicos, cuentas de clientes aprobadas y paneles por rol |
| Validación | 16 a 18 | Alfa, carga, estrés, seguridad, recuperación, beta en el taller y aceptación | — | Informe de pruebas y acta de aceptación |

## I1. Base, pedidos y catálogo (semanas 6 y 7)

**Objetivo**: base técnica completa y el pedido único funcionando de punta a punta. Al terminar, cualquier pedido de cualquier canal queda registrado con número único, materiales calculados y permisos correctos.

**Fase 0 (los primeros días de I1; no se salta)**:
1. Repositorio con la estructura de `01_DISENO.md` §4, `uv`, `pyproject.toml`, `package.json` (plantillas en `docs/plantillas/`), Ruff, ESLint, Prettier y pre-commit.
2. `infra/docker-compose.yml` con PostgreSQL 17, Redis, web, worker, beat y vite. Un comando para levantar todo.
3. Settings divididos (base, dev, test, prod), django-environ y `.env.example`.
4. `cuentas.Usuario` propio **antes de la primera migración**, con roles, allauth con MFA obligatorio para dueño y administración, Argon2, `rules` y `Bitacora` con su servicio `registrar()`.
5. django-vite con una isla React vacía y Tailwind funcionando en una plantilla base.
6. CI en GitHub Actions: lint, tipos, pytest con cobertura, Vitest, Bandit, pip-audit y build.
7. `/salud/`, y la carga de datos semilla (`manage.py cargar_caso`) con los datos de `05_DATOS_SEMILLA.md`.

| HU | Historia | Criterio de aceptación | RF | Pts |
|---|---|---|---|---|
| HU-01 | Registrar un pedido de cualquier canal | Número correlativo común para todos los canales | RF-01 | 3 |
| HU-02 | Solicitar un pedido en el portal | Queda pendiente de revisión, sin fecha confirmada | RF-01 | 5 |
| HU-03 | Armar un pedido en un carro | Elige producto, color, largo y cantidad, y ve una fecha estimada | RF-01 | 5 |
| HU-04 | Ver el estado de mis pedidos | Solo ve sus pedidos, nunca costos ni otros clientes | RF-01 | 3 |
| HU-05 | Agrupar encargos de consumidores en un lote semanal | Respeta el cupo semanal y registra el abono | RF-01 | 3 |
| HU-06 | Manejar precios por cliente y canal | Aplica el precio vigente y conserva el precio del pedido | RF-16 | 3 |
| HU-07 | Guardar los datos tributarios del cliente | Registra RUT, razón social, giro y dirección | RF-16 | 2 |
| HU-08 | Mantener una lista de materiales por producto | Incluye cantidades, unidad y versión | RF-04 | 3 |
| HU-09 | Ver los materiales que exige un pedido | Calcula por producto e incluye 5 % de holgura en cuero | RF-04 | 3 |
| HU-13 | Cargar datos iniciales e historial | Valida formatos y muestra errores por fila | RF-05 | 5 |
| HU-54 | Administrar usuarios y roles | Operarios y clientes no ven costos ni márgenes | RF-08 | 3 |

**Aceptación del incremento**: CA-01, CA-09 (acceso ajeno rechazado), CA-22 (usuario desactivado). Demostración: un pedido presencial y otro desde el portal reciben números distintos y aparecen en la misma bandeja.

## I2. Inventario y abastecimiento (semanas 8 y 9)

**Objetivo**: inventario confiable y abastecimiento anticipado. Separar el stock físico, reservado y disponible, y sugerir compras respetando lotes, bodega, crédito y el tope de fragua.

Construir: movimientos con motivo, servicio de reservas con bloqueo de filas (`02_ALGORITMOS.md` §4), motor de proyección (§5) y motor de reorden (§6) en Python puro con sus pruebas de referencia, alertas por tarea Celery diaria, OC y recepción con diferencias.

| HU | Historia | Criterio de aceptación | RF | Pts |
|---|---|---|---|---|
| HU-10 | Registrar entradas, consumos y ajustes | Cada ajuste exige motivo y usuario | RF-05 | 5 |
| HU-11 | Reservar materiales al aprobar un pedido | Disponible = físico − reservado; nunca queda negativo | RF-05 | 5 |
| HU-14 | Saber cuándo se acabará cada insumo | Alerta al cruzar el punto de reorden y muestra fecha de quiebre | RF-12 | 5 |
| HU-15 | Una compra sugerida | Indica cantidad, proveedor y costo, respetando lotes mínimos | RF-12 | 5 |
| HU-16 | Controlar el tope de hebillas de fragua | Advierte si el pedido supera las 200 unidades mensuales | RF-12 | 2 |
| HU-17 | Crear órdenes de compra y recibir material | Actualiza stock y registra diferencias de calidad | RF-12 | 5 |
| HU-19 | Una proyección de demanda | Usa promedio móvil ponderado con índice estacional y muestra su error | RF-12 | 5 |

**Aceptación del incremento**: CA-03 (faltante de cuero café), CA-05 (20 reservas simultáneas), CA-11 (alerta antes de septiembre), CA-19 (recepción incompleta). Prueba de referencia: MAPE ≈ 10,4 % con la Tabla B.8.

## I3. Planificación y simulador (semanas 10 y 11)

**Objetivo**: el núcleo del proyecto. Una fecha con capacidad finita y explicada, y un simulador que no persiste.

Construir en este orden: (1) motor de capacidad con su **prueba de calibración** (≈ 1.590 correas al mes, ±2 % de 1.603); (2) motor de promesa con secado, materiales y tope de fragua; (3) endpoint de evaluación e isla React del evaluador; (4) aprobación con reserva transaccional y bitácora; (5) simulador e isla React. Medir el tiempo con 30 órdenes activas (≤ 3 s para evaluar y ≤ 5 s para simular).

| HU | Historia | Criterio de aceptación | RF | Pts |
|---|---|---|---|---|
| HU-21 | Configurar estaciones y tiempos estándar | Tiempos editables por estación y producto | RF-02 | 3 |
| HU-22 | Configurar calendario, ausencias y máquinas detenidas | Los días no disponibles cambian las fechas calculadas | RF-02 | 3 |
| HU-23 | Una fecha sugerida | Considera cola, capacidad, secado, materiales y plazo del proveedor | RF-02 | 8 |
| HU-24 | Evaluar un pedido y conocer la causa de su fecha | Muestra limitante, alternativas, margen y cupo del cliente | RF-02 | 8 |
| HU-25 | Aprobar o cambiar la fecha sugerida | Nada se confirma sin aprobación; registra quién y cuándo | RF-09 | 2 |
| HU-26 | Simular un pedido urgente | Lista pedidos desplazados y días de atraso, sin guardar cambios | RF-11 | 8 |

**Aceptación del incremento**: CA-02 (tope de fragua), CA-04 (urgencia de CL-02 desplaza a CL-04), CA-10 (cupo excedido exige autorización), RNF-03.

## I4. Producción y sin conexión (semanas 12 y 13)

**Objetivo**: el taller registra con QR, con o sin señal, y cada lote queda trazado.

Construir: generación de orden y lotes, etiquetas PDF con QR (segno y WeasyPrint), motor de corte (§7) con su plan, PWA (vite-plugin-pwa, Dexie, `barcode-detector` y la cola de `01_DISENO.md` §8), endpoint de sincronización idempotente con `Conflicto`, defectos y despacho parcial. Probar en una tablet Android real con Chrome lo antes posible: cámara, tamaño de los botones e instalación de la PWA.

| HU | Historia | Criterio de aceptación | RF | Pts |
|---|---|---|---|---|
| HU-31 | Generar órdenes de trabajo desde un pedido aprobado | Permite dividir en lotes y no duplica por reintento | RF-03 | 3 |
| HU-32 | Imprimir un QR por lote | Código único vinculado a orden y pedido | RF-03 | 3 |
| HU-33 | Registrar inicio y término en mi estación con el QR | Guarda fecha, operario y cantidad en un máximo de tres toques | RF-06 | 3 |
| HU-34 | Una sugerencia de corte por pedido | Combina largos y colores, y estima pieles y retazos | RF-13 | 5 |
| HU-36 | Registrar defectos y mermas | Registra motivo, cantidad y estación, y descuenta material | RF-15 | 3 |
| HU-38 | Registrar despachos y entregas parciales | No permite entregar más de lo terminado | RF-07 | 3 |
| HU-41 | Seguir registrando avance sin señal | Guarda localmente y muestra los registros pendientes | RF-14 | 8 |
| HU-42 | Que mis registros se sincronicen al volver la señal | Cada registro tiene identificador único y el servidor resuelve conflictos | RF-14 | 8 |

**Aceptación del incremento**: CA-06 y CA-07 (cortes de red, sin duplicados), CA-12 (corte de 250 cm), CA-16 (entrega parcial), CA-17 (traza de un lote devuelto mediante consulta; la pantalla HU-37 es Should), CA-20 (QR leído por la tablet), RNF-04 (tres toques y 10 s) y RNF-05 (50 cortes).

## I5. Venta, documentos y comparación (semanas 14 y 15)

**Objetivo**: cerrar el ciclo comercial y producir la evidencia de validación.

Construir: tienda pública con carro y Webpay Plus (create, retorno y commit), adaptador OpenFactura con cola, reintentos e idempotencia (ambiente de desarrollo), documentos ligados al pedido, cobranza básica y la comparación con y sin sistema (§8) con sus resultados guardados.

| HU | Historia | Criterio de aceptación | RF | Pts |
|---|---|---|---|---|
| HU-43 | Comprar en la tienda con un carro | Selecciona variantes y ve el plazo estimado | RF-16 | 5 |
| HU-44 | Pagar el abono o el total con Webpay | La confirmación se valida desde el servidor | RF-16 | 5 |
| HU-45 | Ver neto, IVA y total | Cada entrega queda asociada a su documento | RF-16 | 2 |
| HU-46 | Generar la factura desde un pedido | Usa ambiente de prueba y guarda el folio | RF-16 | 5 |
| HU-47 | Emitir una boleta en la venta a consumidor | Usa ambiente de prueba y guarda el folio | RF-16 | 3 |
| HU-48 | Emitir notas de crédito y débito | Referencia el documento original | RF-16 | 3 |
| HU-50 | Ver el estado de los documentos | Muestra rechazos y reintenta sin duplicar | RF-16 | 5 |
| HU-58 | Comparar la operación con y sin sistema | Repite un año de pedidos y compara indicadores | RF-17 | 8 |

**Aceptación del incremento**: CA-13 (rechazo y reintento de factura sin duplicar), CA-14 (pago adulterado), CA-15 (comparación anual), CA-23 (tarjetas de prueba aprobada y rechazada).

## I6. Sitio público, cuentas y paneles (ampliación del 10-11-2026)

Se agregó cuando el sitio se publicó como Talabartería Chillán (D-46, D-47). Requiere I1 a I5. Son 15 historias Must y 53 puntos; las Should (HU-64, HU-74, HU-78 y HU-79) y la Could (HU-68) se construyen en el mismo paso si hay holgura.

| HU | Historia | Criterio |
|---|---|---|
| HU-60 | Como dueño, quiero configurar los datos de contacto, el horario y los textos del sitio, para mantenerlos sin programar | Edita WhatsApp, teléfono, correo, redes, dirección, horario, portada, presentación y pie; cada cambio queda en la bitácora |
| HU-61 | Como dueño, quiero administrar las categorías y los productos del catálogo web, para decidir qué se muestra | Crea, ordena, publica u oculta categorías y productos con descripción y fotos |
| HU-62 | Como dueño, quiero definir si un producto se vende en línea o se cotiza, para no prometer lo que el taller no programa | Solo se vende en línea un producto con variantes, precio vigente, lista de materiales y tiempos estándar; los demás muestran un rango o "cotización personalizada" |
| HU-63 | Como dueño, quiero subir fotos de productos y el video de portada, para presentar la empresa | Acepta solo imágenes válidas bajo un tamaño máximo, quita los metadatos y genera miniaturas |
| HU-65 | Como visitante, quiero ver la presentación de la empresa y el catálogo sin iniciar sesión, para conocer los productos | Portada, catálogo con filtros, presentación y contacto se ven sin cuenta, en computador y en teléfono |
| HU-66 | Como visitante, quiero contactar a la empresa por WhatsApp, teléfono o correo desde el sitio, para consultar o cotizar | Los enlaces se generan desde la configuración y abren la aplicación correspondiente |
| HU-67 | Como visitante, quiero leer la política de privacidad y los términos de venta, para conocer mis derechos | Páginas públicas editables que incluyen el tratamiento de datos personales y el derecho a retracto |
| HU-69 | Como visitante, quiero crear una cuenta de cliente con correo y clave o con Google, para comprar en la tienda | Verifica el correo, o lo toma verificado de Google; el registro nunca otorga un rol interno |
| HU-70 | Como empresa, quiero solicitar una cuenta mayorista con los datos de mi empresa, para comprar al por mayor | Valida el RUT y los datos tributarios; la cuenta queda pendiente y no ve precios mayoristas ni puede pedir |
| HU-71 | Como dueño, quiero aprobar o rechazar las solicitudes de cuentas mayoristas, para controlar quién compra con precio especial y crédito | Al aprobar asigna categoría, plazo, cupo y precios; al rechazar exige motivo; avisa al solicitante y registra la decisión en la bitácora |
| HU-72 | Como cliente, quiero un acceso separado del de los trabajadores, para usar solo lo que me corresponde | Un cliente no entra por el acceso de trabajadores ni un trabajador por el de clientes; ambos rechazos usan el mismo mensaje genérico |
| HU-73 | Como visitante, quiero armar el carro sin cuenta e iniciar sesión solo al pagar, para no perder lo que elegí | El carro se conserva al ingresar o crear la cuenta; sin sesión no se puede pagar |
| HU-75 | Como operario, quiero entrar directo a la pantalla del taller, para registrar avances sin buscar menús | Al ingresar ve sus lotes y el lector de QR, sin precios ni clientes |
| HU-76 | Como administradora, quiero un panel del día con mis tareas pendientes, para no olvidar despachos, cobros ni documentos | Muestra pedidos por revisar, despachos y documentos del día, cobranza vencida, recepciones esperadas, alertas de material y pagos por conciliar |
| HU-77 | Como dueño, quiero un panel con lo que espera mi decisión y los indicadores clave, para decidir a tiempo | Muestra propuestas, cuentas mayoristas, ajustes y compras por aprobar, conflictos del taller, OTIF, carga del taller y ventas del mes |

Condiciones externas: credenciales OAuth de Google Cloud (ingreso con Google) y un proveedor de correo (verificación de cuentas y avisos). Sin ellas, el botón de Google queda oculto y en desarrollo los correos se ven en la consola.

## Historias Should recomendadas (si hay holgura)

Orden sugerido por su aporte a la validación. Por ejemplo, la bitácora visible y el tablero son necesarios para medir los indicadores, y el conteo físico mide la exactitud de inventario. Nota: la **tabla `Bitacora` y su registro se construyen en I1**, porque los exige RNF-10. La HU-55 es solo su pantalla de consulta.

| HU | Historia | Prioridad | Pts |
|---|---|---|---|
| HU-55 | Una bitácora de acciones críticas | Should | 2 |
| HU-56 | Un tablero de indicadores | Should | 5 |
| HU-12 | Hacer un conteo físico | Should | 3 |
| HU-27 | Registrar cambios y cancelaciones | Should | 3 |
| HU-37 | Ver la historia de un lote | Should | 3 |
| HU-52 | Controlar abonos, pagos y vencimientos | Should | 3 |
| HU-53 | Exportar ventas y compras del mes | Should | 2 |
| HU-28 | Avisar atrasos y cambios al cliente | Should | 5 |
| HU-30 | Ver el taller y un Gantt | Should | 5 |
| HU-49 | Emitir guías de despacho | Should | 3 |
| HU-39 | Gestionar devoluciones y garantías | Should | 5 |
| HU-57 | Conocer el costo real de cada pedido | Should | 3 |
| HU-29 | Recalibrar los tiempos estándar | Should | 5 |
| HU-18 | Controlar pagos y crédito con proveedores | Should | 3 |
| HU-20 | Planificar una temporada con escenarios | Should | 8 |
| HU-59 | Atender solicitudes sobre datos personales | Should | 3 |

Total recomendado: 61 puntos. Quedan para trabajo futuro: HU-35 Registrar retazos y subproductos (Could, 3 pts); HU-40 Integrar el courier (Could, 5 pts); HU-51 Recibir facturas de proveedores (Could, 5 pts).

## Validación (semanas 16 a 18, 90 h)

Según el capítulo VI del Informe 2:

| Semana | Actividad | Horas |
|---|---|---|
| 16 | Prueba alfa en preproducción (todos los CA Must) | 18 |
| 16 | Carga, estrés y seguridad (Locust y OWASP ZAP) | 12 |
| 17 | **Beta en el taller**: 5 días hábiles con las cuatro personas, pedidos reales en paralelo al método actual, SUS al final | 18 |
| 17 | Simulacros de recuperación (restaurar base de datos y 50 cortes de red) | 6 |
| 17 y 18 | Corrección de defectos | 16 |
| 18 | Aceptación con el dueño, con acta | 8 |
| 18 | Informe de pruebas y cierre | 12 |

Durante la beta, OpenFactura y Webpay siguen en ambientes de prueba: no se emiten documentos válidos ni se cobra.

## Después de la entrega

La puesta en marcha gradual de seis semanas (Informe 2, §7.1) no forma parte de la construcción. Las tareas técnicas que requiere están en el incremento correspondiente: cuentas a nombre de la empresa, validación de Transbank, OpenFactura en producción y carga de datos iniciales.
### Actualización D-51 de HU-54 y HU-72 (11-11-2026)

Local y demo utilizan contraseña más código de correo para dueño y administración: seis dígitos, cinco minutos y tres errores. Se conserva el backlog de 80 historias y su estimación; es una actualización de criterios, no una historia adicional. Las bandejas compartidas son solo de pruebas; producción mantiene TOTP. Criterios y evidencia en historias.md, D-51 y ACCESO_CORREO_DEMO.md.


## I7 Centro de notificaciones por perfil (12-11-2026)

Estado al 12 de noviembre de 2026: HU-81 implementada y verificada en local antes del nuevo motor; sin despliegue remoto. Evidencia técnica y operación en docs/CENTRO_NOTIFICACIONES_HU81.md y docs/BITACORA_DESARROLLO.md. Pendientes: aceptación en tablet física, definición empresarial de umbrales y política de atención, estimación y calendario. El backlog vigente conserva 82 historias: 79 estimadas por 311 puntos; HU-80, HU-81 y HU-82 sin estimación.

Historia: HU-81; requisito: RF-21; aceptación: CA-81.1 a CA-81.12. Se construye sobre los eventos existentes y puede completarse antes del nuevo motor. No exige OR-Tools ni el pronóstico ampliado.

Orden: contratos y permisos → registro transaccional de eventos → distribución idempotente → bandeja/campana/historial → seguimiento e integración por área → verificación. La entrega es local; producción exige validación separada. No se cambia todavía la distribución de semanas ni las horas de la línea base.

## I8 Evaluación de materiales y abastecimiento

HU-82 se incorpora el 12-11-2026 como ampliación Must, RF-22 e I8, antes del nuevo motor. El backlog queda en 82 historias; se conservan 311 puntos en las 79 estimadas. HU-80, HU-81 y HU-82 no tienen puntos asignados. La aceptación empresarial, la prueba en tablet física y la calendarización permanecen pendientes.

Secuencia: HU-81 → HU-82 (listas y saldos, evaluación, alternativas, aprobación y evidencia) → nuevo motor. Entrega local sin modificar la línea base inicial ni atribuir fechas, puntos o presupuesto no estimados.

## I9 Históricos y análisis visual

La ampliación HU-83/HU-84 del 12-11-2026 incorpora RF-23/RF-24 e I9 antes del nuevo motor. El alcance vigente es de 84 historias: 79 estimadas por 311 puntos y HU-80 a HU-84 sin estimación. La implementación y evidencia locales se registran en la bitácora; aceptación en tablet física, validación empresarial y calendario permanecen pendientes. No se despliega al servidor remoto ni se entrena un modelo.

Secuencia: HU-81 → HU-82 → HU-83 (calidad/fuentes) → HU-84 (visualización) → nuevo motor. No se altera la línea base inicial de horas ni se asignan puntos o fechas sin estimación.

## I10 Unificación visual y armonización cromática

La ampliación HU-85/HU-86 del 12-11-2026 incorpora RF-25/RF-26 e I10 para unificación visual y armonización cromática del sistema antes del nuevo motor. El alcance vigente es de 86 historias: 79 estimadas por 311 puntos y HU-80 a HU-86 sin estimación. La implementación, pruebas y regeneración de las 75 capturas locales se registran en la bitácora; aceptación en tablet física, validación empresarial y calendario permanecen pendientes. No se despliega al servidor remoto ni se altera la lógica de negocio.

Secuencia: HU-81 → HU-82 → HU-83 → HU-84 → HU-85 (unificación de controles y jerarquía operativa) → HU-86 (armonización cromática y semántica de estados) → nuevo motor. No se altera la línea base inicial de horas ni se asignan puntos o fechas sin estimación.

## I11 Motor predictivo

El 14-11-2026 se incorpora HU-87, RF-27 e I11 por instrucción del usuario. El alcance alcanza 87 historias: las 79 estimadas conservan 311 puntos y HU-80 a HU-87 permanecen sin estimar. Se implementa un primer motor predictivo evaluable con los datos de partida del caso; no se exige información empresarial real como condición de desarrollo. No se espera coincidencia exacta con el futuro. Las pruebas, resultados y limitaciones se registran en la bitácora y en backend/evidencia/hu87/. Esta entrega es local. No se incorporan CP-SAT ni nuevas bibliotecas científicas y no se despliega al servidor.

Secuencia: diseño HU87 → pruebas de referencia → motor puro → servicio/versiones → pantalla → verificación. CP-SAT y ML avanzado son posteriores.


## Ajuste HU-88 de navegación pública (I6)

Formalizado el 14-11-2026: acceso interno desde Intranet en el footer y retiro de su enlace del contenido del login de clientes. Implementado y verificado localmente; 88 pruebas de accesos/registro aprobadas. Puntos por estimar; no altera I11 ni se publica al servidor.


## I12 a I15 Perfiles, facturación por período, sitio comercial y BI (20-11-2026)

Por instrucción del usuario se incorporan HU-89 a HU-103 (RF-28 a RF-33; D-60 a D-65), tras contrastar con el código sus requerimientos y las observaciones del académico guía. Son 15 historias y 86 puntos (68 Must y 18 Should), unas 146 h a 1,7 h por punto. Backlog vigente: 103 historias, 397 puntos en las 94 estimadas; HU-80 a HU-88 siguen por estimar. El diseño detallado (spec, plan y tareas) está en `docs/especificaciones/I12_I15/`.

| Incremento | Historias | Pts | Resultado verificable |
|---|---|---|---|
| I12 Perfiles y orden interno | HU-89, HU-90, HU-91, HU-103 | 26 | Una persona con varios roles cambia de rol activo, y cambian el menú, los permisos y el color; el dueño ve como máximo 5 entradas |
| I13 Facturación por período | HU-92, HU-93 | 11 | Finanzas emite una factura mensual por cliente que referencia las guías elegidas, sin duplicar despachos |
| I14 Sitio comercial y mayoristas | HU-94 a HU-100 | 28 | Ficha pública con botón «Mayorista», filtro tributario automático, pantalla inicial, historia y chatbot |
| I15 BI integrado | HU-101, HU-102 | 21 | Panel `/bi/` único, conciliado con las fuentes y filtrado por rol |

Secuencia original: I12 → I13 → I15, actualizada por I16 a I12 → I16 → I13 → I15 (ver «I16 Flujo integrado entre áreas»). I14 no depende de I12 ni de I13 y puede avanzar en paralelo, salvo HU-97, que usa el rol Jefe comercial para la revisión previa. I15 va al final porque consume los hechos de facturación de I13. Cada incremento cierra con una revisión por perfil (cliente minorista, cliente mayorista, operario, administrador, dueño, finanzas y jefes de sección), una entrada en la bitácora y el E2E del flujo principal.


## I16 Flujo integrado entre áreas (20-11-2026)

Por instrucción del usuario se incorporan HU-104 a HU-111 (RF-34; D-66), tras la observación del académico guía: las áreas deben trabajar conectadas, cada una valida lo que entrega a la siguiente y el flujo completo de un pedido tiene que verse. Son 8 historias y 37 puntos (34 Must y 3 Should), unas 63 h a 1,7 h por punto. Backlog vigente: 111 historias, 434 puntos en las 102 estimadas; HU-80 a HU-88 siguen por estimar. Criterios en `requisitos/HU104_111_FLUJO_INTEGRADO.md`.

| Incremento | Historias | Pts | Resultado verificable |
|---|---|---|---|
| I16 Flujo integrado entre áreas | HU-104 a HU-111 | 37 | Un pedido de 100 correas pasa por Comercial, Bodega, Producción, Bodega, Despacho y Finanzas con un usuario distinto en cada etapa; Finanzas solo factura lo que Bodega recibió y la línea de tiempo del pedido muestra cada paso con su responsable |

Secuencia actualizada: I12 → I16 → I13 → I15. I16 va antes de I13 porque HU-107 define qué despacho es facturable y HU-92 reutiliza esa regla. Usa los roles y el rol activo de I12, por lo que empieza cuando I12 cierre su revisión. Dentro de I16: HU-108 y HU-109 primero (bandeja y línea de tiempo, que usan las demás), luego HU-104, HU-105, HU-106 y HU-107, y al final HU-110 y HU-111. I14 sigue en paralelo.

El diseño detallado de I16 está en `docs/especificaciones/I12_I15/`: `spec.md` §3.1 (flujo entre secciones), `plan.md` §2.1 y las tareas T16.1 a T16.14 en `task.md`.
