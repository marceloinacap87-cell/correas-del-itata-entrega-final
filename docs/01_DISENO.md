# Diseño de la aplicación

Sistema de gestión de pedidos, producción y abastecimiento para **Correas del Itata SpA** (Chillán), publicado como **Talabartería Chillán** en `talabarteriachillan.cl` (D-46). Este documento fija qué se construye y cómo se organiza. Las fuentes completas están en `docs/fuentes/`; los requisitos, en `docs/requisitos/`.

## 1. Qué problema resuelve

La empresa promete fechas sin relacionar capacidad, materiales, proveedores y avance real. Por eso cumple solo el 65 % de los pedidos completos y a tiempo, se equivoca en 6,5 días promedio y tiene 3 faltas de material al mes. El sistema debe:

1. Registrar todos los pedidos con un número único (portal, tienda, WhatsApp o teléfono).
2. **Calcular una fecha de entrega con capacidad finita** y explicar qué la limita.
3. **Reservar materiales** al aprobar y separar el stock físico, reservado y disponible.
4. **Anticipar compras** con proyección de demanda, punto de reorden y topes de proveedor.
5. **Sugerir el corte** de las pieles por columnas.
6. **Registrar el avance en el taller con QR, aunque no haya señal**, sin pérdidas ni duplicados.
7. Emitir documentos tributarios (OpenFactura), cobrar con Webpay Plus, despachar y medir indicadores.

El aporte de ingeniería está en los puntos 2 a 6. Lo administrativo es la base que entrega los datos.

## 2. Actores y roles

| Rol (código) | Persona del caso | Acceso | Segundo factor |
|---|---|---|---|
| `dueno` | Rodrigo Sepúlveda, dueño y jefe de producción | Todo; decide fechas, prioridades, compras y excepciones | Obligatorio |
| `administracion` | Carolina Riquelme, socia de administración y ventas | Pedidos, clientes, precios, compras, recepción, documentos, despacho y cobranza | Obligatorio |
| `operario` | Luis Fuentes (preparación) y Daniela Toro (confección) | Solo la PWA del taller: lotes asignados, avance, defectos | No (sesión por tablet, revocable) |
| `cliente_empresa` | Usuarios de CL-01 a CL-10 | Portal: sus pedidos, estado y documentos. Nunca costos ni otros clientes | Opcional |
| `consumidor` | Público | Tienda: catálogo, carro, pago, seguimiento de su encargo | No |

El contador **no tiene cuenta**: recibe el archivo mensual que exporta la administración (CU-25). Una aprobación puede delegarse con plazo y responsable (CU-28), y queda en la bitácora.

### Matriz de permisos (resumen)

| Recurso | dueno | administracion | operario | cliente_empresa | consumidor |
|---|---|---|---|---|---|
| Pedido: crear o registrar | Sí | Sí | No | Solo solicitud propia | Solo encargo propio |
| Pedido: evaluar, aprobar fecha o cambiar prioridad | Sí | Evaluar sí; aprobar solo con delegación | No | No | No |
| Costos y márgenes | Sí | Sí | No | No | No |
| Inventario: movimientos | Sí | Sí | Consumo implícito vía avance | No | No |
| Ajuste de inventario | Aprueba | Propone (con motivo) | No | No | No |
| Compras: aprobar sugerencia | Sí | No | No | No | No |
| Órdenes de compra y recepción | Sí | Sí | No | No | No |
| Parámetros (tiempos, topes, calendario) | Sí | No | No | No | No |
| Avance y defectos | Sí | Ver | Sí (lotes asignados) | No | No |
| Documentos tributarios | Sí | Sí | No | Ver los propios | Ver los propios |
| Usuarios y roles | Sí | No | No | No | No |
| Indicadores | Sí | Sí, sin márgenes por cliente | No | No | No |

Se implementa con permisos por objeto (`rules`): por ejemplo, `cliente_empresa` puede ver un pedido solo si `pedido.cliente == usuario.cliente`. Toda vista y todo endpoint declara su regla, y hay pruebas negativas de cambio de identificador (CA-09).

### Permisos por sección de I12

D-61 incorpora varios roles por cuenta. La matriz se evalúa sobre el rol activo. Para el alcance de I12, Administración conserva la gestión del sistema y pasa las operaciones comerciales, de bodega, de producción y financieras a sus perfiles de sección. Esta matriz actualiza la anterior para esos recursos.

