# Actualizar Plataforma de automatización de tareas en producción (sin Internet, por salto SSH)

Runbook para actualizar una instalación **Docker Compose** ya desplegada en una
VM que no tiene salida a Internet y a la que solo se llega a través de un
equipo de salto.

```text
┌─────────────────────────┐        ┌─────────────────────────┐        ┌─────────────────────────┐
│ Equipo de origen        │  SSH   │ Salto                   │  SSH   │ VM de producción        │
│ (repo + paquete nuevo)  │ ─────> │ 172.29.33.18            │ ─────> │ 172.20.65.40            │
│ Docker / tar / sha256   │        │ sin Internet            │        │ sin Internet            │
└─────────────────────────┘        └─────────────────────────┘        └─────────────────────────┘
       paquete .tgz  ─────────────── se copia por SSH ───────────────>  /opt/hora-admin-<versión>
```

> **Alcance.** Esta guía asume que producción corre con Docker Compose usando
> el paquete offline `dist/hora-admin-despliegue/` y que los datos viven en los
> volúmenes `hora-admin_acc_data`, `hora-admin_acc_secrets`,
> `hora-admin_acc_scheduler_keys`, `hora-admin_acc_ssh` y
> `hora-admin_acc_logs`.
> Si producción se instaló con `systemd` + `venv`, usa
> [OPERACION](OPERACION.md) §8.1 en lugar de esta guía.

- **Origen:** equipo donde está el repositorio y el paquete nuevo. Puede tener
  Internet o no; aquí solo se prepara y se transfiere el paquete.
- **Salto:** `172.29.33.18`. No tiene Internet. Solo se usa para reenviar SSH.
- **Destino:** `172.20.65.40`. No tiene Internet. Aquí corre producción.
- **Versión de ejemplo:** `0.9.24`. Cambia `NEW` por la versión real del
  paquete que vayas a instalar y `OLD` por la que esté en producción.

No hace falta `git`, `pip`, `apt` ni `docker pull` en el destino. Todo lo que
se necesita viaja dentro del paquete: imágenes, `docker-compose.yml`,
herramientas, documentación y sumas SHA-256.

---

## 0. Resumen en una página

1. En origen: verificar el paquete y crear un `.tgz` **sin** la carpeta
   `respaldo/` (contiene secretos reales).
2. Copiar el `.tgz` y su `.sha256` al destino a través de `172.29.33.18`.
3. En destino: verificar la suma, extraer en `/opt/hora-admin-<NEW>` y validar
   las sumas internas del paquete.
4. **Antes de tocar nada:** ejecutar `herramientas/respaldo-datos.sh` en el
   despliegue actual y sacar la copia del servidor.
5. Cargar las imágenes nuevas con `docker load`.
6. Copiar `.env.docker`, `certs/` y `certs-ca/` del despliegue actual al
   directorio nuevo; poner `ACC_IMAGE_TAG=<NEW>`.
7. `docker compose --env-file .env.docker up -d --no-build`.
8. Verificar versión, salud, datos, programaciones y funcionamiento.
9. Si algo falla: volver a la versión anterior y, si hubo migración de esquema,
   restaurar el respaldo.
10. Limpiar temporales, conservar el respaldo y retirar el paquete antiguo solo
    cuando producción lleve un tiempo estable.

> **Nunca** ejecutes `docker compose down -v`, `docker system prune --volumes`
> ni cambies el `name: hora-admin` del `docker-compose.yml`. Eso borra o
> desconecta los volúmenes donde están la base SQLite, el vault y las claves
> SSH.

---

## 0.1. Ruta automatizada (recomendada)

El paquete incluye `actualizar.sh`, que ejecuta los pasos 3 a 8 de esta guía
sin intervención manual. Solo hay que copiar la carpeta a la VM y lanzarlo:

```bash
cd /ruta/al/paquete
sudo ./actualizar.sh --check   # comprueba todo; no modifica nada
sudo ./actualizar.sh --yes     # actualiza y verifica
```

Sin `--yes`, muestra un resumen y pide escribir `ACTUALIZAR`. Opciones útiles:

```bash
sudo ./actualizar.sh --yes --target /opt/hora-admin-0.9.24
sudo ./actualizar.sh --yes --force   # reinstalar o bajar versión a propósito
```

Qué hace:

1. Verifica arquitectura `amd64`, Docker/Compose y las sumas SHA-256 del paquete.
2. Localiza el despliegue actual por la etiqueta de Compose y comprueba que la
   versión nueva es mayor. Si no lo encuentra, se detiene sin tocar nada.
3. Ejecuta `herramientas/respaldo-datos.sh` y valida el respaldo.
4. Copia el paquete a `/opt/hora-admin-<versión>` (o al `--target` indicado),
   reutiliza `.env.docker`, `secrets.d/` (o migra los secretos en claro del
   `.env.docker` anterior), `certs/` y `certs-ca/`. Ajusta `certs/` al uid
   101 que usa Nginx sin privilegios.
5. Carga las imágenes, valida Compose, recrea los contenedores y espera a que
   `app` y `nginx` estén sanos.
6. Comprueba `/healthz`, la versión en ejecución y ejecuta
   `herramientas/verificar-despliegue.sh`.
