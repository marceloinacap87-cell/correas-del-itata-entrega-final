#!/usr/bin/env bash
# Crea en Lightsail la base, la instancia, la IP fija, el cortafuegos y las alarmas. COBRA.
# Se ejecuta desde el computador del equipo (o CloudShell) con la AWS CLI v2 autenticada.
#   bash infra/aws/01_crear_recursos.sh revisar   (solo consulta, no crea)
#   bash infra/aws/01_crear_recursos.sh crear
set -euo pipefail
AQUI="$(cd "$(dirname "$0")" && pwd)"
. "$AQUI/aws.conf"
L() { aws lightsail --region "$REGION" "$@"; }

PLAN_INST="$(L get-bundles --query 'bundles[?ramSizeInGb==`4.0` && cpuCount==`2` && price==`24.0` && contains(supportedPlatforms, `LINUX_UNIX`)] | [0].bundleId' --output text)"
IMAGEN="$(L get-blueprints --query 'blueprints[?platform==`LINUX_UNIX` && contains(blueprintId, `ubuntu_24`)] | [0].blueprintId' --output text)"
PLAN_BD="$(L get-relational-database-bundles --query 'bundles[?ramSizeInGb==`2.0` && price==`30.0` && isEncrypted==`true`] | [0].bundleId' --output text)"
IMAGEN_BD="$(L get-relational-database-blueprints --query 'blueprints[?engine==`postgres` && contains(blueprintId, `16`)] | [0].blueprintId' --output text)"
echo "instancia: $PLAN_INST / $IMAGEN"
echo "base:      $PLAN_BD / $IMAGEN_BD"
for v in "$PLAN_INST" "$IMAGEN" "$PLAN_BD" "$IMAGEN_BD"; do
  if [ -z "$v" ] || [ "$v" = "None" ]; then
    echo "Falta un plan o imagen en $REGION: revisar precios y versiones." >&2
    exit 1
  fi
done
if [ "${1:-revisar}" != "crear" ]; then
  echo "Solo revisión. Nada fue creado."
  exit 0
fi
: "${SSH_ORIGENES:?completa SSH_ORIGENES en aws.conf}"
: "${CORREO_ALERTAS:?completa CORREO_ALERTAS en aws.conf}"

CLAVE_BD="$(openssl rand -hex 20)"
umask 077
printf '%s\n' "$CLAVE_BD" > "$AQUI/clave_bd.txt"
L create-relational-database --relational-database-name "$BASE" --availability-zone "$ZONA" \
  --relational-database-blueprint-id "$IMAGEN_BD" --relational-database-bundle-id "$PLAN_BD" \
  --master-database-name correas_defensa --master-username correas \
  --master-user-password "$CLAVE_BD" --preferred-backup-window 06:00-06:30 \
  --preferred-maintenance-window mon:02:00-mon:02:30 --no-publicly-accessible > /dev/null
L create-instances --instance-names "$INSTANCIA" --availability-zone "$ZONA" \
  --blueprint-id "$IMAGEN" --bundle-id "$PLAN_INST" > /dev/null
L allocate-static-ip --static-ip-name "$INSTANCIA-ip" > /dev/null
echo "Esperando la instancia..."
until [ "$(L get-instance-state --instance-name "$INSTANCIA" --query state.name --output text)" = running ]; do sleep 10; done
L attach-static-ip --static-ip-name "$INSTANCIA-ip" --instance-name "$INSTANCIA" > /dev/null
L put-instance-public-ports --instance-name "$INSTANCIA" --port-infos \
  fromPort=80,toPort=80,protocol=tcp fromPort=443,toPort=443,protocol=tcp \
  "fromPort=22,toPort=22,protocol=tcp,cidrs=$SSH_ORIGENES" > /dev/null
L enable-add-on --resource-name "$INSTANCIA" \
  --add-on-request 'addOnType=AutoSnapshot,autoSnapshotAddOnRequest={snapshotTimeOfDay=07:00}' > /dev/null
L create-contact-method --protocol Email --contact-endpoint "$CORREO_ALERTAS" > /dev/null || echo "El contacto ya existía."

if [ -n "$BUCKET" ]; then
  PLAN_BUCKET="$(L get-bucket-bundles --query 'bundles[?price==`1.0`] | [0].bundleId' --output text)"
  L create-bucket --bucket-name "$BUCKET" --bundle-id "$PLAN_BUCKET" > /dev/null
  L update-bucket --bucket-name "$BUCKET" --versioning Enabled > /dev/null
  L set-resource-access-for-bucket --resource-name "$INSTANCIA" --bucket-name "$BUCKET" --access allow > /dev/null
fi

# alarma NOMBRE RECURSO METRICA UMBRAL [OPERADOR]
alarma() {
  L put-alarm --alarm-name "$1" --monitored-resource-name "$2" --metric-name "$3" \
    --comparison-operator "${5:-GreaterThanOrEqualToThreshold}" --threshold "$4" \
    --evaluation-periods 3 --datapoints-to-alarm 3 --contact-protocols Email \
    --notification-triggers ALARM OK > /dev/null || echo "Alarma $1 pendiente: crearla cuando el recurso esté disponible."
}
alarma correas-cpu "$INSTANCIA" CPUUtilization 80
alarma correas-estado "$INSTANCIA" StatusCheckFailed 1
alarma correas-bd-cpu "$BASE" CPUUtilization 80
alarma correas-bd-conexiones "$BASE" DatabaseConnections 100
alarma correas-bd-espacio "$BASE" FreeStorageSpace 10000000000 LessThanOrEqualToThreshold
echo "IP fija: $(L get-static-ip --static-ip-name "$INSTANCIA-ip" --query staticIp.ipAddress --output text)"
echo "La clave de la base quedó en infra/aws/clave_bd.txt: guárdala en el gestor y borra el archivo."