| Perfil | Rutas habilitadas y verificadas | Límite |
|---|---|---|
| Dueño | Decisiones, análisis, bitácora y usuarios. Conserva acceso a las operaciones | El menú muestra cinco accesos, con enlaces operativos desde las decisiones y los indicadores |
| Administración | Usuarios, sitio público, privacidad y carga de datos | Las cuentas con rol Dueño se administran desde el perfil Dueño |
| Finanzas | Documentos y guías, cobranza, costos reales, pagos a proveedores y exportación contable | Los pedidos se consultan desde Finanzas |
| Jefe de producción | Planificación, Gantt, simulación de urgencia, preparación y generación de órdenes de producción (`produccion.generar_orden`), planes de corte, conflictos y taller | Simular no autoriza a aprobar pedidos; generar una orden sin reserva completa es excepción exclusiva del dueño |
| Jefe de bodega | Materiales, visto bueno de materiales por pedido (`inventario.revisar_materiales`), inventario, recepción de producto terminado (`/bodega/recepciones/`, `produccion.recibir_lote`), registro de despachos (`ventas.registrar_despacho`), proyección, órdenes de compra y condiciones de proveedores | Aprobar compras y registrar pagos tienen permisos propios |
| Jefe comercial | Bandeja y registro de pedidos, despachos, precios y catálogo web | La aprobación de pedidos, los costos internos y la emisión tributaria se rigen por permisos propios |

La prueba `tests/cuentas/test_matriz_roles.py` verifica respuestas autorizadas y rechazos (403/401) para los nueve roles en rutas sin parámetros, recursos parametrizados (GET y POST), endpoints API, permisos por objeto y aislamiento del rol activo. El BI se incorpora en su historia respectiva.

Cambios de I16 (D-66):

- Jefe de bodega: visto bueno de materiales (`inventario.revisar_materiales`, HU-104), recepción de terminados y registro de despachos (HU-106, T16.10).
- Jefe de producción: generar órdenes de trabajo (`produccion.generar_orden`, HU-105).
- Dueño: conserva esos permisos y es el único que aprueba sin visto bueno de Bodega (`aprobar_sin_visto_bueno`) o genera una orden sin reserva completa (`generar_orden_sin_reserva`), siempre con motivo.
- Todos los perfiles de trabajador: bandeja `/equipo/por-atender/` de su rol activo (HU-108) y pestaña de trazabilidad `/pedidos/<n>/trazabilidad/` según `flujo.ver_trazabilidad` (HU-109).

## 3. Arquitectura

**Monolito modular en Django + islas React + PWA del taller.**

```
                Navegador (notebook, teléfono)            Tablets del taller
                ┌──────────────────────────────┐        ┌─────────────────────────┐
                │ Plantillas Django (formularios,│        │ PWA React (taller)      │
                │ portal, tienda, admin)         │        │ Service Worker + Dexie  │
                │ + islas React (evaluador,      │        │ cola local (IndexedDB)  │
                │   simulador, Gantt)            │        └───────────┬─────────────┘
                └──────────────┬────────────────┘                    │ HTTPS /api/v1/taller/*
                               │ HTTPS                                │
          ┌────────────────────▼──────────────────────────────────────▼───────────┐
          │ Nginx ── Gunicorn ── Django 5.2 (vistas + DRF)                          │
          │   apps de dominio ─▶ servicios (transacciones) ─▶ motores (Python puro) │
          │   adaptadores: OpenFactura, Webpay, correo, almacenamiento             │
          │ Celery worker + beat ◀── Redis (solo cola, sin datos oficiales)        │
          └───────────────┬────────────────────────────────────────────────────────┘
                          │ TLS, red privada
                 PostgreSQL 17 gestionado (DigitalOcean, PITR 7 días)
```

Principios obligatorios:

1. **Las reglas viven en el servidor.** Las pantallas solo muestran resultados y envían intenciones. La PWA nunca decide stock, fechas ni estados.
2. **Motores en Python puro** (`backend/motores/`), sin importar Django. Reciben estructuras de datos (dataclasses) y devuelven resultados. Así se prueban con Hypothesis y se miden sin base de datos.
3. **Servicios transaccionales** por app (`services.py`): toda operación que cambia stock, estado o dinero ocurre en un servicio con `transaction.atomic()`, `select_for_update()` y una clave de idempotencia.
4. **Adaptadores** para servicios externos (`apps/integraciones/`), con interfaz propia y una implementación falsa para pruebas y desarrollo.
5. **Nada se borra**: los estados y las anulaciones reemplazan la eliminación física en pedidos, movimientos, avances, documentos y pagos.
6. **Bitácora** de toda acción crítica (aprobaciones, ajustes, cambios de prioridad, cancelaciones, parámetros, usuarios), con usuario, fecha, motivo y referencia (RNF-10).