7. Si algo falla después de empezar, intenta volver a la versión anterior. No
   borra volúmenes ni elimina el despliegue antiguo.

El respaldo queda en `<directorio-anterior>/respaldo/<fecha>/` y el log en
`/var/log/hora-admin-actualizacion-<fecha>.log`. Saca el respaldo del servidor
por SSH y guárdalo cifrado: contiene secretos. La ruta manual de las secciones
siguientes sigue siendo válida para diagnosticar o si prefieres controlar cada
paso.

---

## 1. Antes de empezar

### 1.1. Ventana y accesos

- [ ] Ventana de mantenimiento acordada. La actualización reinicia los
      contenedores: la interfaz deja de responder unos segundos.
- [ ] Acceso SSH al salto `172.29.33.18` con clave (sin contraseña en la línea
      de comandos).
- [ ] Acceso SSH desde el salto a `172.20.65.40`.
- [ ] Usuario del destino con permiso para ejecutar `docker` (grupo `docker`) o
      `sudo` disponible.
- [ ] Espacio libre suficiente en el destino. Recomendado: **2 GB** entre
      `/opt`, `/tmp` y `/var/lib/docker`.
- [ ] Copia del paquete anterior y de su `.tar` de imágenes localizados. Si no
      los tienes, conserva al menos la imagen antigua en Docker.
- [ ] Confirmado que el despliegue es Docker Compose y no `systemd`.
- [ ] Las programaciones que puedan vencer durante la ventana revisadas en
      `/programaciones` (se posponen o se ejecutan al volver el servicio).

Comprobaciones rápidas en el destino:

```bash
# ¿Docker y Compose disponibles?
docker version --format '{{.Server.Version}}'
docker compose version
docker info --format '{{.Architecture}}'

# ¿Espacio libre?
df -h /opt /tmp /var/lib/docker

# ¿Qué contenedores y volúmenes hay?
docker ps --filter label=com.docker.compose.project=hora-admin
docker volume ls | grep hora-admin
```

La arquitectura de la imagen debe coincidir con la del destino. El paquete
incluye la información en `imagenes/03-INFORMACION-IMAGENES.txt`; lo habitual
es `linux/amd64`.

### 1.2. Localizar el despliegue actual y anotar su estado

El nombre del proyecto Compose está fijado en `docker-compose.yml`
(`name: hora-admin`), así que los volúmenes son siempre los mismos aunque el
directorio cambie. Aun así, anota el directorio actual para el respaldo y el
rollback:

```bash
OLD_DIR=$(docker inspect hora-admin-app-1 \
  --format '{{ index .Config.Labels "com.docker.compose.project.working_dir" }}')
echo "Directorio actual: $OLD_DIR"

OLD=$(tr -d '[:space:]' < "$OLD_DIR/VERSION")
echo "Versión actual: $OLD"

docker inspect hora-admin-app-1 \
  --format '{{.Config.Image}} {{ index .Config.Labels "org.opencontainers.image.version" }} {{ index .Config.Labels "org.opencontainers.image.revision" }}'

docker compose --env-file "$OLD_DIR/.env.docker" ps
```

Si el contenedor no se llama `hora-admin-app-1`, búscalo con:

```bash
docker ps --filter label=com.docker.compose.project=hora-admin \
  --format '{{.Names}}\t{{.Image}}'
```

Anota también:

```bash
grep -E '^(ACC_ENV|ACC_IMAGE_TAG|ACC_ALLOWED_NETWORKS|ACC_HTTPS_PORT|TLS_SAN|ACC_SCHEDULER_ENABLED)=' \
  "$OLD_DIR/.env.docker"
```

No copies el `.env.docker` a ningún sitio compartido: en instalaciones
antiguas contiene `ACC_SECRET_KEY`, contraseñas y secretos de LDAPS; desde M4
los secretos viven en `secrets.d/` (también con permisos 0600).

---

## 2. Preparar el paquete en el equipo de origen

### 2.1. Verificar que el paquete es el correcto

Desde la raíz del repositorio:

```bash
NEW=$(tr -d '[:space:]' < VERSION)
BUNDLE=dist/hora-admin-despliegue

echo "Versión del repositorio: $NEW"
echo "Versión del paquete   : $(tr -d '[:space:]' < "$BUNDLE/VERSION")"
test "$(tr -d '[:space:]' < "$BUNDLE/VERSION")" = "$NEW"
```

Deben coincidir. Revisa también que el `.tar` de imágenes y las etiquetas
correspondan:

```bash
sed -n '1,14p' "$BUNDLE/imagenes/03-INFORMACION-IMAGENES.txt"
ls -lh "$BUNDLE/imagenes/ansible-control-center-images.tar"
```

### 2.2. Verificar la integridad del paquete

```bash
cd "$BUNDLE"
sha256sum -c sha256sums.txt
cd - >/dev/null
```

Las sumas **no** cubren `respaldo/`: ese directorio contiene copias reales con
secretos y la transferencia lo omite, así que su ausencia (o su presencia) no
afecta a la verificación. Si quieres comprobar también el respaldo, ejecuta
`sha256sum -c` sobre las entradas que empiezan por `./respaldo/`.

