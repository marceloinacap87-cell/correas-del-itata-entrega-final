# Despliegue en AWS Lightsail (São Paulo, `sa-east-1`)

Costo de lista: **USD 59 al mes** (instancia 24, base 30, archivos 1, copias 4), sin impuestos. El cobro parte con el paso 3.
El sitio actual sigue funcionando hasta el paso 9, y se puede volver a él (paso 12).

## Qué se probó y qué no

| Parte | Estado al 25-11-2026 |
|---|---|
| Imagen de producción, `check --deploy`, migraciones, arranque y humo | Probado en Docker local con PostgreSQL 16 y TLS |
| Conexión cifrada a la base; rechazo de una autoridad equivocada | Probado en local |
| Copia horaria y diaria cifradas; restauración comparada tabla por tabla | Probado en local (129 tablas, 1.269 filas, 3 s) |
| Volver a una versión anterior; reinicio automático de `web` | Probado en local |
| `01_crear_recursos.sh`, `02_preparar_instancia.sh`, `07_programar.sh`, certificado y DNS | **Sin probar**: requieren la cuenta de AWS |
| Archivos en el bucket y copia en la segunda cuenta | **Sin probar** |

## 1. Cuenta (la hace el equipo)

1. Crear la cuenta en aws.amazon.com y activar MFA en el usuario raíz.
2. Billing → Budgets: presupuesto mensual de USD 65, con avisos al 80 % y al 100 %.
3. Abrir CloudShell en São Paulo. Trae la AWS CLI ya autenticada, así que no se crean llaves.

Una cuenta nueva puede demorar en habilitar Lightsail. Hacerlo con un día de margen.

## 2. Configurar

Subir la carpeta `infra/aws` a CloudShell (Actions → Upload file) y completar la configuración:

```bash
cp infra/aws/aws.conf.ejemplo infra/aws/aws.conf
nano infra/aws/aws.conf
```

- `SSH_ORIGENES`: la IP pública de cada integrante con `/32`, separadas por coma.
- `BUCKET`: nombre único, por ejemplo `correas-archivos-` más un número. Si queda vacío, no se crea.
- `CORREO_ALERTAS`: se debe confirmar el correo que llega.
- `AGE_PUBLICA`: crear el par en un equipo propio con `age-keygen -o clave_age.txt`. Aquí va solo la pública. Sin la privada, las copias no se pueden abrir: guardarla en el gestor de claves.

## 3. Crear los recursos (cobra)

```bash
bash infra/aws/01_crear_recursos.sh revisar
bash infra/aws/01_crear_recursos.sh crear
```

`revisar` no crea nada: muestra los planes encontrados. Al terminar, guardar la clave de `clave_bd.txt` en el gestor y borrar el archivo. La base demora unos 15 minutos. La IP fija sale al final.

Si una alarma quedó "pendiente", crearla desde la consola cuando la base esté disponible.

El navegador de la consola ("Connect using SSH") requiere que sus direcciones estén autorizadas. Con `SSH_ORIGENES` restringido, se usa la llave: Lightsail → Account → SSH keys → Download.

## 4. Preparar la instancia

Desde Git Bash, en la carpeta que contiene `correas-itata`. Solo lleva lo que la imagen necesita. La segunda orden revisa que no vayan claves: solo pueden aparecer las plantillas `.ejemplo` y archivos de código:

```bash
tar --exclude=node_modules --exclude=.venv --exclude='.env*' --exclude='.pytest*' --exclude='*_cache' --exclude=.hypothesis --exclude=__pycache__ --exclude='*.sqlite3*' --exclude='*.log' --exclude=media --exclude=datos_demo --exclude=evidencia --exclude=dist --exclude=staticfiles --exclude=clave_bd.txt --exclude='*.age' --exclude='aws.conf' -czf correas.tgz correas-itata/backend correas-itata/frontend correas-itata/infra correas-itata/.dockerignore
tar -tzf correas.tgz | grep -iE '\.env|\.pem|clave|\.key|aws\.conf'
scp -i llave.pem correas.tgz ubuntu@IP_FIJA:
ssh -i llave.pem ubuntu@IP_FIJA
```

En la instancia:

```bash
sudo mkdir -p /opt/correas-itata
sudo tar -xzf correas.tgz -C /opt/correas-itata --strip-components=1
cd /opt/correas-itata
sudo sed -i 's/\r$//' infra/aws/*.sh
sudo bash infra/aws/02_preparar_instancia.sh
sudo chown -R correas:correas /opt/correas-itata
```

## 5. Variables

```bash
sudo cp infra/aws/env.prod.ejemplo .env.prod
sudo chmod 600 .env.prod
sudo nano .env.prod
sudo cp infra/aws/aws.conf.ejemplo infra/aws/aws.conf
sudo nano infra/aws/aws.conf
```

El punto de enlace de la base está en Lightsail → Databases → `correas-bd` → Connect.

