# Revisión de código y bitácora · 10-11-2026

> Estado actualizado 11-11-2026: los bloqueos técnicos de I6 identificados abajo tienen corrección y pruebas locales. Continúa pendiente la validación real de correo, almacenamiento/servidor y condiciones externas. Consultar la última sección y [la guía de despliegue I6](DESPLIEGUE_I6.md). Las secciones anteriores se conservan como historial.


**Con bloqueadores para producción.** La aplicación es apta para una demostración local con servicios simulados. Se revisó el árbol actual de Correas del Itata. El directorio no expone metadatos Git para identificar rama, commit ni cambios frente a una versión base. La revisión no incluyó datos operativos ni endpoints comerciales.

## Estado y trazabilidad

| Alcance | Evidencia en el árbol | Estado |
| --- | --- | --- |
| I1 · pedidos, portal, precios, usuarios | apps de ventas, portal, catálogo y cuentas, pruebas HTTP y de permisos | Verificado en pruebas |
| I2 · inventario, compras, proyección | reservas, movimientos, conteos, reorden y recepciones | Verificado en pruebas, saldo de conciliación por revisar |
| I3 · planificación y simulación | motor de promesa, evaluación y simulador, isla React de evaluación | Verificado en pruebas. El simulador y Gantt usan plantillas Django |
| I4 · producción, despachos, sincronización | QR, lotes, consumo de reservas y cola PWA | Verificado en navegador de escritorio, tablet Android pendiente |
| I5 · tienda, pagos, DTE y comparación | checkout, conciliación, cola documental y comparación anual | Verificado con simulación. Integraciones comerciales pendientes |
| Historias posteriores | vistas y pruebas de compras, cobranza, indicadores y postventa | Verificación local. SMTP y adaptador externo de courier pendientes |
| RNF operativos | Docker, Nginx, Celery y endpoint de salud | Sin ensayo documentado de restauración o despliegue objetivo en esta revisión |

La última entrada de la bitácora aún marca tres decisiones que el código actual ya aborda. La conciliación por cantidades y el disponible ajustado están en las migraciones de Inventario 0008/0009 y en sus pruebas. El cierre manual de Webpay se implementó en Tienda 0003 y conserva motivo, autor y fecha. El Gantt y el simulador siguen en plantillas. La isla React del evaluador ya está implementada y tiene pruebas.

## Hallazgos

