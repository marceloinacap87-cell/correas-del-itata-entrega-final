# Prueba de carga (RNF-02 y RNF-03)

Usa una base aparte `correas_carga` y Gunicorn con `config.settings.carga`, que tiene DEBUG=False. No toca la base `correas` de desarrollo. Desde la raíz del repositorio, en Git Bash:

```bash
export PATH="$PATH:/c/Program Files/Docker/Docker/resources/bin"
C=backend/tests/carga
docker compose -f infra/docker-compose.yml exec -T postgres psql -U correas -d postgres -c "CREATE DATABASE correas_carga OWNER correas;"
docker compose -f infra/docker-compose.yml run --rm -T -e DJANGO_SETTINGS_MODULE=config.settings.carga web sh -c "python manage.py migrate -v0 && python manage.py cargar_caso --forzar"
docker compose -f infra/docker-compose.yml run --rm -T -e DJANGO_SETTINGS_MODULE=config.settings.carga -e NUEVOS=36 -e PENDIENTES=10 web python manage.py shell < $C/generar_datos.py > /tmp/gen.log
grep DATOS_CARGA= /tmp/gen.log | sed 's/^DATOS_CARGA=//' > /tmp/datos.json
docker compose -f infra/docker-compose.yml run -d --name correas-carga -p 127.0.0.1:8001:8000 -e DJANGO_SETTINGS_MODULE=config.settings.carga web gunicorn config.wsgi:application -w 3 --bind 0.0.0.0:8000
cd backend
CARGA_DATOS=/tmp/datos.json uv run locust -f tests/carga/locustfile.py --headless -u 20 -r 4 -t 5m --host http://127.0.0.1:8001 --csv /tmp/rnf02 --only-summary
uv run python tests/carga/rnf03.py /tmp/datos.json /tmp/rnf03.json
cd .. && docker rm -f correas-carga && docker compose -f infra/docker-compose.yml exec -T postgres psql -U correas -d postgres -c "DROP DATABASE correas_carga;"
```

- `consultas.py` cuenta las consultas por vista. Se ejecuta con `manage.py shell` y `config.settings.carga`. Para comparar pocos registros contra muchos, corre primero el generador con `NUEVOS=3 PENDIENTES=2` y luego con el valor completo; el generador es idempotente por clave.
- `compras.py` genera las órdenes de compra con recepción parcial.
- `datos.json` contiene sesiones de prueba: no lo subas al repositorio.
- Resultado del 10-11-2026 en la bitácora: RNF-02 y RNF-03 se cumplen (p95 global de 34 ms, 0 errores).
