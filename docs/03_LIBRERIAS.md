# Librerías y versiones

Versiones consultadas directamente en PyPI y npm el **9 de noviembre de 2026**. Se fijan con un archivo de bloqueo (`uv.lock` y `package-lock.json`). Antes de instalar, el agente debe volver a consultar la versión de parche (`uv add` y `npm install` resuelven la última compatible dentro del rango) y registrar cualquier cambio en `06_DECISIONES.md`.

Criterio: se reutiliza una librería para lo que ya está resuelto (autenticación, PDF, QR, pagos, colas). El código propio se reserva para los motores, la sincronización y las reglas del negocio. Cada dependencia se justifica por un requisito.

## Backend (Python 3.13)

Se usa Python 3.13, que es la versión instalada en el equipo de desarrollo y está soportada por Django 5.2 y todas las librerías de esta lista.

### Producción

| Paquete | Versión | Licencia | Para qué | Requisito |
|---|---|---|---|---|
| Django | `~=5.2.19` (LTS) | BSD-3 | Plataforma web, ORM, plantillas y administración. **No usar 6.x**: 5.2 tiene soporte de seguridad hasta abril de 2028 | Todo |
| djangorestframework | `~=3.18.3` | BSD-3 | API para React y la PWA | RF-02, RF-11, RF-14 |
| drf-spectacular | `~=0.30.0` | BSD-3 | Esquema OpenAPI y tipos para el frontend | Mantenibilidad |
| django-filter | `~=26.2` | BSD-3 | Filtros en listados y API | RF-01, RF-05 |
| psycopg[binary] | `~=3.3.8` | LGPL-3.0 | Conexión a PostgreSQL 17 (pool de psycopg 3) | RF-05 |
| django-allauth[mfa,socialaccount] | `~=65.21.1` | MIT | Contraseña y código por correo en local/demo (D-51, LoginByCodeStage); producción conserva TOTP y recuperación. Límites de intentos; Google solo para clientes (D-48). El extra `socialaccount` agrega oauthlib 4.0.1 y pyjwt[crypto] 2.15.1 | RF-08, RF-19, RNF-09 |
| pillow | `~=13.0` | MIT-CMU | Validar, recodificar sin EXIF y reducir las fotos del catálogo web; ya venía con WeasyPrint y ahora es dependencia directa (D-48) | RF-18 |
| argon2-cffi | `~=25.1.0` | MIT | Hash de contraseñas Argon2 (`PASSWORD_HASHERS`) | RNF-09 |
| rules | `~=3.5` | MIT | Permisos por objeto declarativos, ligeros y sin tablas | RNF-09, CA-09 |
| django-ratelimit | `==4.1.0` | Apache-2.0 | Límite por IP del POST del checkout público, con el caché Redis compartido (D-39) | HU-43, HU-44, seguridad |
| django-csp | `~=4.0` | BSD | Content-Security-Policy con nonce | Seguridad web |
| django-environ | `~=0.14.0` | MIT | Configuración por variables de entorno | Secretos |
| celery[redis] | `~=5.7.0` | BSD-3 | Tareas: OpenFactura, correos, alertas, proyección nocturna y reintentos | RF-11, RF-12, RF-16 |
| redis | `~=8.1.0` | MIT | Cliente de Redis (intermediario de Celery) | — |
| django-celery-beat | `~=2.9.0` | BSD | Tareas programadas editables | RF-12 |
| django-vite | `~=3.2.0` | Apache-2.0 | Inserta los bundles de Vite (islas React y CSS) en las plantillas, con modo dev y HMR | Islas React |
| segno | `~=1.6.6` | BSD-3 | Generación de QR (ISO/IEC 18004) para etiquetas de lote | RF-03 |
| weasyprint | `~=70.0` | BSD-3 | PDF de etiquetas, órdenes y comprobantes (requiere Pango en la imagen Docker) | RF-03, RF-16 |
| openpyxl | `~=3.1.5` | MIT | Exportación contable XLSX y carga inicial desde planillas | HU-13, HU-53 |
| holidays | `~=0.108` | MIT | Feriados de Chile en el calendario de capacidad | RF-02 |
| transbank-sdk | `~=6.1.0` | BSD-3 | Webpay Plus: create, commit, status y refund. Su dependencia marshmallow se fuerza a 3.26.2 por seguridad (D-35) | RF-16 |
| httpx | `~=0.28.1` | BSD-3 | Cliente HTTP del adaptador OpenFactura (tiempos límite y reintentos controlados) | RF-16 |
| django-storages[s3] y boto3 | `~=1.14.6`, última | BSD-3, Apache-2.0 | Archivos en DigitalOcean Spaces | Infraestructura |
| django-anymail | `~=15.2` | BSD-3 | Envío de correo transaccional mediante el proveedor elegido | HU-28 |
| gunicorn | `~=26.2.0` | MIT | Servidor WSGI en producción | Infraestructura |
| sentry-sdk | `~=2.74.0` | MIT | **Opcional**: errores de producción. Activar solo si el dueño lo aprueba (envía datos a un tercero) | Operación |

