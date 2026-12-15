#!/usr/bin/env bash
# Pruebas de humo contra una dirección concreta, antes o después de cambiar el DNS.
#   bash infra/aws/04_humo.sh [ip] [puerto]
# Antes del cambio el certificado puede no ser público: INSEGURO=1 omite solo esa validación.
set -uo pipefail
IP="${1:-127.0.0.1}"
P="${2:-443}"
H=talabarteriachillan.cl
K=""
[ -n "${INSEGURO:-}" ] && K=-k
malas=0
pedir() { curl $K -s --max-time 15 --resolve "$H:$P:$IP" "$@"; }
ver() {
  local c
  c="$(pedir -o /dev/null -w '%{http_code}' "https://$H:$P$1")"
  if [ "$c" = "$2" ]; then echo "ok   $2 $1"; else echo "MAL  $c (esperado $2) $1"; malas=$((malas + 1)); fi
}
for _ in $(seq 1 36); do
  pedir "https://$H:$P/salud/" | grep -q '"estado": "ok"' && break
  sleep 5
done
pedir "https://$H:$P/salud/"
echo
ver /salud/ 200
ver / 200
ver /tienda/ 200
ver /ingresar/ 200
ver /equipo/ingresar/ 200
ver /static/dist/taller.html 200
ver /static/dist/sw.js 200
ver /static/dist/manifest.webmanifest 200
ver /pedidos/ 302
ver /no-existe-esta-ruta/ 404
if [ "$malas" -eq 0 ]; then echo "Humo correcto"; else echo "$malas fallas"; exit 1; fi
