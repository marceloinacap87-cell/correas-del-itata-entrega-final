# Plan técnico I12 a I16

Base: `spec.md`, D-60 a D-66 y el código vigente al 20-11-2026. Orden de ejecución: I12 → I16 → I13 → I15, con I14 en paralelo (§7). Se respetan las reglas de `CLAUDE.md`:

- servicios con `transaction.atomic()` e idempotencia;
- nada se borra;
- bitácora en cada acción crítica;
- permisos con `rules` y `for_user()`;
- Django 5.2;
- sin dependencias nuevas.

## 1. Situación actual relevante

| Área | Código | Observación |
|---|---|---|
| Roles | `apps/cuentas/models.py` (`Rol`, `Usuario.rol`), `apps/cuentas/rules.py` (`_rol()`) | Todos los predicados pasan por `_rol()`: es el punto único para introducir el rol activo. Hay 56 lecturas directas de `.rol` fuera de las pruebas |
| Menú | `apps/sitio/menu.py` (`Enlace`, `GrupoMenu`, `_interno`, `_perm`, `_dueno_con`) | Ya filtra por predicado; se reorganiza por rol |
| Paneles | `apps/cuentas/paneles.py`, `templates/paneles/dueno.html` | Las tarjetas «Por decidir» e indicadores ya existen; se reutilizan |
| Documentos | `apps/facturacion/models.py` (`DocumentoTributario.despacho` FK, restricción `documento_base_unico_por_despacho`), `documentos.py` (`solicitar_documento`, `montos_entrega`, `lineas_entrega`) | Un documento por despacho; la unicidad depende de la FK |
| Mayoristas | `apps/cuentas/models.py` (`SolicitudMayorista`, `EstadoSolicitud`), `mayoristas.py`, `forms_mayoristas.py` | El flujo de aprobación existe |
| Sitio | `apps/sitio/models.py` (`ConfiguracionSitio.nosotros_*`), `views_publicas.py`, `parciales/_tarjeta.html`, `_preguntas_frecuentes.html` | No hay ruta de ficha; las preguntas frecuentes son fijas |
| Indicadores | `apps/indicadores/` (`analitica.py`, `historicos.py`, `operacion.py`, `predictivo.py`, `comparaciones.py`) | Hay cálculos repartidos entre módulos |
| Estilos | `frontend/src/comun/tokens.css`, `estilos.css`, `publico/` | Tokens de HU-86 |
| Aprobación | `apps/ventas/aprobaciones.py` (`aprobar_pedido`), `apps/inventario/reservas.py` (`reservar_materiales`) | La aprobación reserva y falla si hay faltante; no hay un paso previo de Bodega |
| Órdenes | `apps/produccion/services.py` (`generar_orden`), `produccion/rules.py` | `produccion.generar_orden` es solo del dueño |
| Despacho | `apps/ventas/despachos.py` (`saldos_despacho`, `registrar_despacho`), `ventas/rules.py` (`ventas.registrar_despacho`) | El saldo se calcula con los avances de término en la última estación |
| Avisos | `apps/notificaciones/eventos.py` (`desde_bitacora`), `services.py` (`emitir`, `_destinatarios`), `models.py` (categorías por rol) | Los avisos nacen de las acciones de la bitácora: basta agregar acciones y tipos nuevos |
| Bitácora | `apps/cuentas/models.py` (`Bitacora`), `cuentas/services.py` (`registrar`) | Tiene índice por `(entidad, entidad_id)`, pero no guarda el rol activo |
| PDF | `apps/produccion/etiquetas.py` (`generar_pdf`, WeasyPrint) | Se reutiliza para exportar la línea de tiempo |

## 2. I12 — Perfiles y orden interno

### Modelo (`apps/cuentas`)

