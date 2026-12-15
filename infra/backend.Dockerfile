# syntax=docker/dockerfile:1
# Imagen del backend (Django, Celery worker y beat).
# Contexto de build: la raíz del repositorio.
#   docker build -f infra/backend.Dockerfile --target desarrollo .
#   docker build -f infra/backend.Dockerfile --target produccion .

# ---------------------------------------------------------------------------
# Base: Python 3.13, dependencias de sistema de WeasyPrint y uv.
# ---------------------------------------------------------------------------
# Versiones exactas verificadas en Docker Hub el 10-nov-2026 (iguales a 3.13-slim y 26-slim).
FROM python:3.13.18-slim AS base

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_PYTHON_DOWNLOADS=never \
    # El entorno virtual vive fuera de /app para que el volumen ./backend
    # montado en desarrollo no lo oculte.
    UV_PROJECT_ENVIRONMENT=/opt/venv \
    PATH="/opt/venv/bin:${PATH}"

# WeasyPrint: Pango, HarfBuzz y fuentes (PDF de documentos, etiquetas y planes de corte).
RUN apt-get update \
    && apt-get install -y --no-install-recommends \
        libpango-1.0-0 \
        libpangoft2-1.0-0 \
        libharfbuzz0b \
        libharfbuzz-subset0 \
        libfontconfig1 \
        shared-mime-info \
        fonts-dejavu-core \
        fonts-liberation \
    && rm -rf /var/lib/apt/lists/*

# uv con versión fija (misma serie 0.13 que el equipo y la CI).
COPY --from=ghcr.io/astral-sh/uv:0.13.7 /uv /uvx /bin/

# Usuario sin privilegios.
RUN groupadd --system --gid 1000 app \
    && useradd --system --uid 1000 --gid app --home-dir /home/app --create-home app

WORKDIR /app

# ---------------------------------------------------------------------------
# Desarrollo: incluye el grupo dev (pytest, ruff, debug-toolbar...).
# El código se monta como volumen (./backend:/app).
# ---------------------------------------------------------------------------
FROM base AS desarrollo

RUN --mount=type=cache,target=/root/.cache/uv \
    --mount=type=bind,source=backend/pyproject.toml,target=/app/pyproject.toml \
    --mount=type=bind,source=backend/uv.lock,target=/app/uv.lock \
    uv sync --frozen --no-install-project

USER app
EXPOSE 8000
CMD ["python", "manage.py", "runserver", "0.0.0.0:8000"]

# ---------------------------------------------------------------------------
# Construcción del frontend para producción (manifest de django-vite).
# ---------------------------------------------------------------------------
FROM node:26.13.0-slim AS compilacion_frontend

WORKDIR /repo/frontend
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci
COPY frontend/ ./
# Tailwind escanea las plantillas Django (@source en src/comun/estilos.css).
COPY backend/templates /repo/backend/templates
COPY backend/apps /repo/backend/apps
# vite.config.ts escribe el build y el manifest en ../backend/static/dist.
RUN npm run build

# ---------------------------------------------------------------------------
# Producción: sin dependencias de desarrollo, código copiado en la imagen.
# ---------------------------------------------------------------------------
FROM base AS produccion

RUN --mount=type=cache,target=/root/.cache/uv \
    --mount=type=bind,source=backend/pyproject.toml,target=/app/pyproject.toml \
    --mount=type=bind,source=backend/uv.lock,target=/app/uv.lock \
    uv sync --frozen --no-install-project --no-dev

COPY --chown=app:app backend/ /app/
COPY --chown=app:app --from=compilacion_frontend /repo/backend/static/dist /app/static/dist

USER app
EXPOSE 8000
# Sin access log de Gunicorn: lo registra Nginx sin tokens (infra/nginx/default.conf).
CMD ["gunicorn", "config.wsgi:application", "--bind", "0.0.0.0:8000", "--workers", "3"]