1. **REV-01 · Alta · Correo de consola como valor por defecto en producción.** [base.py](../backend/config/settings/base.py#L251) usa el backend de consola si falta `CORREO_BACKEND` y [prod.py](../backend/config/settings/prod.py) hereda ese valor. Una instalación incompleta puede registrar un aviso como enviado y escribir el contenido del mensaje en los logs. Los correos de recuperación pueden contener enlaces de acceso. Exigir un backend de envío válido al arrancar producción y probar recuperación y avisos con un destinatario de prueba.
2. **REV-02 · Alta · El disponible sube por dos vías al cubrir material ya cortado.** La recepción o ajuste aumenta el físico. Al aplicar `cubierta`, [reservas.py](../backend/apps/inventario/reservas.py#L216) disminuye a la vez la deuda que resta [disponible.py](../backend/apps/inventario/disponible.py#L48), sin consumir físicamente esa porción de la entrada. Con físico libre 0 y deuda 3, recibir 1 cambia el disponible firmado de −3 a −1. La prueba de ajuste [test_conciliacion_parcial.py](../backend/tests/inventario/test_conciliacion_parcial.py) acepta la doble variación. Si la entrada amortiza consumo anterior, el saldo esperado es −2. Acordar la contrapartida y verificar que una entrada contabilizada una vez solo mejore el disponible por la cantidad aportada.
3. **REV-03 · Alta · Emisión comercial incompleta.** [openfactura.py](../backend/apps/facturacion/openfactura.py#L14) limita la emisión externa al ambiente de desarrollo. Quedan la aceptación con folios de prueba, la configuración del ambiente comercial y la definición tributaria de comprobantes Webpay. El Nginx de producción conserva un [dominio y rutas de certificado de ejemplo](../infra/nginx/default.conf#L2).
4. **REV-04 · Media · Avisos transitivos de frontend.** `npm audit` informó 2 bajas y 12 moderadas en el árbol de build y lint, con avisos en deepmerge, glob y minimatch. La propuesta automática implica cambios mayores o retrocesos en las herramientas. Evaluar versiones compatibles y probar el build y la PWA antes de cambiar el lockfile. [deepmerge](https://github.com/advisories/GHSA-gcqx-w48m-w2h4) · [glob](https://github.com/advisories/GHSA-3g3m-2fjr-6pw4) · [minimatch](https://github.com/advisories/GHSA-g3hv-75wg-m249)

## Comprobaciones actuales

- PostgreSQL local con base desechable de revisión y settings de prueba. `pytest -q --cov --cov-report=` aprobó 679 pruebas, incluidas las de concurrencia. Las 7 de navegador se ejecutaron por separado. Cobertura 92,67 %.
- Backend con settings herméticos y SQLite en memoria. `pytest -q --cov --cov-report=` aprobó 665 pruebas, omitió 14 por bloqueo de filas y dejó 7 de navegador para ejecución separada. Cobertura 92,58 %.
- Edge y Playwright con SQLite en memoria. 7 de 7 aprobadas.
- Frontend instalado. ESLint, TypeScript y Vitest pasaron. Vitest ejecutó 16 pruebas.
- Ruff, mypy, Bandit para severidad media o alta y comprobación de migraciones sin cambios pasaron.
- `check --deploy --fail-level WARNING` pasó con settings de producción importados sin leer el archivo de entorno y valores sintéticos de secreto, host, Redis y SQLite. Django silenció dos comprobaciones configuradas. Esta ejecución no valida conectividad ni entrega de correo.
- `pip-audit --local` contra PyPI pasó sin avisos conocidos en el entorno Python evaluado. `npm audit --audit-level=high` no informó severidades altas o críticas y sí informó las 14 anteriores.
- El [inventario](INVENTARIO_DEPENDENCIAS.md) separa aplicación, build y verificación. Django 5.2.19 coincide con el parche LTS publicado para la rama. La compatibilidad de otras actualizaciones y un nuevo build de producción quedan sin comprobar. [Ramas soportadas de Django](https://www.djangoproject.com/download/)

## Revisión de seguridad y preparación

Se usaron las categorías de [OWASP Top 10:2025](https://top10.owasp.org/2025/) y la referencia general de [ASVS 5.0.0](https://asvs.owasp.org/downloads/). El alcance no fue una verificación control por control de ASVS.

| Categoría | Alcance comprobado |
| --- | --- |
| A01 · Control de acceso | Parcial. Roles y consultas por objeto con pruebas permitidas y denegadas |
| A02 · Configuración | Parcial. Settings y proxy revisados estáticamente. REV-01 y REV-03 |
| A03 · Cadena de suministro | Revisada para los entornos instalados y el lockfile npm. REV-04 |
| A04 · Criptografía | Parcial. Configuración TLS, cookies y HMAC. Certificados reales pendientes |
| A05 · Inyección | Parcial. Formularios, ORM, plantillas y Bandit. Sin análisis dinámico de ataques |
| A06 · Diseño | Parcial. Idempotencia, reservas, límites de checkout y conciliación. REV-02 |
| A07 · Autenticación | Parcial. Roles, MFA y sesiones en pruebas. Correo externo pendiente |
| A08 · Integridad | Parcial. Lockfiles, firma de courier y migraciones en pruebas. Artefacto de despliegue sin identificar por commit |
| A09 · Registros y alertas | Parcial. Bitácora y cola de revisión verificadas. Alertas de operación y acceso a logs pendientes |
| A10 · Excepciones | Parcial. Reintentos simulados y ruta de salud. Ensayo de caída y restauración pendiente |

Antes de operar, cerrar REV-01 y REV-02 y ensayar un despliegue identificado con TLS, restauración, correo externo y los ambientes de integración de Webpay, OpenFactura y courier. Verificar instalación, QR y reenvío sin conexión en Android real.


## 2026-11-11 — Revisión acotada de preparación del despliegue I6

**Conclusión: CON BLOQUEADORES y evidencia insuficiente del entorno desplegado.** No se recomienda publicar la copia local tal como se revisó. No se modificó código funcional ni se desplegó.

### Alcance y estado evaluado

Revisión del código local de I6, plantillas, entradas de Vite, migraciones y configuración de producción documentada. El destino descrito en la bitácora es un servidor compartido con systemd y túnel Cloudflare; `infra/compose.prod.yml` es una alternativa, no evidencia del entorno real. No se leyó el `.env` ni se contactó al servidor ni al sitio publicado.

No hay repositorio Git inicializado en esta carpeta, por lo que no existe commit/diff con el que identificar la versión. Se observaron cambios posteriores a la ejecución de las 1.025 pruebas: layout compartido, paneles separados y redirecciones por rol. La evidencia anterior no acredita estas modificaciones. Huellas de los archivos revisados:

| Archivo | SHA-256 |
|---|---|
| `backend/templates/base.html` | `0ff521a06113522e7c7a8640d830209c1e17c75b86e7d3598dc447a15ea415c6` |
| `backend/templates/sitio/portada.html` | `8165e263ee74cbd06131bec44280fc350b796f87b737d18a8ccf9b5ae4f0402f` |
| `backend/apps/cuentas/views.py` | `cc7a05b9a4c8a5a09846d3d9104340a3c153d3ffc3250207f97f98440a8a3b60` |
| `backend/config/settings/prod.py` | `ca07bd4c7ece411fb9ba1e3594982ab06740458a0283e526392a94791b395350` |
| `backend/config/settings/base.py` | `da6aa2e3309033d38190da88df948f5a084fbef8494bb9c3ea1b7ca187da5c04` |
| `frontend/vite.config.ts` | `efd14e957b6984bc917c3f4e81df2e4d5ea89692282b79014819187346f07722` |
| `infra/nginx/produccion-tunel-cloudflare.conf` | `6b71ad9888f09877cf2259d007e6660ac272f982c54ab1edfd3419f87e07f693` |

### Hallazgos confirmados

| ID | Prioridad | Evidencia, impacto y condición de cierre |
|---|---|---|
| I6-DEP-01 | Bloqueador funcional | Las seis páginas públicas heredan `sitio/base_publica.html`, inexistente en la copia revisada. `TemplateDoesNotExist` en portada, catálogo, Nosotros, contacto y legales. Completar la integración del layout y pasar los recorridos públicos anónimos. |
| I6-DEP-02 | Bloqueador funcional | `backend/templates/base.html` pide `src/publico/main.ts`; no existe el archivo ni la entrada de Vite ni la clave en el manifest actual. Con dev_mode=False se reproduce `DjangoViteAssetNotFoundError`. Completar la entrada, reconstruir y verificar todas las pantallas que heredan base en modo producción. |
| I6-DEP-03 | Bloqueador para medios | Sin Spaces, Django no sirve `/media/` con DEBUG=False y las dos configuraciones Nginx carecen de esa ruta. Con Spaces, prod.py selecciona el backend pero no traslada bucket/endpoint a settings u OPTIONS: prueba sintética devuelve ambos `None`. Además CSP solo admite imágenes del mismo origen y media-src hereda default-src self. Elegir almacenamiento persistente local o Spaces; configurar el servicio y probar carga/lectura de foto, miniatura y video con CSP real. En Compose tampoco hay volumen de media local. |
| I6-DEP-04 | Bloqueador del registro público por correo | Solo se lee `CORREO_BACKEND`; no se leen host, puerto, TLS ni credenciales SMTP ni configuración de Anymail. Al inyectar EMAIL_HOST/PORT/USE_TLS sintéticos se mantienen localhost:25 y TLS False. El registro exige verificación de correo. Configurar el proveedor escogido y verificar entrega, recuperación y avisos con cuenta de prueba; no basta seleccionar el backend. Una instalación externa podría tener otro ajuste no presente en esta copia, no comprobado. |
| I6-DEP-05 | Media; bloquea videos dentro del límite anunciado | Nginx limita a 10m y la aplicación acepta videos de hasta 20 MiB más multipart. Alinear los límites en aplicación, Nginx y proxy y probar tamaños permitidos/rechazados; las fotos de 5 MiB caben individualmente, varios archivos pueden exceder el cuerpo total. |
| I6-DEP-06 | Evidencia de integración insuficiente | 13 fallos / 11 aprobadas en 24 pruebas focalizadas actuales. Ocho fallos del sitio reproducen el layout faltante; en paneles también hay expectativas anteriores a las nuevas redirecciones y títulos. Revisar esas expectativas contra HU-75 a HU-77, sin considerar toda redirección un defecto, y repetir regresión completa y navegador sobre la versión estabilizada. |

### Comprobaciones de esta revisión

- Settings de producción importados con valores sintéticos, `.env` bloqueado mediante mock y SQLite en memoria. Sin conexión a Redis, SMTP, almacenamiento ni APIs. `check --deploy --fail-level WARNING`: sin hallazgos, dos comprobaciones silenciadas. Esto no detecta los bloqueadores funcionales anteriores.
- Backend SMTP y almacenamiento inspeccionados con variables sintéticas; resultados descritos en I6-DEP-03 y 04.
- Pruebas: `pytest tests/sitio/test_paginas_publicas.py tests/cuentas/test_paneles.py -q --basetemp=.pytest-revision-despliegue --tb=short`, con settings de test, SQLite memoria, Redis vacío y proveedores falsos: **13 fallos, 11 aprobadas**, salida 1.
- `makemigrations --check --dry-run` en entorno aislado: sin cambios de modelo pendientes. Grafo cargado: 135 migraciones, incluidas dependencias de terceros. No acredita cuáles están aplicadas en producción.
- Carga de la entrada Vite en modo compilado: reproduce la excepción de I6-DEP-02 sin peticiones externas.
- Se reutilizan las verificaciones de negocio y herramientas previas como antecedente, no como aprobación de la interfaz actual. No se repitió una auditoría completa de vulnerabilidades ni cobertura. El [inventario existente](INVENTARIO_DEPENDENCIAS.md) requiere actualización para I6, especialmente Pillow y las dependencias de Google/allauth; no se afirma que estén libres de avisos actuales.

### Qué debe incluir el despliegue después de corregir

1. Identificar y respaldar la versión saliente, base y media; definir restauración y reversión. No usar reversión destructiva de migraciones como sustituto del respaldo.
2. Preparar artefacto completo, dependencias sincronizadas con lockfiles y frontend reconstruido. Identificar la versión por commit o manifiesto de archivos con hashes.
3. Revisar el plan real de migraciones en el servidor con credenciales del rol migrador. I6 incorpora `catalogo.0007_colores_editables`, `catalogo.0008_catalogo_web`, `cuentas.0005_cuentas_de_clientes`, `sitio.0001_configuracion_sitio`, `tienda.0005_encargotienda_usuario` y `ventas.0010_cliente_telefono`, además de socialaccount. Aplicar las dependencias que indique el grafo real. `catalogo.0008` publica productos existentes solo si cumplen las reglas a la fecha; revisar el catálogo resultante.
4. Configurar correo, medios persistentes, límites de subida y, si se habilita, Google OAuth con retorno `/cuentas/google/login/callback/`. Google puede permanecer oculto si no hay credenciales, dejando explícito que HU-69 no está completa por ese canal.
5. Confirmar datos de contacto y contenido real. La configuración inicial y catálogo demo están marcados como prueba; revisar textos legales y derechos de fotos/video antes de uso público. No cargar automáticamente la demo en producción.
6. Ejecutar collectstatic y reiniciar web/worker/beat para cargar el nuevo manifest y código. Validar Nginx antes de recargarlo y conservar las rutas del servidor compartido; no sustituirlas automáticamente por las de Compose.
7. Probar salud, portada, catálogo, fotos/video, registro/verificación/ingreso, aprobación mayorista, carro conservado, checkout autenticado, paneles por rol y PWA. Completar PostgreSQL, PDF y tablet física donde corresponda.

### Trazabilidad y límites de seguridad

RF-18: implementación parcial, bloqueada por layout/Vite/medios. RF-19: pruebas anteriores de cuentas disponibles, configuración de correo y OAuth real pendiente. RF-20: consultas implementadas, interfaz modificada y regresión actual pendiente. RNF operativos: falta ensayo de despliegue/restauración de esta versión.

No se reabre aquí la auditoría global OWASP/ASVS anterior: A01/A06/A07 parcialmente revisadas por pruebas focalizadas; A02/A08/A10 parcialmente revisadas por settings, assets y migraciones; A03 pendiente de nueva auditoría; A04/A05/A09 no comprobadas de nuevo. No se afirma cumplimiento ASVS control por control. También permanecen por verificar en el servidor los respaldos externos, restauración, alertas y roles de base descritos como pendientes en la bitácora.

**Siguiente paso:** corregir I6-DEP-01 a 05 y estabilizar la interfaz; luego repetir validación local y preproducción sobre una versión identificada. Esta revisión no autoriza ni ejecuta el despliegue.


## 2026-11-11 — Contraste con Informe 2 y construcción local posterior a la revisión

El usuario autorizó construir localmente lo pendiente y dejar al final las decisiones que requieren su confirmación. Esta fase es implementación autorizada, separada de la revisión anterior. No se modificó producción ni el informe Word.

### Contraste documental

La fuente textual `docs/fuentes/informe2_desarrollo.md` §4.2.4 y `docs/requisitos/historias.md` coinciden en las veinte historias HU-60 a HU-79: mismos IDs, historias y criterios. La suma es 63 puntos (Must 53, Should 8, Could 2). Las cifras y los bloqueos de las entradas anteriores de la bitácora describían versiones previas; no se deben presentar como el resultado del código actual.

Se detectó una ambigüedad interna del informe: la sección de seguridad limita MFA al dueño y administración; §4.2.4 habla de trabajadores con segundo factor. El código conserva la primera regla. Se registró la decisión pendiente sin cambiar la política del operario ni la redacción del informe sin confirmación.

### Estado posterior de los hallazgos de I6

| Hallazgo | Estado comprobado localmente |
|---|---|
| I6-DEP-01 | Resuelto en la integración actual: las páginas públicas heredan `base.html`; no dependen del antiguo `sitio/base_publica.html`. Pruebas HTTP y navegador pasan. |
| I6-DEP-02 | Resuelto: existen `src/publico/main.ts`, sus módulos y entrada Vite; build genera la clave en manifest. Se verifica con navegación sobre el build. |
| I6-DEP-03 | Implementación resuelta: MEDIA_ROOT configurable y coherente con alias Nginx; volumen persistente compartido web/Nginx en Compose. Spaces recibe bucket, endpoint HTTPS, región y credenciales en OPTIONS; URL path-style y CSP para ese origen. Prueba sintética valida URL y opciones sin contactar almacenamiento. Ruta, permisos y acceso reales siguen pendientes. |
| I6-DEP-04 | Implementación resuelta: SMTP lee host/puerto/credenciales/TLS/SSL/timeout. Producción rechaza backends que imprimen o descartan mensajes. Pruebas sintéticas verifican la configuración; proveedor, remitente y entrega real quedan pendientes del usuario. |
| I6-DEP-05 | Resuelto en configuración: límite de 32 MiB en `/sitio/configurar/`, suficiente para un MP4 de 20 MiB, dos imágenes de 5 MiB y multipart. Resto del sitio conserva 10 MiB. Compose válido; Nginx y proxy externos no ejecutados en esta revisión. |
| I6-DEP-06 | Regresión local actualizada: suite backend, frontend y recorridos de navegador comprobados. Se actualizaron títulos y apertura del menú móvil en E2E. Las pruebas de navegador usan build compilado y el catálogo de la compra móvil cumple HU-62; no se debilitaron las reglas de publicación para satisfacer la prueba. |

### Evidencia final

- Backend completo con SQLite en memoria, correo en memoria y proveedores falsos: **1.075 aprobadas, 26 omitidas y 12 E2E excluidas**, salida 0. Cobertura **93,67 %**, JSON en `backend/evidencia/i6/cobertura.json`.
- Cobertura por líneas: motores 96,07 %; inventario/services 93,17 %, reservas 96,51 %, movimientos 96,83 %; planificación/services 97,22 %, evaluación 93,33 %; sincronización 100 %. Estos resultados corresponden a las pruebas locales, no sustituyen PostgreSQL ni tablet.
- Cuatro pruebas nuevas de entorno productivo en subprocess sin `.env` ni llamadas externas: SMTP y medios locales, rechazo de consola, Spaces/URL/CSP y rechazo de HTTP. Dos pruebas antiguas que importaban prod ahora seleccionan explícitamente SMTP sintético para comprobar cookies e IP sin el backend de consola.
- Ruff (apps/config/tests) y mypy (196 archivos, desde backend): pasan. Bandit de severidad alta: sin hallazgos; aviso informativo de una exclusión B703 preexistente. `makemigrations --check --dry-run`: sin cambios.
- Frontend actual: build, TypeScript y ESLint pasan; **42 pruebas Vitest** aprobadas.
- Edge: **12 recorridos comprobados**, incluidos cinco de sitio público/paneles, compra/pago simulado, documentos/comparación, planificación/simulación, inventario, taller y 50 cortes de conexión sin duplicados. La primera regresión dio 9 aprobadas y 3 fallos de pruebas desactualizadas; se corrigieron preparación del catálogo y navegación y se repitieron los tres casos: todos pasan. No se afirma una nueva ejecución monolítica de los doce tras esos cambios de pruebas.
- Capturas actuales revisadas: `backend/evidencia/i6/catalogo-publico-390.png`, `catalogo-publico-1280.png`, y paneles por rol. Sin desbordamiento horizontal en las medidas comprobadas.
- `docker compose --env-file .env.example -f infra/compose.prod.yml config --no-env-resolution --no-interpolate --quiet`: salida 0, sin leer `.env.prod`.
- `check --deploy --fail-level WARNING` con configuración productiva sintética y `.env` bloqueado: pasa (dos comprobaciones silenciadas). Sin conexión a servicios ni envío de mensajes.

### Límites y pendiente final para el usuario

La construcción local de las correcciones técnicas revisadas está finalizada. La operación real sigue con **evidencia insuficiente** hasta configurar proveedor/remitente de correo y probar entrega, aportar OAuth si se desea Google, confirmar contacto/contenido/derechos de medios y política MFA del operario, validar Android físico y preparar/verificar el servidor (PostgreSQL/PDF, rutas, permisos, respaldos/restauración y migraciones aplicadas). No se repitió auditoría de vulnerabilidades de dependencias en esta fase; el inventario distingue esa limitación.

La guía `docs/DESPLIEGUE_I6.md` deja una secuencia concreta de respaldo, configuración, migración, estáticos, reinicio, verificación y reversión. No se ha desplegado, hecho commit ni aprobado producción. No se instalaron dependencias nuevas ni se alteraron datos reales.