- `Rol`: se agregan `FINANZAS`, `JEFE_PRODUCCION`, `JEFE_BODEGA` y `JEFE_COMERCIAL`.
- `AsignacionRol` (usuario, rol, asignado_por, asignado_en, motivo, `revocado_en` nulo). Restricción única parcial `(usuario, rol)` mientras `revocado_en` es nulo. No se borra: se revoca.
- `Usuario.rol` se mantiene como **rol activo** persistido, para no romper los 56 usos. Se valida en `clean()` y en el servicio que el rol activo esté asignado.
- Migración de datos reversible: por cada usuario se crea su `AsignacionRol(rol=usuario.rol)`.
- Conjuntos: `ROLES_INTERNOS` pasa a incluir los 4 roles nuevos. `ROLES_CON_SEGUNDO_FACTOR` incluye dueño, administración y finanzas. `ROLES_TRABAJADORES` incluye todos los internos más el operario.

### Servicios (`apps/cuentas/roles.py`, nuevo)

- `asignar_rol(actor, usuario, rol, motivo)` y `revocar_rol(...)`: `atomic` y bitácora. Rechazan combinar roles de cliente con internos y revocar el último rol.
- `cambiar_rol_activo(usuario, rol)`: verifica la asignación vigente, actualiza `usuario.rol`, rota la sesión con `cycle_key` y registra en la bitácora.
- `roles_de(usuario)` y `exige_segundo_factor(usuario)`: este último es verdadero si cualquier rol asignado lo exige. Se usa en el middleware MFA actual.

### Permisos

- `rules.py`: un predicado por rol nuevo y los permisos de la matriz. Por ejemplo:
  - `facturacion.emitir_periodo` → finanzas;
  - `planificacion.*` → jefe de producción;
  - `inventario.*` y `compras.*` → jefe de bodega;
  - `ventas.ver_bandeja` y `catalogo.*` → jefe comercial.
- `es_interno` se amplía. El dueño **conserva** los permisos de lectura y de decisión, pero los enlaces operativos salen de su menú.
- La matriz queda documentada en `01_DISENO.md` §2 y como tabla de datos en `tests/cuentas/matriz_roles.py`, que usa la prueba parametrizada.

### Interfaz

- `sitio/menu.py`: `MENU_POR_ROL: dict[Rol, tuple[GrupoMenu, ...]]`. Se mantiene el filtro por permiso como segunda barrera.
- `_encabezado_trabajador.html`: insignia del rol activo y selector cuando hay más de un rol (POST a `/equipo/rol/`, con CSRF).
- Tras el ingreso con varios roles, una pantalla `/equipo/elegir-rol/`.
- `paneles/dueno.html`: «Por decidir» con las tarjetas existentes (`tarjetas_por_decidir`), 6 a 8 indicadores de `indicadores_del_mes` con tendencia y un enlace al BI. «Tareas del día» se va a los paneles de cada sección.
- Paneles nuevos: `paneles/finanzas.html`, `produccion.html`, `bodega.html` y `comercial.html`, con las tarjetas existentes de `paneles.py` repartidas por sección.
- `tokens.css`: `--rol-dueno`, `--rol-finanzas`, … y sus pares `--rol-*-texto`. En `base.html`, `data-rol="{{ user.rol }}"` en `<body>` y la regla `[data-rol=finanzas] { --rol: var(--rol-finanzas) }`. La franja, la insignia y el enlace activo usan `var(--rol)`.

### Riesgos

- **Usos directos de `.rol`:** se revisan con un grep y la regresión completa. Como `usuario.rol` sigue siendo el rol activo, su semántica no cambia.
- **MFA:** una persona que agrega el rol de finanzas pasa a necesitar TOTP. Se prueba el flujo.

## 2.1 I16 — Flujo integrado entre áreas

Va después de I12 y antes de I13. Usa el rol activo, la matriz de permisos y los paneles por sección de I12.

### Base común (HU-108 y HU-109, primero)

