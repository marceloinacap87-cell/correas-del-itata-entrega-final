#!/usr/bin/env bash
# Copia lógica cifrada de la base y, con "diaria", también de los archivos.
#   sudo bash infra/aws/05_respaldar.sh horaria|diaria
set -euo pipefail
cd "$(dirname "$0")/../.."
. infra/aws/aws.conf
DESTINO="${DESTINO:-/var/respaldos-correas}"
TIPO="${1:?horaria o diaria}"
: "${AGE_PUBLICA:?completa AGE_PUBLICA en aws.conf}"
umask 077
URL="$(grep '^DATABASE_URL=' .env.prod | cut -d= -f2- | sed "s#/etc/ssl/rds/#$PWD/infra/aws/#")"
NOMBRE="correas-$(date +%Y%m%d-%H%M%S)-$TIPO"
# Con pipefail, si pg_dump falla la copia queda como .parcial y no cuenta como válida.
pg_dump --format=custom --no-owner --dbname="$URL" | age -r "$AGE_PUBLICA" -o "$DESTINO/$NOMBRE.dump.age.parcial"
mv "$DESTINO/$NOMBRE.dump.age.parcial" "$DESTINO/$NOMBRE.dump.age"
if [ "$TIPO" = diaria ]; then
  V="$(docker volume inspect -f '{{.Mountpoint}}' "${VOLUMEN_ARCHIVOS:-correas-itata-prod_archivos}")"
  tar -C "$V" -cz . | age -r "$AGE_PUBLICA" -o "$DESTINO/$NOMBRE.archivos.tgz.age"
fi
if [ -n "${BUCKET:-}" ]; then
  for f in "$DESTINO/$NOMBRE".*.age; do aws s3 cp --only-show-errors --region "$REGION" "$f" "s3://$BUCKET/respaldos/$(basename "$f")"; done
fi
if [ "$TIPO" = diaria ] && [ -n "${BUCKET_EXTERNO:-}" ]; then
  for f in "$DESTINO/$NOMBRE".*.age; do aws s3 cp --only-show-errors --profile "$PERFIL_EXTERNO" --region us-east-1 "$f" "s3://$BUCKET_EXTERNO/$(basename "$f")"; done
fi
find "$DESTINO" -name '*-horaria.dump.age' -mmin +2880 -delete
find "$DESTINO" -name '*-diaria.*.age' -mtime +7 -delete
find "$DESTINO" -name '*.parcial' -mmin +120 -delete
date +%s > "$DESTINO/ULTIMA_$TIPO"
ls -l "$DESTINO/$NOMBRE".*
