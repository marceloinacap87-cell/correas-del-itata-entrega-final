# Inventario de dependencias

10-11-2026. Entorno local de revisión, Python 3.13.15 y Node 26.12.1.

Las versiones transitivas resueltas están en [uv.lock](../backend/uv.lock) y [package-lock.json](../frontend/package-lock.json). Los resultados de auditoría y decisiones se registran en [la revisión](VALIDACION_PREPRODUCCION.md).

| Paquete | Ámbito | Declarada | Instalada | Última estable / candidata |
| --- | --- | --- | --- | --- |
| pillow | Python aplicación, I6 | `pillow~=13.0` | 13.0.0 (11-11-2026) | no consultada en esta ejecución; auditoría de avisos no repetida |
| django | Python aplicación | `django~=5.2.19` | 5.2.19 | [5.2.19 LTS](https://www.djangoproject.com/download/) en la rama del proyecto |
| djangorestframework | Python aplicación | `djangorestframework~=3.18.3` | 3.18.3 | no consultada |
| drf-spectacular | Python aplicación | `drf-spectacular~=0.30.0` | 0.30.0 | no consultada |
| django-filter | Python aplicación | `django-filter~=26.2` | 26.2 | no consultada |
| psycopg | Python aplicación | `psycopg[binary,pool]~=3.3.8` | 3.3.8 | no consultada |
| django-allauth | Python aplicación | `django-allauth[mfa,socialaccount]~=65.21.1` | 65.21.1 | no consultada |
| argon2-cffi | Python aplicación | `argon2-cffi~=25.1.0` | 25.1.0 | no consultada |
| rules | Python aplicación | `rules~=3.5` | 3.5 | no consultada |
| django-csp | Python aplicación | `django-csp~=4.0` | 4.0 | no consultada |
| django-environ | Python aplicación | `django-environ~=0.14.0` | 0.14.0 | no consultada |
| celery | Python aplicación | `celery[redis]~=5.7.0` | 5.7.0 | no consultada |
| redis | Python aplicación | `redis~=8.1.0` | 8.1.0 | no consultada |
| django-celery-beat | Python aplicación | `django-celery-beat~=2.9.0` | 2.9.0 | no consultada |
| django-vite | Python aplicación | `django-vite~=3.2.0` | 3.2.0 | no consultada |
| segno | Python aplicación | `segno~=1.6.6` | 1.6.6 | no consultada |
| weasyprint | Python aplicación | `weasyprint~=70.0` | 70.0 | no consultada |
| openpyxl | Python aplicación | `openpyxl~=3.1.5` | 3.1.5 | no consultada |
| holidays | Python aplicación | `holidays~=0.108` | 0.108 | no consultada |
| transbank-sdk | Python aplicación | `transbank-sdk~=6.1.0` | 6.1.0 | no consultada |
| httpx | Python aplicación | `httpx~=0.28.1` | 0.28.1 | no consultada |
| django-storages | Python aplicación | `django-storages[s3]~=1.14.6` | 1.14.6 | no consultada |
| django-anymail | Python aplicación | `django-anymail~=15.2` | 15.2 | no consultada |
| gunicorn | Python aplicación | `gunicorn~=26.2.0` | 26.2.0 | no consultada |
| django-ratelimit | Python aplicación | `django-ratelimit==4.1.0` | 4.1.0 | no consultada |
| pytest | Python verificación | `pytest~=9.2` | 9.2.0 | no consultada |
| pytest-django | Python verificación | `pytest-django~=4.14` | 4.14.0 | no consultada |
| pytest-cov | Python verificación | `pytest-cov~=7.1` | 7.1.0 | no consultada |
| hypothesis | Python verificación | `hypothesis~=6.170` | 6.170.15 | no consultada |
| factory-boy | Python verificación | `factory-boy~=3.3.3` | 3.3.3 | no consultada |
| time-machine | Python verificación | `time-machine~=3.6` | 3.6.0 | no consultada |
| respx | Python verificación | `respx~=0.23.1` | 0.23.1 | no consultada |
| pytest-playwright | Python verificación | `pytest-playwright~=0.10.0` | 0.10.0 | no consultada |
| locust | Python verificación | `locust~=2.47` | 2.47.0 | no consultada |
| ruff | Python verificación | `ruff~=0.17` | 0.17.4 | no consultada |
| mypy | Python verificación | `mypy~=2.4` | 2.4.1 | no consultada |
| django-stubs | Python verificación | `django-stubs~=6.1` | 6.1.2 | no consultada |
| bandit | Python verificación | `bandit~=1.9` | 1.9.4 | no consultada |
| pip-audit | Python verificación | `pip-audit~=2.10` | 2.10.1 | no consultada |
| django-debug-toolbar | Python verificación | `django-debug-toolbar~=8.0` | 8.0.0 | no consultada |
| pre-commit | Python verificación | `pre-commit~=4.7` | 4.7.0 | no consultada |
| marshmallow | Python override | `marshmallow==3.26.2` | 3.26.2 | no consultada |
| react | Frontend aplicación | `^19.3.1` | 19.3.1 | no consultada |
| react-dom | Frontend aplicación | `^19.3.1` | 19.3.1 | no consultada |
| react-router | Frontend aplicación | `^8.5.1` | 8.5.1 | no consultada |
| @tanstack/react-query | Frontend aplicación | `^5.107.1` | 5.107.1 | no consultada |
| dexie | Frontend aplicación | `^4.4.7` | 4.4.7 | no consultada |
| dexie-react-hooks | Frontend aplicación | `^4.4.0` | 4.4.0 | no consultada |
| zod | Frontend aplicación | `^4.6.7` | 4.6.7 | no consultada |
| barcode-detector | Frontend aplicación | `^3.2.3` | 3.2.3 | no consultada |
| workbox-window | Frontend aplicación | `^7.4.1` | 7.4.1 | no consultada |
| frappe-gantt | Frontend aplicación | `^1.2.2` | 1.2.2 | no consultada |
| chart.js | Frontend aplicación | `^4.6.1` | 4.6.1 | no consultada |
| date-fns | Frontend aplicación | `^4.4.0` | 4.4.0 | no consultada |
| typescript | Frontend build y pruebas | `~6.0.3` | 6.0.3 | no consultada |
| vite | Frontend build y pruebas | `^8.3.7` | 8.3.7 | no consultada |
| @vitejs/plugin-react | Frontend build y pruebas | `^6.3.0` | 6.3.0 | no consultada |
| vite-plugin-pwa | Frontend build y pruebas | `^2.0.0` | 2.0.0 | no consultada |
| tailwindcss | Frontend build y pruebas | `^4.3.5` | 4.3.5 | no consultada |
| @tailwindcss/vite | Frontend build y pruebas | `^4.3.5` | 4.3.5 | no consultada |
| vitest | Frontend build y pruebas | `^5.1.0` | 5.1.0 | no consultada |
| @testing-library/react | Frontend build y pruebas | `^16.3.3` | 16.3.3 | no consultada |
| @testing-library/user-event | Frontend build y pruebas | `^14.6.8` | 14.6.8 | no consultada |
| jsdom | Frontend build y pruebas | `^31.0.0` | 31.0.0 | no consultada |
| fake-indexeddb | Frontend build y pruebas | `^6.2.8` | 6.2.8 | no consultada |
| msw | Frontend build y pruebas | `^3.0.4` | 3.0.4 | no consultada |
| eslint | Frontend build y pruebas | `^10.14.0` | 10.14.0 | no consultada |
| typescript-eslint | Frontend build y pruebas | `^8.72.1` | 8.72.1 | no consultada |
| eslint-plugin-react-hooks | Frontend build y pruebas | `^7.1.1` | 7.1.1 | no consultada |
| prettier | Frontend build y pruebas | `^3.9.10` | 3.9.10 | no consultada |
| @types/react | Frontend build y pruebas | `^19.3.0` | 19.3.0 | no consultada |
| @types/react-dom | Frontend build y pruebas | `^19.3.0` | 19.3.0 | no consultada |


Actualización 11-11-2026 (I6): Pillow 13.0.0 y django-allauth 65.21.1 comprobados con importlib.metadata en el entorno local. Se refleja el extra socialaccount del manifiesto; no se alteraron dependencias durante el cierre de configuración. Esta comprobación no sustituye una auditoría actual de vulnerabilidades.
