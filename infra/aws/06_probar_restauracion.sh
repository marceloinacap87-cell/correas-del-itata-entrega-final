#!/usr/bin/env bash
# Restaura la última copia en un PostgreSQL 16 temporal y compara las filas de cada tabla.
#   sudo IDENTIDAD=/ruta/clave_age.txt bash infra/aws/06_probar_restauracion.sh
# La clave privada de age se trae solo para la prueba y se retira al terminar.
set -euo pipefail
cd "$(dirname "$0")/../.."
DESTINO="${DESTINO:-/var/respaldos-correas}"
: "${IDENTIDAD:?ruta de la clave privada de age}"
ULT="$(ls -t "$DESTINO"/*.dump.age | head -1)"
echo "Copia: $ULT"
URL="$(grep '^DATABASE_URL=' .env.prod | cut -d= -f2- | sed "s#/etc/ssl/rds/#$PWD/infra/aws/#")"
N=correas-restauracion
W="$(mktemp -d)"
docker rm -f $N > /dev/null 2>&1 || true
trap 'docker rm -f $N > /dev/null 2>&1 || true; rm -rf "$W"' EXIT
CLAVE="$(openssl rand -hex 16)"
docker run -d --name $N -e POSTGRES_PASSWORD="$CLAVE" -p 127.0.0.1:5499:5432 postgres:16 > /dev/null
T="postgresql://postgres:$CLAVE@127.0.0.1:5499/postgres"
for _ in $(seq 1 40); do psql "$T" -c 'select 1' > /dev/null 2>&1 && break; sleep 2; done
INI=$(date +%s)
age -d -i "$IDENTIDAD" "$ULT" | pg_restore --no-owner --no-privileges --exit-on-error --dbname="$T"
echo "Restaurada en $(($(date +%s) - INI)) s"
cat > "$W/contar.sql" <<'SQL'
select format('select %L || ''='' || count(*) from %I.%I', table_name, table_schema, table_name)
from information_schema.tables
where table_schema = 'public' and table_type = 'BASE TABLE' order by table_name
\gexec
SQL
psql "$URL" -At -f "$W/contar.sql" > "$W/origen.txt"
psql "$T" -At -f "$W/contar.sql" > "$W/copia.txt"
echo "Tablas: origen $(wc -l < "$W/origen.txt"), copia $(wc -l < "$W/copia.txt")"
echo "Filas:  origen $(cut -d= -f2 "$W/origen.txt" | paste -sd+ | bc), copia $(cut -d= -f2 "$W/copia.txt" | paste -sd+ | bc)"
if diff "$W/origen.txt" "$W/copia.txt"; then
  echo "Filas idénticas en todas las tablas"
else
  echo "Hay diferencias: pueden ser registros posteriores a la copia. Revisar." >&2
  exit 1
fi