### 2.3. Crear el archivo de transferencia sin secretos

El paquete puede contener `respaldo/` con datos reales, `.env.docker` o
certificados. No los envíes: en producción ya están, y se copian localmente en
el paso 6.

```bash
cd dist
tar \
  --exclude='hora-admin-despliegue/respaldo' \
  --exclude='hora-admin-despliegue/.env.docker' \
  --exclude='hora-admin-despliegue/certs/*.pem' \
  --exclude='hora-admin-despliegue/certs/*.key' \
  -czf "/tmp/hora-admin-${NEW}.tgz" hora-admin-despliegue
cd - >/dev/null

cd /tmp
sha256sum "hora-admin-${NEW}.tgz" > "hora-admin-${NEW}.tgz.sha256"
cat "hora-admin-${NEW}.tgz.sha256"
ls -lh "hora-admin-${NEW}.tgz"
```

El `.sha256` contiene solo el nombre del archivo, así que se puede verificar
desde cualquier directorio donde estén ambos.

> Si el paquete se generó en otro equipo, copia primero la carpeta completa
> `dist/hora-admin-despliegue/` a este equipo de origen y repite las
> comprobaciones. No reconstruyas imágenes en el destino: no hay Internet para
> bajar la imagen base ni las dependencias.

---

## 3. Transferir el paquete a través del salto

Elige **una** de las opciones. La A es la más cómoda; la C es la que funciona
cuando el salto prohíbe el reenvío de puertos.

### Opción A: configuración SSH con `ProxyJump` (recomendada)

Añade al `~/.ssh/config` del equipo de origen:

```sshconfig
Host acc-salto
    HostName 172.29.33.18
    User TU_USUARIO_SALTO

Host acc-prod
    HostName 172.20.65.40
    User TU_USUARIO_PRODUCCION
    ProxyJump acc-salto
```

Comprueba y copia:

```bash
ssh acc-salto 'echo salto OK'
ssh acc-prod 'echo destino OK; hostname; cat /etc/os-release | head -n1'

scp "/tmp/hora-admin-${NEW}.tgz" \
    "/tmp/hora-admin-${NEW}.tgz.sha256" \
    acc-prod:/tmp/
```

### Opción B: `scp -J` sin tocar la configuración

```bash
scp -J TU_USUARIO_SALTO@172.29.33.18 \
  "/tmp/hora-admin-${NEW}.tgz" \
  "/tmp/hora-admin-${NEW}.tgz.sha256" \
  TU_USUARIO_PRODUCCION@172.20.65.40:/tmp/
```

Si el enlace es inestable, `rsync` permite reanudar:

```bash
rsync -avP -e 'ssh -J TU_USUARIO_SALTO@172.29.33.18' \
  "/tmp/hora-admin-${NEW}.tgz" \
  TU_USUARIO_PRODUCCION@172.20.65.40:/tmp/
```

### Opción C: salto en dos pasos

Útil si `ProxyJump` está deshabilitado en el salto:

```bash
# 1) Origen -> salto
scp "/tmp/hora-admin-${NEW}.tgz" \
    "/tmp/hora-admin-${NEW}.tgz.sha256" \
    TU_USUARIO_SALTO@172.29.33.18:/tmp/

# 2) Salto -> destino (ejecutado desde el salto)
ssh TU_USUARIO_SALTO@172.29.33.18
scp "/tmp/hora-admin-${NEW}.tgz" \
    "/tmp/hora-admin-${NEW}.tgz.sha256" \
    TU_USUARIO_PRODUCCION@172.20.65.40:/tmp/

# 3) Limpiar el salto
rm -f "/tmp/hora-admin-${NEW}.tgz" "/tmp/hora-admin-${NEW}.tgz.sha256"
exit
```

### Opción D: medio extraíble (USB)

Si no se permite SSH entre redes, copia al USB el `.tgz` y el `.sha256`.
Verifica la suma **en el destino** antes de extraer. No uses el USB para llevar
también respaldos con secretos sin cifrarlos.

---

## 4. Extraer y verificar en la VM de producción

Conéctate al destino:

```bash
ssh acc-prod
# o: ssh -J TU_USUARIO_SALTO@172.29.33.18 TU_USUARIO_PRODUCCION@172.20.65.40
```

Define la versión nueva en esa sesión:

```bash
NEW=0.9.24          # <-- cámbialo por la versión real del paquete
```

### 4.1. Verificar la transferencia

```bash
cd /tmp
sha256sum -c "hora-admin-${NEW}.tgz.sha256"
ls -lh "hora-admin-${NEW}.tgz"
```

Debe decir `OK`. Si no coincide, **no continúes**: vuelve a copiar el archivo.

### 4.2. Extraer en un directorio versionado

Se extrae en un directorio nuevo para conservar el anterior intacto. Gracias a
`name: hora-admin`, los volúmenes y contenedores se reutilizan.

```bash
sudo mkdir -p "/opt/hora-admin-${NEW}"
sudo tar -xzf "/tmp/hora-admin-${NEW}.tgz" \
  -C "/opt/hora-admin-${NEW}" --strip-components=1
sudo chown -R "$USER":"$USER" "/opt/hora-admin-${NEW}"
chmod 700 "/opt/hora-admin-${NEW}"

cd "/opt/hora-admin-${NEW}"
cat VERSION
```