- `Bitacora.rol` (CharField, en blanco para los registros anteriores): `registrar()` lo llena con `usuario.rol` al momento de la acción. Es un campo nuevo, no una edición de filas existentes, así que la bitácora sigue siendo inmutable. Toca `cuentas/models.py`, compartido con I12: se hace después de cerrar T12.11.
- App nueva `apps/flujo` (sin modelos de negocio propios, salvo el parámetro de HU-110):
  - `flujo/etapas.py`: `Etapa` (TextChoices con las 8 etapas de `spec.md` §3.1), `SECCION_DE_ETAPA` y `etapa_de(pedido) -> EtapaActual(etapa, rol_responsable, desde)`. Se deduce de los estados y registros existentes, sin un campo nuevo en `Pedido`.
  - `flujo/responsables.py`: `responsable_de(rol) -> Rol`, que devuelve el dueño si ninguna cuenta activa tiene una `AsignacionRol` vigente con ese rol (CA-108.5).
  - `flujo/bandejas.py`: `por_atender(usuario) -> list[Tarea]` según el rol activo. Cada sección tiene una consulta con `select_related`, sin N+1:
    - Bodega: pedidos `EVALUADO` sin revisión vigente y lotes terminados sin recepción completa.
    - Producción: pedidos `CONFIRMADO` con reserva completa y sin orden.
    - Comercial: lotes con recepción conforme y saldo por despachar.
    - Finanzas: despachos facturables (`facturacion/facturable.py`).
    - Dueño: lo de los roles sin persona asignada, más las excepciones pendientes.
  - `flujo/trazabilidad.py`: `linea_de_tiempo(pedido, usuario) -> list[Hito]`. Lee la bitácora del pedido y de sus entidades relacionadas (revisiones, orden, lotes, recepciones, despachos y documentos) en una sola consulta por `(entidad, entidad_id__in)`. Los avances se resumen por estación desde `RegistroAvance`. Las etapas sin hito aparecen como pendientes con su sección. Los importes solo se incluyen si el usuario tiene `ventas.ver_importes`.
- Avisos: `notificaciones/eventos.py` (`desde_bitacora`) agrega las acciones nuevas y los tipos `materiales_por_revisar`, `faltante_informado`, `orden_por_generar`, `lote_por_recibir`, `lote_recibido` y `despacho_por_facturar`. `_destinatarios` usa `responsable_de()` para que el aviso llegue al dueño cuando el rol no tiene a nadie.
- Interfaz:
  - `/equipo/por-atender/`: bandeja del rol activo, enlazada desde el panel de cada sección (I12).
  - `/pedidos/<n>/trazabilidad/`: pestaña nueva del detalle del pedido (`templates/ventas/detalle.html`) con la línea de tiempo y su versión PDF (`?formato=pdf`, con `generar_pdf`).
  - La cabecera del detalle muestra la etapa actual, la sección que lo tiene y desde cuándo (CA-108.3).

### Visto bueno de Bodega (HU-104)

- Modelo `inventario.RevisionMateriales`: pedido, resultado (`VISTO_BUENO` o `FALTANTE`), detalle (JSON con material, necesario, disponible y faltante), `fecha_reposicion` nula, usuario, rol, `clave` única, `creada_en` e `invalidada_en` nula. No se borra: una revisión nueva deja la anterior invalidada.
- Servicio `inventario/revisiones.py`:
  - `revisar_materiales(usuario, numero, resultado, fecha_reposicion, clave)`, con `atomic`, `select_for_update` del pedido y bitácora (`dar_visto_bueno_materiales` o `informar_faltante_materiales`). El faltante crea o actualiza la propuesta de compra de HU-82.
  - `revision_vigente(pedido)`.
  - `sigue_vigente(revision)`: compara el disponible actual con el necesario del detalle (CA-104.5).
- `aprobar_pedido` exige una revisión vigente con visto bueno. Si no la hay, el dueño puede aprobar con `sin_visto_bueno=True` y motivo, registrado como `aprobar_sin_visto_bueno`. Si la revisión ya no sigue vigente, se rechaza la aprobación y se avisa a Bodega. `reservar_materiales` no cambia (D-04).
- Los encargos de la tienda (`tienda/checkout.py`) no pasan por aquí (CA-104.0).
- Permiso `inventario.revisar_materiales` → jefe de bodega y dueño.

### Órdenes por Producción (HU-105)