### Desarrollo y pruebas

| Paquete | Versión | Para qué |
|---|---|---|
| uv | `0.13.x` | Gestor de entorno, dependencias y bloqueo |
| pytest, pytest-django, pytest-cov | `~=9.2`, `~=4.14`, `~=7.1` | Pruebas unitarias e integrales con cobertura (RNF-13) |
| hypothesis | `~=6.170` | Pruebas de propiedades de stock, capacidad, corte, estados e idempotencia |
| factory-boy | `~=3.3.3` | Datos de prueba |
| time-machine | `~=3.6` | Congelar fechas (secado a las 14:00, peaks y feriados) |
| respx | `~=0.23.1` | Simular la API de OpenFactura con httpx |
| pytest-playwright | `~=0.10.0` | Pruebas funcionales y de desconexión (RNF-05) |
| locust | `~=2.47` | Carga y estrés (RNF-02 y RNF-03) |
| ruff | `~=0.17` | Lint y formato (PEP 8) |
| mypy y django-stubs | `~=2.4`, `~=6.1` | Tipos en motores y servicios |
| bandit, pip-audit | `~=1.9`, `~=2.10` | Seguridad del código y dependencias |
| django-debug-toolbar | `~=8.0` | Depuración y consultas en desarrollo |
| pre-commit | `~=4.7` | Ganchos de ruff, eslint y formato |

## Frontend (Node 22 LTS o superior; el equipo tiene Node 26)

| Paquete | Versión | Licencia | Para qué |
|---|---|---|---|
| react, react-dom | `^19.3.1` | MIT | Islas (evaluador, simulador y Gantt) y PWA |
| typescript | **`~6.0.3`** | Apache-2.0 | Tipos. **Se fija la 6.0** porque typescript-eslint 8.72 exige `<6.1.0` (ver decisión D-03) |
| vite | `^8.3.7` | MIT | Build multientrada y servidor dev |
| @vitejs/plugin-react | `^6.3.0` | MIT | JSX y Fast Refresh (requiere Vite 8) |
| vite-plugin-pwa | `^2.0.0` | MIT | Manifiesto y Service Worker con Workbox (compatible con Vite 8) |
| workbox-window | `^7.4.1` | MIT | Registro y actualización del Service Worker |
| dexie, dexie-react-hooks | `^4.4.7`, `^4.4.0` | Apache-2.0 | IndexedDB: lotes asignados, cola y sesión |
| @tanstack/react-query | `^5.107.1` | MIT | Caché y estado de servidor en las islas |
| react-router | `^8.5.1` | MIT | Navegación interna de la PWA (escanear, lote, pendientes) |
| zod | `^4.6.7` | MIT | Validar respuestas de la API y registros de la cola |
| barcode-detector | `^3.2.3` | MIT | Lectura de QR con cámara mediante la API estándar `BarcodeDetector` (nativa en Chrome Android, con relleno WebAssembly). **Reemplaza a html5-qrcode** (ver D-04) |
| frappe-gantt | `^1.2.2` | MIT | Gantt de programación (HU-30, Should) |
| chart.js | `^4.6.1` | MIT | Gráficos de indicadores y proyección en plantillas |
| tailwindcss, @tailwindcss/vite | `^4.3.5` | MIT | Estilos compartidos entre plantillas e islas |
| date-fns | `^4.4.0` | MIT | Fechas en la interfaz (locale `es`) |