### 4.3. Verificar las sumas internas

```bash
cd "/opt/hora-admin-${NEW}"
sha256sum -c sha256sums.txt
```

Comprueba que aparece la versión esperada y que el paquete trae los dos tags
de imagen:

```bash
cat VERSION
sed -n '1,14p' imagenes/03-INFORMACION-IMAGENES.txt
ls -lh imagenes/ansible-control-center-images.tar
```

> No ejecutes `docker compose build` ni `docker compose pull` en el destino.
> No hay Internet y el paquete ya trae las imágenes. `--no-build` es
> obligatorio en todos los arranques.

---

## 5. Copia de seguridad de producción (obligatoria)

Hazla **antes** de cargar la versión nueva y **antes** de cambiar
`ACC_IMAGE_TAG`. El script usa la imagen actual y detiene la app unos segundos
para copiar SQLite de forma consistente.

```bash
OLD_DIR=$(docker inspect hora-admin-app-1 \
  --format '{{ index .Config.Labels "com.docker.compose.project.working_dir" }}')
cd "$OLD_DIR"

./herramientas/respaldo-datos.sh
```

El script crea `respaldo/<fecha>/` con:

- `datos.tgz`: volúmenes `data`, `secrets`, `scheduler-keys` y `ssh` (SQLite,
  vault, pepper, clave Fernet del planificador y `known_hosts`).
- `configuracion.tgz`: `.env.docker`, `VERSION`, `secrets.d/`, `certs/` y
  `certs-ca/`.
- `MANIFIESTO.txt`: versión, imagen, commit, fecha y equipo de origen.

Comprueba el resultado y **saca la copia del servidor** (contiene secretos):

```bash
BACKUP=$(ls -1dt respaldo/*/ | head -n1)
echo "$BACKUP"
cat "${BACKUP}MANIFIESTO.txt"
ls -lh "$BACKUP"

# Desde el equipo de origen, con una ruta segura y permisos 600:
# scp -r acc-prod:"/opt/hora-admin-0.9.22/respaldo/<fecha>" \
#   /ruta/segura/respaldos-produccion/
```

Verifica que la copia se puede leer y que el `MANIFIESTO.txt` muestra la
versión antigua. Guarda también el paquete anterior completo (o al menos su
`.tar` de imágenes) hasta que la actualización esté aceptada.

> El respaldo contiene el vault cifrado, el `password_pepper`, la contraseña
> de bind de LDAPS, la clave del planificador y (`secrets.d/`) la clave de
> sesión. No lo dejes en `/tmp`, en el salto ni en un recurso compartido sin
> cifrar. Bórralo con `shred -u` cuando ya no lo necesites.

---

## 6. Cargar las imágenes y preparar la configuración

### 6.1. Cargar las imágenes nuevas

```bash
cd "/opt/hora-admin-${NEW}"
docker load -i imagenes/ansible-control-center-images.tar
```

Si tu usuario no está en el grupo `docker`, usa `sudo docker ...` en todos los
comandos de Docker.

Verifica que las etiquetas declaran la versión y el commit esperados:

```bash
docker image inspect "ansible-control-center:${NEW}" \
  --format '{{ index .Config.Labels "org.opencontainers.image.version" }} {{ index .Config.Labels "org.opencontainers.image.revision" }}'

docker image inspect "ansible-control-center-nginx:${NEW}" \
  --format '{{ index .Config.Labels "org.opencontainers.image.version" }} {{ index .Config.Labels "org.opencontainers.image.revision" }}'
```

Ambas deben mostrar `NEW` en la primera columna.

### 6.2. Reutilizar la configuración y los certificados actuales

No copies `.env.docker.example` sobre `.env.docker`: perderías la clave de
sesión, las contraseñas y la allowlist. Trae la configuración real del
despliegue anterior:

```bash
OLD_DIR=$(docker inspect hora-admin-app-1 \
  --format '{{ index .Config.Labels "com.docker.compose.project.working_dir" }}')

cd "/opt/hora-admin-${NEW}"

sudo cp -a "$OLD_DIR/.env.docker" .env.docker
sudo install -d -m 0700 secrets.d
if [ -d "$OLD_DIR/secrets.d" ]; then
  sudo cp -a "$OLD_DIR/secrets.d/." secrets.d/
fi
sudo cp -a "$OLD_DIR/certs/." certs/
if [ -d "$OLD_DIR/certs-ca" ]; then
  sudo cp -a "$OLD_DIR/certs-ca/." certs-ca/
fi

sudo chown "$USER":"$USER" .env.docker
chmod 600 .env.docker
```

**Migrar los secretos a ficheros (M4).** El `docker-compose.yml` nuevo lee
`secrets.d/acc_secret_key`, `acc_admin_password` y `acc_ldap_bind_password`, y
deja vacías las variables directas. Si el despliegue anterior tenía secretos en
claro en `.env.docker`, migra antes de retirarlos:

```bash
for pair in acc_secret_key:ACC_SECRET_KEY \
            acc_admin_password:ACC_ADMIN_PASSWORD \
            acc_ldap_bind_password:ACC_LDAP_BIND_PASSWORD; do
  name="${pair%%:*}"; var="${pair#*:}"
  if [ ! -s "secrets.d/$name" ]; then
    value="$(sed -n "s/^${var}=//p" .env.docker | tail -n1)"
    if [ -n "$value" ]; then
      ( umask 077; printf '%s\n' "$value" > "secrets.d/$name" )
    fi
  fi
done
```

Si una instalación antigua guardaba el bind de LDAPS en el volumen
`/secrets/acc_ldap_bind_password`, recupéralo antes de cambiar de compose:

```bash
OLD_IMAGE="ansible-control-center:$(sed -n 's/^ACC_IMAGE_TAG=//p' .env.docker | tail -n1)"
docker run --rm -v hora-admin_acc_secrets:/vol:ro --entrypoint sh "$OLD_IMAGE" \
  -c 'cat /vol/acc_ldap_bind_password' > secrets.d/acc_ldap_bind_password 2>/dev/null || true
```

Completa los que falten (sin sobrescribir los existentes) y fija permisos:

```bash
./herramientas/generate-secrets.sh
chmod 700 secrets.d && chmod 600 secrets.d/*
sudo chown 10001:10001 secrets.d/acc_*
sed -i -E '/^ACC_SECRET_KEY=/d; /^ACC_ADMIN_PASSWORD=/d; /^ACC_LDAP_BIND_PASSWORD=/d' .env.docker
```

Ajusta el propietario de `certs/` para el Nginx sin privilegios (uid 101):

```bash
sudo chown -R 101:101 certs
sudo chmod 750 certs
[ -f certs/privkey.pem ] && sudo chmod 600 certs/privkey.pem
```

> Si es un reintento y el contenedor ya apunta al directorio nuevo, no uses el
> resultado del `docker inspect`: sustituye `$OLD_DIR` por la ruta antigua que
> anotaste en el paso 1.2.

Ajusta la etiqueta de imagen a la versión nueva. Es el único cambio
obligatorio en la configuración:

```bash
sed -i "s/^ACC_IMAGE_TAG=.*/ACC_IMAGE_TAG=${NEW}/" .env.docker
grep -E '^(ACC_ENV|ACC_IMAGE_TAG|ACC_ALLOWED_NETWORKS|ACC_HTTPS_PORT|TLS_SAN)=' .env.docker
```

Si `ACC_IMAGE_TAG` no existiera:

```bash
printf '\nACC_IMAGE_TAG=%s\n' "$NEW" >> .env.docker
```

Valida la configuración antes de arrancar:

```bash
docker compose --env-file .env.docker config --quiet
```

Si el despliegue anterior usaba el perfil `scheduler` (contenedor
`hora-admin-scheduler-1`), añade `--profile scheduler` en los comandos de
Compose. Compruébalo con:

```bash
docker ps -a --filter label=com.docker.compose.project=hora-admin \
  --format '{{.Names}}'
```

### 6.3. Recrear los contenedores

```bash
cd "/opt/hora-admin-${NEW}"
docker compose --env-file .env.docker up -d --no-build
```

Compose detecta el proyecto `hora-admin`, reutiliza los cinco volúmenes y
recrea `hora-admin-app-1` y `hora-admin-nginx-1` con la imagen nueva. La
indisponibilidad es de segundos.

Si por algún motivo `ps` sigue mostrando la imagen anterior:

```bash
docker compose --env-file .env.docker up -d --no-build --force-recreate
```

No uses `down -v`. Si necesitas reiniciar sin recrear:

```bash
docker compose --env-file .env.docker restart
```

---

## 7. Verificar la actualización

### 7.1. Contenedores, versión y salud

```bash
cd "/opt/hora-admin-${NEW}"
docker compose --env-file .env.docker ps

docker compose --env-file .env.docker exec -T app cat /app/VERSION
docker inspect hora-admin-app-1 \
  --format '{{.Config.Image}} {{ index .Config.Labels "org.opencontainers.image.version" }}'

curl -fk https://127.0.0.1/healthz
```

Resultado esperado:

- `app` y `nginx` en `Up ... (healthy)`. Nginx puede tardar unos segundos.
- `/app/VERSION` y la etiqueta de la imagen muestran `NEW`.
- `/healthz` responde `{"database":"ok","status":"ok"}`.

Ejecuta también la comprobación incluida en el paquete:

```bash
./herramientas/verificar-despliegue.sh
```

### 7.2. Interfaz y datos

Entra por `https://172.20.65.40` (o el nombre/IP configurado en `TLS_SAN`) y
comprueba:

- [ ] **Sistema → Acerca de** muestra la versión nueva y el commit.
- [ ] Inicio de sesión con la cuenta de siempre.
- [ ] **Ejecuciones**: el historial anterior sigue visible.
- [ ] **Inventario**: los grupos e IPs/rangos anteriores siguen ahí.
- [ ] **Programaciones**: las programaciones siguen activas y con sus fechas.
      Si había credenciales cifradas, siguen descifrándose con la clave
      migrada en `/scheduler-keys`; la clave se rota con
      `flask --app app scheduler-rotate-key`.