- `produccion.generar_orden` → `es_dueno | es_jefe_produccion`.
- `generar_orden` verifica la reserva completa con `faltantes_reserva(pedido)`. Si falta material, solo el dueño puede seguir con `sin_reserva_completa=True` y motivo (`generar_orden_sin_reserva`).
- Se actualizan la matriz de `01_DISENO.md` §2 y `tests/cuentas/matriz_roles.py` (CA-105.5).

### Recepción de terminados (HU-106)

- Modelo `produccion.RecepcionLote`: lote, usuario, rol, `conformes` y `diferencia` (enteros con signo, para que una corrección sea una fila nueva), `motivo_diferencia` (`FALTANTE` o `DEFECTO`), `defecto` FK nula a `Defecto`, motivo, `corrige` FK nula a sí misma, `clave` única y `creada_en`. `CheckConstraint`: una corrección exige motivo.
- Servicio `produccion/recepciones.py`:
  - `recibir_lote(usuario, lote_id, conformes, diferencia, motivo_diferencia, clave)`, con `atomic` y `select_for_update` del lote. Verifica que lo recibido acumulado no supere lo terminado. Registra `recibir_lote` en la bitácora, y la diferencia por defecto usa el registro de defectos existente.
  - `recibidas_conformes(lote)`.
- `saldos_despacho`: `SaldoDespacho` suma `recibidas`, y `disponibles = recibidas - enviadas`. `terminadas` se mantiene para mostrar lo que falta recibir. `registrar_despacho` ya bloquea el pedido con `select_for_update`; se agrega el bloqueo de los lotes para la prueba de concurrencia (CA-106.4).
- `ventas.registrar_despacho` → `operacion_comercial | es_jefe_bodega` (CA-106.6).
- Pantalla `/bodega/recepciones/`, con la lista de lotes por recibir y un formulario por lote. Es de la intranet y no cambia la PWA.

### Despacho facturable (HU-107)

- `Despacho.validacion` (choices `RECEPCION` o `MIGRACION`, nulo): `registrar_despacho` la fija en `RECEPCION`, porque después de HU-106 todo despacho sale de lo recibido. La migración de datos marca los despachos anteriores como `MIGRACION` (CA-107.4) y es reversible.
- `facturacion/facturable.py`: `despachos_facturables(queryset)` filtra `estado=ENTREGADO`, `validacion` no nula y sin documento base. `es_facturable(despacho)` usa la misma función. Es la regla única que reutiliza HU-92 (CA-107.5).
- `solicitar_documento` llama a `es_facturable` antes del adaptador DTE y responde con `ValidationError` si no se cumple (CA-107.3).
- `facturacion/views.py`: `puede_facturar` usa `es_facturable`, y el detalle muestra la recepción, la entrega y sus responsables, con enlace a la trazabilidad.

### Tablero del flujo (HU-110)

- Modelo `flujo.TiempoReferencia` (etapa única, horas), editable por el dueño. La semilla lleva valores marcados [S] en `05_DATOS_SEMILLA.md`, no constantes en el código.
- `flujo/tablero.py`: `pedidos_por_etapa(usuario)` y `detenidos(usuario)`, que usan `etapa_de` y `TiempoReferencia`.
- Tarjeta nueva en el panel del dueño (HU-91), dentro de los 6 a 8 indicadores, y la versión por sección en el panel de cada jefe.

### Demostración (HU-111)

- `preparar_demo` crea el pedido de 100 correas de CL-01 en `EVALUADO`, con materiales suficientes. Es idempotente.
- `tests/e2e/test_flujo_integrado.py` tiene dos pruebas: una con un usuario por sección y otra con una cuenta de varios roles. Usan el adaptador DTE falso.
- Guion paso a paso en `docs/DEMO_SERVIDOR.md`.

### Riesgos