Para la demostración:

- `DJANGO_SETTINGS_MODULE=config.settings.defensa_servidor`.
- Copiar desde `defensa-servidor.env` del servidor actual: `SECRET_KEY`, las claves de correo, `DEFENSA_DESTINATARIOS_CORREO`, `DEFENSA_ENLACE_CORREO` y las variables de Webpay y Flow. Pasarlas directamente de un servidor a otro, sin chat ni correo.
- Ese modo deja los pagos en ambiente de prueba y nunca cobra.

## 6. Traer los datos

1. Elegir una hora sin uso y detener el servicio web, el worker y beat en el servidor actual. Lo que se registre después de la copia no llega a AWS.
2. En el servidor actual:

```bash
pg_dump --format=custom --no-owner --no-privileges -f correas.dump correas_defensa
tar -C RUTA_DE_MEDIA_ROOT -czf media.tgz .
```

3. Copiar ambos archivos a la instancia con `scp`. Traen datos personales: borrarlos al terminar.
4. En la instancia, **antes** de publicar y con la base vacía:

```bash
cd /opt/correas-itata
sudo curl -fsSL https://truststore.pki.rds.amazonaws.com/global/global-bundle.pem -o infra/aws/global-bundle.pem
URL="$(sudo grep '^DATABASE_URL=' .env.prod | cut -d= -f2- | sed "s#/etc/ssl/rds/#$PWD/infra/aws/#")"
pg_restore --no-owner --no-privileges --exit-on-error --dbname="$URL" ~/correas.dump
psql "$URL" -Atc "select count(*) from information_schema.tables where table_schema='public' and table_type='BASE TABLE'"
```

Las fotos se copian después del paso 8, cuando ya existe el volumen:

```bash
sudo tar -xzf ~/media.tgz -C "$(sudo docker volume inspect -f '{{.Mountpoint}}' correas-itata-prod_archivos)"
sudo chown -R 1000:1000 "$(sudo docker volume inspect -f '{{.Mountpoint}}' correas-itata-prod_archivos)"
rm ~/correas.dump ~/media.tgz
```

Con una base nueva y sin datos que traer, omitir este paso: el 8 crea las tablas.

## 7. Certificado antes del cambio de DNS

```bash
sudo certbot certonly --manual --preferred-challenges dns -d talabarteriachillan.cl -d www.talabarteriachillan.cl
```

Crear en Cloudflare los registros TXT que pide y continuar. Este certificado **no se renueva solo**: se corrige en el paso 10.

## 8. Publicar y probar sin tocar el sitio actual

```bash
cd /opt/correas-itata
sudo VERSION=2026-11-26 bash infra/aws/03_publicar.sh
```

Desde otro equipo, con la IP fija: `bash infra/aws/04_humo.sh IP_FIJA`. Debe terminar en "Humo correcto". Para verlo en el navegador, agregar temporalmente `IP_FIJA talabarteriachillan.cl` al archivo hosts.

## 9. Cambiar el DNS

Anotar primero el registro actual (CNAME al túnel). En Cloudflare reemplazarlo por un registro **A** a la IP fija, en modo **"solo DNS"**, para la raíz y `www`. Luego probar ingreso, un pedido, una foto, la tablet y un pago de prueba.

## 10. Renovación automática del certificado

```bash
sudo bash infra/aws/07_programar.sh
sudo certbot certonly --standalone --force-renewal -d talabarteriachillan.cl -d www.talabarteriachillan.cl
sudo certbot renew --dry-run
```

El sitio se detiene unos segundos en cada emisión.

## 11. Verificar respaldos

```bash
sudo bash infra/aws/05_respaldar.sh diaria
sudo IDENTIDAD=/root/clave_age.txt bash infra/aws/06_probar_restauracion.sh
sudo rm /root/clave_age.txt
```

Las fotos parten en el disco de la instancia. La copia externa queda para después. Con `BUCKET` vacío, las copias quedan solo en la instancia, además de la recuperación de 7 días de la base y las instantáneas de Lightsail. Hasta activar `BUCKET_EXTERNO`, no hay copia fuera de la cuenta.

El reinicio por parches ocurre los domingos a las 22:30, dentro de la ventana de mantenimiento, y solo si un parche lo exige.

## 12. Volver atrás

- **Versión anterior:** `sudo VERSION=ANTERIOR SIN_CONSTRUIR=1 SIN_MIGRAR=1 bash infra/aws/03_publicar.sh`. Solo si no hubo migraciones incompatibles.
- **Sitio completo:** reponer en Cloudflare el registro del túnel y encender los servicios del servidor actual. Lo registrado en AWS desde el cambio no vuelve solo.

## 13. Dejar de pagar

Eliminar en Lightsail la instancia, la base, la IP fija, el bucket y las instantáneas. Detener la instancia no detiene el cobro. Antes, descargar una copia de la base: la eliminación no se puede deshacer.