Desarrollo: `vitest ^5.1.0`, `@testing-library/react ^16.3.3`, `@testing-library/user-event ^14.6.8`, `jsdom ^31.0.0`, `fake-indexeddb ^6.2.8` (cola Dexie en pruebas), `msw ^3.0.4` (simular la API), `eslint ^10.14.0`, `typescript-eslint ^8.72.1`, `eslint-plugin-react-hooks ^7.1.1`, `prettier ^3.9.10`, `@types/react ^19.3.0` y `@types/react-dom ^19.3.0`.

## Servicios e infraestructura

| Elemento | Versión o plan | Nota |
|---|---|---|
| PostgreSQL | 17, gestionado en DigitalOcean (2 GB) | PITR 7 días; TLS con verificación; red privada |
| Redis | 7 u 8 (imagen oficial) | Solo cola de Celery; sin persistencia de datos oficiales |
| Nginx | estable (imagen oficial) | TLS, archivos estáticos y proxy a Gunicorn |
| Docker y Compose | estable | Mismo ambiente en desarrollo y producción |
| OpenFactura | Plan pyme, $360.000 + IVA al año; API de desarrollo `dev-api.haulmer.com` | Firma electrónica $11.790 al año |
| Webpay Plus | Ambiente de integración de Transbank | Validación de Transbank obligatoria antes de producción |

## Evaluadas y no incluidas

| Opción | Motivo |
|---|---|
| html5-qrcode | Último lanzamiento en npm en abril de 2023; se prefiere la API estándar con `barcode-detector`, mantenida en 2026 |
| TypeScript 7.0 | No compatible con typescript-eslint 8.72 (exige `<6.1`). Se actualizará cuando lo sea |
| Django 6.1 | Mayor novedad, pero menor soporte; 5.2 LTS da estabilidad hasta 2028 |
| django-guardian | Guarda permisos por objeto en tablas; aquí las reglas se derivan de relaciones (cliente del pedido), y `rules` es más simple |
| django-simple-history o django-auditlog | La bitácora es una entidad del modelo (`Bitacora`) con motivo y referencia de negocio, no una auditoría genérica de campos |
| django-health-check | Su versión actual exige Python 3.14; el endpoint `/salud/` propio es breve |
| whitenoise | Nginx sirve los archivos estáticos |
| django-htmx | No está en el diseño aprobado; las interacciones complejas ya van en islas React |
| OR-Tools y scikit-learn | Ver `02_ALGORITMOS.md`: se usan heurísticas explicables |
| qrcode | segno no tiene dependencias y genera SVG y PNG |

## Documentación de referencia

- Django 5.2: https://docs.djangoproject.com/en/5.2/
- DRF: https://www.django-rest-framework.org/
- django-allauth MFA: https://docs.allauth.org/en/latest/mfa/introduction.html
- rules: https://github.com/dfunckt/django-rules
- django-vite: https://github.com/MrBin99/django-vite
- Celery: https://docs.celeryq.dev/en/stable/getting-started/introduction.html
- segno: https://segno.readthedocs.io/
- WeasyPrint: https://doc.courtbouillon.org/weasyprint/stable/
- transbank-sdk y Webpay Plus: https://www.transbankdevelopers.cl/documentacion/webpay-plus
- Inicio con Transbank (integración y validación): https://www.transbankdevelopers.cl/documentacion/como_empezar
- API OpenFactura: https://docsapi-openfactura.haulmer.com/view/metadata/RztfvrGa
- vite-plugin-pwa: https://vite-pwa-org.netlify.app/
- Dexie: https://dexie.org/docs/
- barcode-detector: https://github.com/Sec-ant/barcode-detector
- Vitest: https://vitest.dev/guide/
- Playwright para Python: https://playwright.dev/python/docs/intro
- Hypothesis: https://hypothesis.readthedocs.io/en/latest/
- Locust: https://docs.locust.io/en/stable/what-is-locust.html
- DigitalOcean PostgreSQL (conexión con verificación): https://docs.digitalocean.com/products/databases/postgresql/how-to/connect/
- Docker (reinicio automático): https://docs.docker.com/engine/containers/start-containers-automatically/
- OWASP ASVS 5.0: https://owasp.org/www-project-application-security-verification-standard/


## HU87 — selección acotada del primer motor predictivo

Sin dependencias nuevas. Python/Decimal y Chart.js existentes; fórmulas y pruebas propias con fundamento y comparación en D59 y MOTOR_PREDICTIVO_HU87.md. Statsmodels/StatsForecast y CP-SAT no se instalan por esta entrega.