- **Pedidos existentes:** los pedidos ya aprobados no se ven afectados, porque el visto bueno solo se exige al aprobar. Los lotes en curso sin recepción aparecen en la bandeja de Bodega, y sus despachos ya hechos se marcan `MIGRACION`.
- **Pruebas actuales de despacho:** las que despachan directo desde lo terminado deben registrar antes la recepción. Se ajustan con una fábrica de pruebas `lote_recibido()`.
- **Archivos compartidos con I12:** `cuentas/models.py`, `rules.py` de cada app, `menu.py` y `paneles.py`. Por eso I16 empieza cuando cierra I12.

## 3. I13 — Facturación por período

### Modelo (`apps/facturacion`)

- `DocumentoDespacho` (documento FK, despacho FK). Lleva la restricción única parcial sobre `despacho` para los documentos base (tipos 33 y 39, sin original), duplicada en el campo `es_base` para poder indexarla. Es la **única fuente de verdad de «despacho facturado»**.
- `DocumentoTributario.despacho` pasa a `null=True`. Nueva `CheckConstraint`: la guía (52) y los documentos por despacho tienen despacho, y la factura de período tiene `periodo` y despacho nulo. Campos nuevos: `periodo` (DateField, primer día del mes, nulo) y `cliente` (FK nula, obligatoria si hay período).
- Migración de datos: se crea un `DocumentoDespacho` por cada documento base existente. Es reversible.

### Servicios (`facturacion/periodo.py`, nuevo)

- `despachos_facturables(cliente, periodo)`: aplica la regla única de `facturacion/facturable.py` (HU-107, I16) y filtra por cliente y por `resuelto_en` dentro del mes. Al llegar `DocumentoDespacho`, «sin documento base» pasa a leerse de esa tabla en `facturable.py`, sin una segunda versión de la regla.
- `previsualizar(cliente, despachos)`: suma `lineas_entrega` y aplica `montos_entrega` una sola vez sobre el conjunto, para que el IVA se redondee como un solo documento.
- `emitir_factura_periodo(actor, cliente, periodo, despacho_ids, clave)`. Dentro de `atomic` hace:
  1. `select_for_update` de los despachos;
  2. verifica que sean del cliente y del período, y que no estén facturados;
  3. crea el `DocumentoTributario` tipo 33 con un `detalle` que incluye las referencias a las guías (folio y fecha de cada tipo 52);
  4. crea los `DocumentoDespacho`;
  5. registra en la bitácora y notifica;
  6. encola el envío con `on_commit`, igual que hoy.

  La idempotencia va por `clave`.
- `openfactura.py`: el adaptador agrega el bloque de referencias (`TpoDocRef` 52, `FolioRef` y `FchRef`) y mantiene el falso de pruebas.
- `solicitar_documento` (por despacho) también escribe el `DocumentoDespacho`.
- Aviso de plazo: si la fecha de hoy es posterior al día 10 del mes siguiente al período, se muestra un aviso y no se bloquea (D-62).

### Interfaz

- `/facturacion/periodo/`: formulario con año, mes y cliente, tabla de despachos con casillas, vista previa y botón «Emitir factura».
- `/facturacion/resumen/`: resumen por cliente y mes (HU-93), que reutiliza `exportaciones.PeriodoForm` y su CSV.

## 4. I14 — Sitio comercial y mayoristas

### Ficha y botón (HU-94 y 95)

- `sitio/urls.py`: `catalogo/<slug:slug>/` → `views_publicas.producto`. `Producto` necesita `slug` único: migración que lo genera desde `codigo` y `nombre`.
- La plantilla `sitio/producto.html` reutiliza el precio de la tarjeta (`tarjeta.precio`). Muestra fotos, variantes y colores, sin costos ni stock (CA-94.4).
- `cuentas/mayoristas.py`: `destino_mayorista(usuario, producto) -> (url, estado)` resuelve sin sesión → login con `next`, consumidor sin solicitud → formulario, pendiente o rechazada → estado, y cliente empresa → `portal:precios#<codigo>`.

### Solicitud y filtro (HU-96 y 97)