### Por qué este estilo (resumen de la decisión de los informes)

- Un solo equipo de dos personas y unos 49.000 registros al año: los microservicios agregan despliegue y consistencia distribuida sin beneficio.
- Django entrega usuarios, permisos, administración, formularios y ORM transaccional. DRF solo atiende a React y la PWA.
- React se usa **solo** donde la interacción lo justifica: el evaluador, el simulador, el Gantt y el taller sin conexión. El resto son plantillas, que son más rápidas de construir y mantener.

## 4. Estructura del repositorio

```
correas-itata/
├── CLAUDE.md                  instrucciones para el agente de desarrollo
├── docs/                      diseño, algoritmos, librerías, hoja de ruta, requisitos y fuentes
├── backend/
│   ├── pyproject.toml         dependencias (uv)
│   ├── manage.py
│   ├── config/                settings/{base,dev,test,prod}.py, urls.py, celery.py, wsgi.py
│   ├── motores/               Python puro: capacidad, promesa, simulador, reorden, proyeccion, corte, comparacion
│   ├── apps/
│   │   ├── cuentas/           Usuario, roles, reglas de permisos, Bitacora, delegaciones
│   │   ├── catalogo/          Producto, Variante, PrecioCliente, Material, ListaMateriales, LineaLista
│   │   ├── ventas/            Cliente, Pedido, LineaPedido, Pago, Despacho, LineaDespacho, Devolucion
│   │   ├── inventario/        MovimientoInventario, Reserva (servicio de reservas)
│   │   ├── compras/           Proveedor, ProveedorMaterial, OrdenCompra, LineaCompra, Proyeccion, Alerta
│   │   ├── planificacion/     Estacion, TiempoEstandar, Calendario; evaluación, aprobación y simulación
│   │   ├── produccion/        OrdenTrabajo, Lote, RegistroAvance, Defecto, PlanCorte, ColumnaCorte
│   │   ├── taller/            API de la PWA, sincronización idempotente, Conflicto
│   │   ├── facturacion/       DocumentoTributario, exportación contable
│   │   ├── tienda/            catálogo público, carro, checkout Webpay
│   │   ├── portal/            vistas del cliente empresa
│   │   ├── indicadores/       KPI, tablero y comparación con/sin sistema
│   │   └── integraciones/     openfactura/, webpay/, correo/ (interfaz + real + falsa)
│   ├── templates/  static/
│   └── tests/                 por app, más tests/motores/ y tests/e2e/ (Playwright)
├── frontend/                  Vite multientrada: evaluador, simulador, gantt, taller (PWA)
│   ├── package.json  vite.config.ts  tsconfig.json
│   └── src/{evaluador,simulador,gantt,taller,comun}/
├── infra/                     docker-compose.yml (dev), compose.prod.yml, nginx/, Dockerfiles
└── .github/workflows/ci.yml
```

### Ubicación de las 34 entidades

| App | Entidades |
|---|---|
| cuentas | Usuario, Bitacora |
| catalogo | Producto, Variante, PrecioCliente, Material, ListaMateriales, LineaLista |
| ventas | Cliente, Pedido, LineaPedido, Pago, Despacho, LineaDespacho, Devolucion |
| inventario | Reserva, MovimientoInventario |
| compras | Proveedor, ProveedorMaterial, OrdenCompra, LineaCompra, Proyeccion, Alerta |
| planificacion | Estacion, TiempoEstandar, Calendario |
| produccion | OrdenTrabajo, Lote, RegistroAvance, Defecto, PlanCorte, ColumnaCorte |
| taller | Conflicto |
| facturacion | DocumentoTributario |

El detalle de los campos está en `docs/requisitos/modelo_datos.md`. `Usuario` es un `AbstractUser` propio desde la primera migración (`AUTH_USER_MODEL = "cuentas.Usuario"`), con `correo` como identificador y `rol`. Un usuario `cliente_empresa` se vincula a un `Cliente`.

## 5. Estados principales