- [ ] **Usuarios**: las cuentas locales y el estado de LDAPS se mantienen.
- [ ] **Sistema → Auditoría**: el historial no se ha perdido.

Comprobación rápida del esquema y de los datos desde el contenedor:

```bash
docker compose --env-file .env.docker exec -T app python -c "
import sqlite3
c = sqlite3.connect('/data/acc.db')
print('schema:', c.execute('PRAGMA user_version').fetchone()[0])
print('usuarios:', c.execute('SELECT count(*) FROM users').fetchone()[0])
print('lotes:', c.execute('SELECT count(*) FROM execution_batches').fetchone()[0])
"
```

La aplicación aplica las migraciones de SQLite al arrancar. Son idempotentes y
no destructivas; si la base ya tiene un esquema más nuevo, la app se niega a
arrancar para no degradarla (ver rollback).

### 7.3. Prueba funcional sin riesgo

1. Deja activo el **Modo simulación** en **Sistema → Ajustes**.
2. Lanza una **vista previa** o un lote DRY RUN contra un host de prueba del
   inventario.
3. Comprueba que el lote termina y que el detalle marca `DRY RUN`.
4. Revisa los logs:

```bash
docker compose --env-file .env.docker logs --tail=120 app nginx
```

No desactives la simulación ni ejecutes un cambio real hasta que la interfaz,
los datos y una prueba DRY RUN hayan funcionado.

---

## 8. Rollback

Mantén el directorio antiguo hasta que la actualización esté aceptada. El
rollback tiene dos niveles.

### 8.1. Volver a la imagen anterior (sin restaurar datos)

Válido si la versión nueva no migró el esquema o si la migración es compatible
con la versión anterior. La app antigua se niega a arrancar si
`PRAGMA user_version` es mayor que el esquema que soporta; en ese caso usa
8.2.

> Usa el **directorio antiguo que anotaste en el paso 1.2**, no lo recalcules
> con `docker inspect`: después de actualizar, el contenedor ya apunta al
> directorio nuevo. Si no lo recuerdas, búscalo con `ls -d /opt/hora-admin-*`.

```bash
OLD_DIR=/opt/hora-admin-0.9.22      # <-- el directorio anterior, no el nuevo
cd "$OLD_DIR"

# Debe apuntar a la versión antigua:
grep '^ACC_IMAGE_TAG=' .env.docker

docker compose --env-file .env.docker up -d --no-build
docker compose --env-file .env.docker ps
curl -fk https://127.0.0.1/healthz
```

Si el puerto HTTPS no es el 443, añade el puerto:
`curl -fk https://127.0.0.1:8443/healthz`.

Si la imagen antigua ya no está en Docker, cárgala desde el paquete anterior:

```bash
cd "$OLD_DIR"
docker load -i imagenes/ansible-control-center-images.tar
```

### 8.2. Restaurar la copia de seguridad completa

Úsalo si la app nueva no arranca por esquema incompatible, si hay datos
corruptos o si el rollback de 8.1 falla. **Sustituye** los volúmenes por los
del respaldo.

```bash
OLD_DIR=/opt/hora-admin-0.9.22      # <-- el directorio anterior, no el nuevo
cd "$OLD_DIR"

# 1) Asegura la imagen antigua
OLD_TAG=$(sed -n 's/^ACC_IMAGE_TAG=//p' .env.docker | tail -n1)
OLD_TAG=${OLD_TAG:-$(cat VERSION)}
docker image inspect "ansible-control-center:${OLD_TAG}" >/dev/null 2>&1 \
  || docker load -i imagenes/ansible-control-center-images.tar

# 2) Restaura configuración y certificados del respaldo
BACKUP=$(ls -1dt respaldo/*/ | head -n1)
tar xzf "${BACKUP}configuracion.tgz" -C .
chmod 600 .env.docker
[ -d secrets.d ] && chmod 700 secrets.d && chmod 600 secrets.d/* && sudo chown 10001:10001 secrets.d/acc_*
[ -d certs ] && sudo chown -R 101:101 certs

# 3) Restaura los volúmenes (pide confirmación o usa --yes)
./herramientas/restaurar-datos.sh "${BACKUP}datos.tgz" --yes --limpiar

# 4) Verifica
docker compose --env-file .env.docker ps
curl -fk https://127.0.0.1/healthz
```

`restaurar-datos.sh --limpiar` elimina los contenedores y los volúmenes
actuales antes de restaurar. Es destructivo por diseño: solo se usa para
volver al estado del respaldo.

> **El esquema de SQLite no se rebaja.** Si la versión nueva migró la base de
> datos, no basta con volver a la imagen antigua: hay que restaurar el
> respaldo. Por eso el paso 5 es obligatorio.

---

## 9. Cierre

Cuando la verificación sea correcta:

```bash
# 1) Borra el archivo de transferencia del destino y del salto
shred -u "/tmp/hora-admin-${NEW}.tgz" "/tmp/hora-admin-${NEW}.tgz.sha256" 2>/dev/null \
  || rm -f "/tmp/hora-admin-${NEW}.tgz" "/tmp/hora-admin-${NEW}.tgz.sha256"

# 2) Revisa que no queden contenedores de la versión anterior
docker compose --env-file .env.docker ps
docker ps -a --filter label=com.docker.compose.project=hora-admin \
  --format '{{.Names}}\t{{.Image}}\t{{.Status}}'

# 3) Conserva el respaldo y el directorio antiguo durante un tiempo
OLD_DIR=/opt/hora-admin-0.9.22      # <-- el directorio anterior
du -sh "$OLD_DIR" "$OLD_DIR"/respaldo/* 2>/dev/null
```