- `SolicitudMayorista`: campos `tipo_negocio` (choices y `tipo_negocio_otro`), `sitio_web` (URLField opcional) y `redes` (opcional). En `EstadoSolicitud` se agregan `VERIFICANDO`, `NO_ADMITIDA` y `VERIFICACION_PENDIENTE`. `PENDIENTE` pasa a significar «pendiente del dueño».
- `SolicitudMayorista.verificacion` (JSONField) guarda el resultado por regla, la fuente («simulado» o el proveedor) y la fecha.
- Puerto en `apps/integraciones/tributario.py`: `VerificadorTributario.consultar(rut) -> SituacionTributaria(inicio_actividades, vigente, actividades: list[(codigo, glosa)])`, con `VerificadorSimulado` (tabla de RUT de la demo) y `VerificadorProveedor` (httpx y respx en las pruebas). Se elige por `VERIFICADOR_TRIBUTARIO` en el entorno.
- Motor puro `motores/admision.py`: `evaluar(rut, situacion, actividades_permitidas) -> Resultado(admitida, motivos)`. Usa el dígito verificador del módulo 11 existente y se prueba con Hypothesis.
- `ActividadPermitida` (código SII, glosa, activa), editable por el dueño. La semilla cubre el comercio de artículos de cuero, la talabartería, la venta al por menor y por mayor, el agro y la ferretería.
- Tarea de Celery `verificar_solicitud(id)` con reintentos exponenciales. Ante una falla técnica la solicitud queda en `VERIFICACION_PENDIENTE`.
- Avisos al dueño (`_avisar_duenos`) solo cuando el estado pasa a `PENDIENTE`. El jefe comercial ve las solicitudes en revisión previa, pero solo el dueño decide (`decidir_solicitud_mayorista` sin cambios).

### Presentación (HU-98, 99 y 100)

- Pantalla inicial: parcial `_pantalla_inicial.html` en `portada.html` y un módulo TypeScript `frontend/src/publico/pantalla_inicial.ts`. Funciona así:
  - el logo está visible por CSS solo con la clase `js` en `<html>`, así que sin JavaScript no bloquea;
  - se oculta con `canplay` del video, con un mínimo de 1 s y un máximo de 4 s;
  - usa `sessionStorage` dentro de `try/catch`;
  - con `prefers-reduced-motion` aparece sin transición;
  - lleva `aria-hidden` y no recibe el foco.

  Prueba con Vitest.
- Historia: `HitoHistoria` (año, título, texto y orden) y `ConfiguracionSitio.historia_texto`. Se edita en `sitio/configurar.html` con su historial, el mismo saneamiento que `nosotros` y una línea de tiempo en `nosotros.html`.
- Chatbot:
  - modelo `PreguntaFrecuente` (pregunta, respuesta, palabras_clave, orden, activa) y `ConsultaSinRespuesta` (contador por día, sin texto, CA-100.6);
  - motor puro `motores/coincidencia.py`, que normaliza con NFKD, quita tildes y palabras vacías, aplica sinónimos y puntúa por solapamiento ponderado (pregunta × 1 y palabras clave × 2), con un umbral editable;
  - endpoint `GET /api/v1/preguntas/?q=` sin sesión, con límite de tasa;
  - el panel actual con `popover` suma el campo de búsqueda y conserva el acordeón como respaldo sin JavaScript;
  - el administrador edita las preguntas en `/sitio/preguntas/`, y una migración carga las 6 preguntas actuales.

## 5. I15 — BI integrado

### App `apps/bi` (nueva)

- Dimensiones:
  - `DimFecha` (día, mes, año, trimestre e índice estacional);
  - `DimCliente` (cliente, categoría, canal y región);
  - `DimProducto` (producto, línea y variante);
  - `DimMaterial`;
  - `DimArea` (Comercial, Producción, Bodega, Finanzas).
- Hechos, con granularidad diaria y marca de `origen` (real, sintético o histórico, HU-83):
  - `HechoVenta` (pedido, línea, unidades, neto y canal);
  - `HechoDespacho` (OTIF y atraso);
  - `HechoDocumento` (tipo, neto, IVA y total);
  - `HechoPago` (monto y días de cobro);
  - `HechoInventario` (foto diaria de físico, reservado y disponible);
  - `HechoConsumo`;
  - `HechoCompra` (plazo real contra comprometido);
  - `HechoProduccion` (minutos por estación y eficiencia).