**Pedido**: `pendiente_revision` → `evaluado` → `aprobado` (fecha propuesta; reserva hecha) → `confirmado` (el cliente acepta) → `en_produccion` → `parcialmente_despachado` → `despachado` → `entregado`. Desde cualquier estado previo a `despachado` se puede pasar a `cancelado`. Si el cliente rechaza o no responde dentro del plazo, el pedido pasa de `aprobado` a `rechazado` y se libera la reserva (BPMN 1). Las transiciones están en una tabla explícita (`TRANSICIONES`) y se prueban con Hypothesis.

**Orden de trabajo**: `planificada` → `en_curso` → `terminada` | `anulada`. **Lote**: `pendiente` → `en_estacion(n)` → `terminado` → `despachado`. **Documento tributario**: `borrador` → `enviado` → `aceptado` | `rechazado` | `reintentando`. **Pago Webpay**: `iniciado` → `autorizado` | `rechazado` | `anulado`; solo `autorizado`, confirmado con `commit` en el servidor, confirma un encargo.

## 6. Pantallas

| Pantalla | Rol | Tecnología | Casos de uso |
|---|---|---|---|
| Ingreso, segundo factor y recuperación | Todos | Plantillas allauth | CU-28 |
| Bandeja de pedidos y solicitudes | dueno, administracion | Plantilla | CU-03 |
| Registro de pedido (cualquier canal) | administracion | Plantilla | CU-03 |
| **Evaluador de pedido** (fecha, limitante, alternativas, margen y cupo) | dueno | Isla React | CU-04, CU-05, CU-06 |
| **Simulador de urgencias** | dueno | Isla React | CU-08 |
| **Gantt y taller** (Should) | dueno | Isla React con frappe-gantt | HU-30 |
| Cambios y cancelaciones | dueno | Plantilla | CU-09 |
| Inventario, movimientos, conteo y alertas | dueno, administracion | Plantilla | CU-11, CU-13 |
| Compras sugeridas, OC y recepción | dueno, administracion | Plantilla | CU-12, CU-13 |
| Proyección de demanda | dueno | Plantilla con Chart.js | CU-10 |
| Órdenes, lotes, impresión QR y plan de corte | dueno, administracion | Plantilla y PDF | CU-14, CU-15, CU-16 |
| **PWA del taller**: escanear, iniciar o terminar, defecto, pendientes | operario | React PWA | CU-17, CU-18, CU-19 |
| Despacho y entregas parciales | administracion | Plantilla | CU-23 |
| Documentos tributarios | administracion | Plantilla | CU-22 |
| Cobranza y cupo | administracion | Plantilla | CU-24 |
| Exportación contable | administracion | Plantilla, archivo XLSX | CU-25 |
| Indicadores y comparación | dueno | Plantilla con Chart.js | CU-26, CU-27 |
| Parámetros (estaciones, tiempos, calendario, topes) | dueno | Plantilla | HU-21, HU-22 |
| Usuarios y bitácora | dueno | Plantilla | CU-28 |
| Portal cliente empresa: carro, solicitud y estado | cliente_empresa | Plantilla | CU-01, CU-02 |
| Tienda: catálogo, carro, pago y seguimiento | consumidor | Plantilla y Webpay | CU-20, CU-21 |

Los estilos se basan en Tailwind CSS 4 compilado por Vite, compartidos entre plantillas e islas. La interfaz está en español de Chile, y los montos van en CLP sin decimales en pantalla. La PWA usa botones grandes y un máximo de tres toques por avance (RNF-04).

## 7. API (DRF, `/api/v1/`)

Solo la consumen React y la PWA. Usa autenticación de sesión con CSRF (mismo origen), JSON y esquema OpenAPI con drf-spectacular en `/api/v1/schema/`.

| Método y ruta | Uso | Rol |
|---|---|---|
| `POST /pedidos/{id}/evaluacion` | Ejecuta el motor de promesa sin guardar cambios; devuelve fecha, limitante, alternativas, materiales, margen y cupo | dueno, administracion |
| `POST /pedidos/{id}/aprobacion` | Aprueba la fecha y reserva en una transacción; exige `clave_operacion` | dueno o delegado |
| `POST /simulaciones` | Simula un pedido urgente o un cambio de prioridad; devuelve los pedidos afectados con días de atraso, sin persistir | dueno |
| `POST /simulaciones/{id}/aplicacion` | Aplica una simulación con motivo; vuelve a ejecutar el motor | dueno |
| `GET /programacion` | Barras del Gantt por lote y estación | dueno |
| `GET /taller/lotes` | Lotes asignados a la estación o usuario (sin precios, costos ni clientes) | operario |
| `GET /taller/lotes/{codigo_qr}` | Detalle mínimo del lote | operario |
| `POST /taller/sincronizacion` | Lote de hasta 50 registros de avance o defecto con `clave_cliente`; respuesta por registro | operario |
| `GET /taller/estado` | Pendientes y conflictos del dispositivo | operario |