- [ ] Anota la versión y la fecha en el registro de cambios interno.
- [ ] Mantén el respaldo según la política de retención.
- [ ] Conserva el paquete y el directorio antiguos hasta que pasen unos días
      sin incidencias.
- [ ] Revisa al día siguiente: `/healthz`, logs, programaciones ejecutadas y
      cualquier lote fallido.
- [ ] Solo entonces retira el directorio antiguo y las imágenes antiguas
      (`docker image rm ...`), nunca con `prune --volumes`.

---

## Anexo A. Secuencia completa (copiar y pegar)

### A.1. En el equipo de origen

```bash
set -euo pipefail
NEW=$(tr -d '[:space:]' < VERSION)
BUNDLE=dist/hora-admin-despliegue

test "$(tr -d '[:space:]' < "$BUNDLE/VERSION")" = "$NEW"
( cd "$BUNDLE" && sha256sum -c sha256sums.txt )

( cd dist && tar \
    --exclude='hora-admin-despliegue/respaldo' \
    --exclude='hora-admin-despliegue/.env.docker' \
    --exclude='hora-admin-despliegue/certs/*.pem' \
    --exclude='hora-admin-despliegue/certs/*.key' \
    -czf "/tmp/hora-admin-${NEW}.tgz" hora-admin-despliegue )
( cd /tmp && sha256sum "hora-admin-${NEW}.tgz" > "hora-admin-${NEW}.tgz.sha256" )

scp -J TU_USUARIO_SALTO@172.29.33.18 \
  "/tmp/hora-admin-${NEW}.tgz" \
  "/tmp/hora-admin-${NEW}.tgz.sha256" \
  TU_USUARIO_PRODUCCION@172.20.65.40:/tmp/
```

### A.2. En la VM de producción

```bash
set -euo pipefail
NEW=0.9.24          # <-- versión del paquete transferido

cd /tmp
sha256sum -c "hora-admin-${NEW}.tgz.sha256"

sudo mkdir -p "/opt/hora-admin-${NEW}"
sudo tar -xzf "hora-admin-${NEW}.tgz" -C "/opt/hora-admin-${NEW}" --strip-components=1
sudo chown -R "$USER":"$USER" "/opt/hora-admin-${NEW}"
chmod 700 "/opt/hora-admin-${NEW}"
cd "/opt/hora-admin-${NEW}"
sha256sum -c sha256sums.txt
cat VERSION

# Respaldo del despliegue actual
OLD_DIR=$(docker inspect hora-admin-app-1 \
  --format '{{ index .Config.Labels "com.docker.compose.project.working_dir" }}')
( cd "$OLD_DIR" && ./herramientas/respaldo-datos.sh )

# Imágenes nuevas
docker load -i imagenes/ansible-control-center-images.tar
docker image inspect "ansible-control-center:${NEW}" \
  --format '{{ index .Config.Labels "org.opencontainers.image.version" }}'

# Configuración y certificados actuales
sudo cp -a "$OLD_DIR/.env.docker" .env.docker
sudo install -d -m 0700 secrets.d
[ -d "$OLD_DIR/secrets.d" ] && sudo cp -a "$OLD_DIR/secrets.d/." secrets.d/
sudo cp -a "$OLD_DIR/certs/." certs/
[ -d "$OLD_DIR/certs-ca" ] && sudo cp -a "$OLD_DIR/certs-ca/." certs-ca/
sudo chown "$USER":"$USER" .env.docker
chmod 600 .env.docker
for pair in acc_secret_key:ACC_SECRET_KEY \
            acc_admin_password:ACC_ADMIN_PASSWORD \
            acc_ldap_bind_password:ACC_LDAP_BIND_PASSWORD; do
  name="${pair%%:*}"; var="${pair#*:}"
  if [ ! -s "secrets.d/$name" ]; then
    value="$(sed -n "s/^${var}=//p" .env.docker | tail -n1)"
    [ -n "$value" ] && ( umask 077; printf '%s\n' "$value" > "secrets.d/$name" )
  fi
done
./herramientas/generate-secrets.sh
chmod 700 secrets.d && chmod 600 secrets.d/*
sudo chown 10001:10001 secrets.d/acc_*
sed -i -E '/^ACC_SECRET_KEY=/d; /^ACC_ADMIN_PASSWORD=/d; /^ACC_LDAP_BIND_PASSWORD=/d' .env.docker
sudo chown -R 101:101 certs
sed -i "s/^ACC_IMAGE_TAG=.*/ACC_IMAGE_TAG=${NEW}/" .env.docker
docker compose --env-file .env.docker config --quiet

# Arranque y verificación
docker compose --env-file .env.docker up -d --no-build
docker compose --env-file .env.docker ps
docker compose --env-file .env.docker exec -T app cat /app/VERSION
curl -fk https://127.0.0.1/healthz
./herramientas/verificar-despliegue.sh
```