- `CargaBI` (versión, inicio, fin, filas por hecho, estado y huella).
- Servicio `bi/carga.py`: `cargar(desde, hasta, clave)` usa una ventana deslizante. Borra y reinserta **solo filas de hechos de la ventana**: son tablas derivadas y regenerables, no registros de negocio, así que no aplica la regla de no borrar. Todo va en `atomic`, con idempotencia por clave y huella.
- Tarea de Celery `bi.cargar_nocturna` en `beat_schedule` a las 02:00, y un botón «Actualizar ahora» para el dueño.
- `bi/conciliacion.py`: compara los totales mensuales de los hechos con las fuentes. Se usa en las pruebas y se muestra como estado en el panel.
- Consultas en `bi/consultas.py`, con funciones por indicador, filtros como dataclass (`FiltroBI`) y agregaciones del ORM con `values().annotate()`.

### Migración de indicadores

- `indicadores/analitica.py`, `operacion.py` y `comparaciones.py` pasan a leer de `bi.consultas` donde el cálculo sea equivalente, con pruebas de igualdad antes y después.
- El motor predictivo (HU-87) mantiene su núcleo y toma la serie mensual de `HechoVenta`.

### Interfaz

- `/bi/?area=&desde=&hasta=&cliente=&producto=`: pestañas con `aria-current`, una tabla equivalente por gráfico y un CSV por gráfico. Se reutiliza la isla `frontend/src/analitica` (Chart.js).
- Permisos: el dueño ve todas las áreas y cada jefe ve solo la suya (`bi.ver_area` con objeto `DimArea`). Las rutas antiguas del análisis redirigen con 301 a la pestaña equivalente.

## 6. Verificación por incremento

- Pruebas unitarias, de propiedades (motores `admision` y `coincidencia`) e integrales.
- Prueba de concurrencia en PostgreSQL para la factura de período: 2 solicitudes simultáneas no deben dejar despachos duplicados.
- Prueba de concurrencia en PostgreSQL para I16: 2 recepciones simultáneas del mismo lote no superan lo terminado, y 2 despachos simultáneos no superan lo recibido.
- Matriz de permisos parametrizada por rol, con un caso negativo por recurso.
- E2E con Playwright:
  - I12: cambio de rol activo;
  - I16: pedido de 100 correas de punta a punta, con un usuario por sección y con una cuenta de varios roles;
  - I13: emisión de período;
  - I14: ficha → Mayorista → solicitud;
  - I15: BI filtrado.
- Revisión por perfil con el cliente minorista, el cliente mayorista, el operario, el administrador, el dueño, finanzas y los 3 jefes: capturas a 390, 800 y 1280 px.
- Rendimiento con la carga de 24 meses: panel del dueño en menos de 1 s y BI en menos de 1,5 s (p95).
- Ruff, mypy, ESLint, tsc, Bandit, pip-audit, migraciones reversibles y cobertura de 80 % o más (90 % o más en motores).
- Revisión independiente por un agente de solo lectura al cerrar cada incremento.

## 7. Orden y paralelismo

```
I12 (roles) ──► I16 (flujo integrado) ──► I13 (facturación) ──► I15 (BI)
     └──► HU-97 revisión del jefe comercial
I14 (sitio) ─ independiente, en paralelo, salvo el último paso de HU-97
```

I16 va antes de I13 porque HU-92 reutiliza la regla de despacho facturable de HU-107, y antes de I15 porque el BI suma los hechos de recepción y los tiempos por etapa.

Archivos compartidos que obligan a trabajar en serie: `cuentas/models.py` (I12, `Bitacora.rol` de I16 y HU-96/97), `rules.py` y `menu.py` (I12 y luego I16, I13, I14 e I15), `ventas/despachos.py` y `facturacion/documentos.py` (I16 y luego I13), `paneles.py` (I12 e I16) y `tokens.css` (I12 y HU-98).