Retorno de Webpay: `GET|POST /tienda/pago/retorno` (vista Django, no API) ejecuta `commit` con `token_ws`. Las llamadas a OpenFactura salen desde tareas Celery.

## 8. Sincronización del taller (RF-14, RNF-05)

1. Al abrir la PWA y cada 5 minutos con señal, descarga `GET /taller/lotes` y lo guarda en Dexie (`lotes`).
2. Cada acción crea un registro en `cola` con `clave_cliente = crypto.randomUUID()`, `tipo` (`inicio`, `termino` o `defecto`), `codigo_qr`, `estacion`, `cantidad`, `ts_dispositivo` y `usuario`. Se guarda **antes** de intentar enviarlo, y la pantalla muestra "pendiente".
3. Un sincronizador envía la cola en orden al recuperar la conexión (evento `online`), cada 30 segundos y al abrir la app, en lotes de hasta 50.
4. El servidor procesa **cada registro en su propia transacción**:
   - si `clave_cliente` ya existe, responde `duplicado` (éxito idempotente);
   - si es válido (usuario, permiso, estado del lote, secuencia de estaciones y cantidades), lo aplica y responde `aplicado`;
   - si no, crea un `Conflicto` con su causa y responde `conflicto`.
5. El cliente elimina de la cola los registros `aplicado` y `duplicado`, y muestra los `conflicto` para que el dueño los revise. Ante un error de red o un 5xx, reintenta con espera exponencial (máximo 5 minutos).
6. La hora oficial es la del servidor; `ts_dispositivo` se conserva para auditoría. El índice único sobre `clave_cliente` en `RegistroAvance` y `Defecto` es la garantía final.
7. Workbox precachea la aplicación (*app shell*); los datos no van en la caché HTTP, sino solo en Dexie. Si se revoca la sesión, al siguiente contacto se borran `lotes` y `sesion`, y la cola pendiente se envía antes si la sesión sigue válida.

Prueba de aceptación: 50 cortes de red sin pérdidas ni duplicados (RNF-05), con Playwright alternando `context.set_offline()` más conciliación en el servidor.

## 9. Integraciones

| Servicio | Adaptador | Ambiente de desarrollo | Reglas |
|---|---|---|---|
| OpenFactura (Haulmer) | `integraciones/openfactura` con httpx | `dev-api.haulmer.com` y API key de prueba | Clave idempotente por documento; tarea Celery con reintento exponencial; nunca dos folios para la misma clave (CA-13) |
| Webpay Plus (Transbank) | `integraciones/webpay` con transbank-sdk | Ambiente de integración y tarjetas de prueba | `create` → redirección → `commit` en el servidor; el monto y la orden se validan contra la base de datos; no se guardan datos de tarjeta (CA-14, CA-23) |
| Correo | django-anymail o SMTP del proveedor | Consola en desarrollo | Avisos de atraso y propuesta de fecha (HU-28) |
| Almacenamiento | django-storages S3 (DigitalOcean Spaces) | Sistema de archivos local | Etiquetas PDF y exportaciones |

Cada adaptador expone una interfaz (`Protocol`) y una implementación `Falso*` que se activa por configuración. Las pruebas nunca llaman servicios reales.

## 10. Seguridad

- **Autenticación**: allauth con correo, Argon2 y límites de intentos. En desarrollo local y demo, `dueno` y `administracion` confirman un código de seis dígitos enviado por correo tras validar su contraseña (D-51): cinco minutos y tres errores como máximo. La sesión completa se abre después de confirmar el código; las sesiones anteriores sin esa confirmación deben volver a ingresar. Las dos bandejas compartidas están autorizadas solo para pruebas y se configuran fuera del repositorio. Producción conserva TOTP y códigos de recuperación hasta una decisión específica. Operarios y clientes mantienen su flujo actual.
- **Sesiones**: cookies `Secure`, `HttpOnly` y `SameSite=Lax`, más HSTS. La sesión de operario expira a las 12 horas y la del resto a las 8. El dueño puede revocar las sesiones de un usuario o tablet.
- **Cabeceras**: CSP con django-csp (sin `unsafe-inline` y con nonce para las islas), `X-Frame-Options DENY` y `Referrer-Policy`.
- **Permisos**: `rules` por objeto, verificados en vistas, querysets (`for_user()`) y API.
- **Secretos**: variables de entorno (django-environ), nunca en el repositorio. Habrá un `.env.example` sin valores reales.
- **Datos personales**: solo los necesarios (RNF-12). La tablet no guarda clientes ni precios. Habrá una vista para atender solicitudes (HU-59, Should).
- **Verificación**: Bandit, pip-audit y `npm audit` en CI, y OWASP ZAP baseline en preproducción, siguiendo OWASP ASVS 5.0 nivel 1, más el nivel 2 en autenticación, acceso y registro.