---

## Anexo B. Problemas frecuentes

| Síntoma | Causa probable | Solución |
|---|---|---|
| `Permission denied (publickey)` en el salto | Clave no cargada o usuario incorrecto | Revisa `ssh-add -l`, el `User` del `~/.ssh/config` y los permisos de `~/.ssh` (`700`) y de la clave (`600`) |
| `ssh: connect to host 172.20.65.40 port 22: Connection refused` | El salto no enruta al destino o el SSH del destino está caído | Entra primero al salto, comprueba `ip route`/`ping` y `systemctl status ssh` en el destino |
| `scp` se queda parado | `ProxyJump` bloqueado o MTU | Usa la opción C (dos pasos) o `rsync -e 'ssh -J ...'` |
| `sha256sum: WARNING: 1 computed checksum did NOT match` | Transferencia incompleta | Vuelve a copiar; no extraigas el paquete |
| `no such file or directory` al verificar sumas | El `sha256sums.txt` viene de una versión antigua del paquete y todavía lista `./respaldo/` | Verifica solo lo transferido: `grep -v '\./respaldo/' sha256sums.txt \| sha256sum -c -`, o regenera el paquete con la versión actual |
| `docker: permission denied` | Usuario fuera del grupo `docker` | Usa `sudo docker ...` o añade el usuario al grupo y vuelve a iniciar sesión |
| `pull access denied` o intento de descargar | Se ejecutó `build`/`pull` sin Internet | Usa siempre `up -d --no-build`; las imágenes ya están cargadas |
| `image ... not found` | El `docker load` no terminó o el tag no coincide | Repite `docker load`; compara `ACC_IMAGE_TAG` con `VERSION` |
| `app` reinicia en bucle | Configuración inválida, faltan secretos o esquema incompatible | `docker compose logs app`; ejecuta `./herramientas/generate-secrets.sh`, revisa `ACC_ALLOWED_NETWORKS` y `PRAGMA user_version` |
| `healthz` no responde pero `app` está `Up` | Nginx aún arrancando, `certs/` de otro uid o TLS mal configurado | Espera 30 s; `docker compose logs nginx`; ejecuta `sudo chown -R 101:101 certs`; prueba `curl -fk https://127.0.0.1/healthz` |
| El navegador avisa del certificado | Se regeneró el autofirmado al no copiar `certs/` | Copia `certs/` del despliegue anterior (paso 6.2) o acepta el aviso |
| La app no arranca: «schema vN más nuevo que vM» | Se intentó volver a una versión anterior tras migrar | Restaura el respaldo (8.2); no fuerces el esquema |
| Datos vacíos tras actualizar | Se cambió `name:` o se usó otro proyecto Compose | Restaura el respaldo; no cambies `name: hora-admin` y no uses `down -v` |
| Las programaciones no se ejecutan | El perfil `scheduler` no se arrancó | Añade `--profile scheduler` si el despliegue original lo usaba |

---

## Anexo C. Checklist imprimible

**Antes**

- [ ] Ventana acordada y usuarios avisados.
- [ ] SSH origen → salto → destino probado.
- [ ] `NEW` confirmado y paquete verificado con SHA-256.
- [ ] Espacio libre ≥ 2 GB en el destino.
- [ ] Despliegue actual localizado (`OLD_DIR`) y versión anotada.
- [ ] Respaldo ejecutado y copiado fuera del servidor.
- [ ] Paquete anterior y su `.tar` de imágenes conservados.

**Durante**

- [ ] `.tgz` verificado en el destino.
- [ ] Extraído en `/opt/hora-admin-<NEW>`.
- [ ] Sumas internas verificadas (sin `respaldo/`).
- [ ] Imágenes cargadas y etiquetas comprobadas.
- [ ] `.env.docker`, `secrets.d/`, `certs/` y `certs-ca/` copiados; `certs/` de uid 101.
- [ ] `ACC_IMAGE_TAG=<NEW>` y `docker compose config --quiet` correctos.
- [ ] `up -d --no-build` completado.

**Después**

- [ ] `app` y `nginx` en `healthy`.
- [ ] `/app/VERSION` y etiqueta de imagen = `NEW`.
- [ ] `/healthz` responde `ok`.
- [ ] `verificar-despliegue.sh` sin fallos.
- [ ] Login, historial, inventario, programaciones y usuarios intactos.
- [ ] Prueba DRY RUN correcta.
- [ ] Logs sin errores repetidos.
- [ ] Temporales borrados y respaldo conservado.
- [ ] Seguimiento al día siguiente.

---

## Referencias

- [Despliegue con Docker](DOCKER.md): instalación, TLS, volúmenes y actualización.
- [Operación](OPERACION.md): runbook general, respaldos y rollback.
- [Guía portable](../docker/despliegue-portable.md): texto que viaja dentro del
  paquete offline como `02-GUIA-COMPLETA-DESPLIEGUE.md`.
- [Checklist de producción](../docker/CHECKLIST-PRODUCCION.md): se incluye en
  el paquete como `04-CHECKLIST-PRODUCCION.md`.
