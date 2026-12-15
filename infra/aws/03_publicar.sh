#!/usr/bin/env bash
# Construye, migra y publica una versión en la instancia. Desde /opt/correas-itata:
#   sudo VERSION=2026-11-26 bash infra/aws/03_publicar.sh
# Volver atrás: la misma orden con la VERSION anterior, SIN_CONSTRUIR=1 y SIN_MIGRAR=1.
set -euo pipefail
cd "$(dirname "$0")/../.."
: "${VERSION:?indica VERSION}"
export VERSION
C=(docker compose -f infra/compose.prod.yml -f infra/aws/compose.aws.yml)
[ -f .env.prod ] || { echo "Falta .env.prod" >&2; exit 1; }
[ "$(stat -c %a .env.prod)" = 600 ] || { echo ".env.prod debe tener permiso 600" >&2; exit 1; }
if [ ! -s infra/aws/global-bundle.pem ]; then
  curl -fsSL https://truststore.pki.rds.amazonaws.com/global/global-bundle.pem -o infra/aws/global-bundle.pem
fi
if [ -z "${SIN_CONSTRUIR:-}" ]; then "${C[@]}" build web; fi
"${C[@]}" run --rm --no-deps web python manage.py check --deploy
if [ -z "${SIN_MIGRAR:-}" ]; then
  "${C[@]}" run --rm --no-deps web python manage.py migrate --noinput
fi
"${C[@]}" up -d
# Nginx resuelve la dirección de web al iniciar: al recrear web hay que reiniciarlo.
"${C[@]}" restart nginx
bash infra/aws/04_humo.sh