## 11. Despliegue y operación

- **Desarrollo**: `docker compose` con PostgreSQL 17, Redis, Django `runserver`, Celery y Vite en modo dev (django-vite con `dev_mode`).
- **Dominio**: `talabarteriachillan.cl`, con certificado de Let's Encrypt que cubre también `www`, el cual redirige al dominio principal. `ALLOWED_HOSTS=talabarteriachillan.cl` y `CSRF_TRUSTED_ORIGINS=https://talabarteriachillan.cl`.
- **Producción**: Droplet de 4 GB y 2 vCPU con Docker Compose (Nginx, Gunicorn, Celery worker, Celery beat y Redis), PostgreSQL 17 gestionado (2 GB) y Spaces para archivos. Los contenedores usan `restart: unless-stopped`.
- **CI** (GitHub Actions): Ruff, ESLint, `tsc --noEmit`, pytest con cobertura (80 % general y 90 % en `motores/` y servicios críticos), Vitest, Bandit, pip-audit, `npm audit` y build del frontend. Playwright corre en cada cierre de incremento.
- **Salud**: `/salud/` propio (base de datos, Redis y cola de Celery), usado por el monitoreo externo.
- **Respaldos**: PITR del servicio gestionado, más un `pg_dump` cifrado semanal a otra ubicación y una restauración de prueba trimestral.

## 12. Qué queda fuera

- Multiempresa: el sistema es solo para Correas del Itata.
- Optimización exacta (OR-Tools) y aprendizaje automático, porque se usan heurísticas explicables (ver `02_ALGORITMOS.md`).
- Aplicación nativa: se usa una PWA.
- Integración con courier (HU-40, Could) y recepción de facturas de proveedores (HU-51, Could), salvo que sobre capacidad.

## HU-82 Evaluación de materiales y abastecimiento

Pantalla interna /compras/disponibilidad/ para dueño y administración; aprobación solo del dueño. Motor puro de reparto/neteo y servicio de compras con fotografías, huella e idempotencia. EvaluacionAbastecimiento conserva el cálculo y AplicacionAbastecimiento liga material, oferta, motivo y orden. Las compras siguen su aprobación, emisión y recepción existentes. Especificación: docs/requisitos/HU82_DISPONIBILIDAD_ABASTECIMIENTO.md.

## HU-83 y HU-84 Históricos y análisis visual

Servicios apps/indicadores/{historicos,analitica}, vistas privadas /analisis/, calidad y CSV. RevisionHistorico conserva evidencia y huella por mes/área; VentanaSinStock registra intervalos declarados. Gráficos Chart.js desde json_script seguro y tablas accesibles. Solo dueño, sin clientes/costos en la PWA. Preparación no equivale a modelo validado. Manual ANALISIS_HISTORICOS.md.

## HU-85 y HU-86 Unificación visual y semántica cromática

Tokens cálidos en frontend/src/comun/tokens.css (--mesa-ceniza #f3efea, --borde #d8cfc2, bronce público #c8963e/#7d5314), cobertura de .estado-pendiente_pago en estilos.css, pestañas y filtros de 44 px en notificaciones.css y analisis.css, series cromáticas de talabartería en frontend/src/analitica/series.ts y neutralidad visual de tareas sin pendientes en templates/paneles/_tarjetas.html.

## HU-87 Motor predictivo

Solo dueño activo, rutas /analisis/motor/ y detalle por id. GET sin escrituras; POST CSRF crea EjecucionPredictiva con clave única, snapshot y auditoría. El servicio reúne los datos y el núcleo no depende de Django. Chart.js existente y tablas accesibles. Contratos y límites en HU87_MOTOR_PREDICTIVO.md.
