#!/usr/bin/env bash
# Instala las copias (cada hora al minuto 15; la de las 02:15 es la diaria, con archivos), el reinicio dominical por parches y los ganchos de renovación TLS.
set -euo pipefail
[ "$(id -u)" -eq 0 ] || { echo "Ejecutar con sudo" >&2; exit 1; }
R=/opt/correas-itata
for t in horaria diaria; do
  cat > "/etc/systemd/system/correas-respaldo-$t.service" <<CONF
[Unit]
Description=Copia $t de Correas del Itata
After=docker.service
[Service]
Type=oneshot
ExecStart=/usr/bin/bash $R/infra/aws/05_respaldar.sh $t
CONF
done
printf '[Timer]\nOnCalendar=*-*-* 00,01,03..23:15:00\nPersistent=true\n[Install]\nWantedBy=timers.target\n' > /etc/systemd/system/correas-respaldo-horaria.timer
printf '[Timer]\nOnCalendar=*-*-* 02:15:00\nPersistent=true\n[Install]\nWantedBy=timers.target\n' > /etc/systemd/system/correas-respaldo-diaria.timer
cat > /etc/systemd/system/correas-reinicio.service <<'CONF'
[Unit]
Description=Reinicio por parches de Correas del Itata
ConditionPathExists=/run/reboot-required
[Service]
Type=oneshot
ExecStart=/usr/bin/systemctl reboot
CONF
printf '[Timer]
OnCalendar=Sun *-*-* 22:30:00
[Install]
WantedBy=timers.target
' > /etc/systemd/system/correas-reinicio.timer
install -d /etc/letsencrypt/renewal-hooks/pre /etc/letsencrypt/renewal-hooks/post
for par in pre:stop post:start; do
  g="/etc/letsencrypt/renewal-hooks/${par%%:*}/nginx.sh"
  printf '#!/bin/sh\ndocker compose -f %s/infra/compose.prod.yml -f %s/infra/aws/compose.aws.yml %s nginx\n' "$R" "$R" "${par##*:}" > "$g"
  chmod +x "$g"
done
systemctl daemon-reload
systemctl enable --now correas-respaldo-horaria.timer correas-respaldo-diaria.timer correas-reinicio.timer
systemctl list-timers 'correas-*' --no-pager
