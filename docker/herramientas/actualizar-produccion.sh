#!/usr/bin/env bash
#
# actualizar.sh - Actualiza Plataforma de automatización de tareas en producción desde este
# paquete offline.
#
# Pensado para una VM sin Internet donde ya hay una versión anterior desplegada
# con Docker Compose. Hace todo el proceso:
#
#   1. Verifica el paquete y su arquitectura.
#   2. Localiza el despliegue actual y comprueba que la versión nueva es mayor.
#   3. Ejecuta un respaldo completo de volúmenes y configuración.
#   4. Copia este paquete a un directorio versionado.
#   5. Reutiliza .env.docker, certs/ y certs-ca/ del despliegue actual.
#   6. Carga las imágenes, recrea los contenedores y verifica la salud.
#   7. Si algo falla después de empezar, intenta volver a la versión anterior.
#
# Uso:
#   sudo ./actualizar.sh                 # pide una confirmación
#   sudo ./actualizar.sh --yes           # sin confirmación
#   sudo ./actualizar.sh --check         # solo comprueba, no modifica nada
#   sudo ./actualizar.sh --target /opt/hora-admin-0.9.24
#   sudo ./actualizar.sh --force         # permite reinstalar o bajar versión
#
# No descarga nada de Internet. No borra volúmenes. No elimina el respaldo ni
# el despliegue anterior.
#
set -Eeuo pipefail

SCRIPT_PATH="$(readlink -f "${BASH_SOURCE[0]}")"
PKG_DIR="$(cd -- "$(dirname -- "$SCRIPT_PATH")" && pwd)"

usage() {
  sed -n '2,31p' "$SCRIPT_PATH" | sed 's/^# \{0,1\}//'
}

for arg in "$@"; do
  case "$arg" in
    -h|--help) usage; exit 0 ;;
  esac
done

if [ "$(id -u)" -ne 0 ]; then
  printf 'Se necesitan permisos de root para escribir en /opt y usar Docker.\n'
  printf 'Solicitando sudo...\n'
  exec sudo -- bash "$SCRIPT_PATH" "$@"
fi

LOG="/var/log/hora-admin-actualizacion-$(date -u '+%Y%m%d-%H%M%S').log"
exec > >(tee -a "$LOG") 2>&1

ASSUME_YES="no"
FORCE="no"
CHECK_ONLY="no"
TARGET_OVERRIDE=""
NEW_VERSION=""
OLD_VERSION=""
OLD_DIR=""
OLD_TAG=""
OLD_IMAGE=""
TARGET_DIR=""
BACKUP_DIR=""
ROLLBACK_ARMED="0"
COMPLETED="0"
HTTPS_PORT="443"

log()  { printf '\033[1;36m[actualizar]\033[0m %s\n' "$*"; }
warn() { printf '\033[1;33m[actualizar]\033[0m %s\n' "$*" >&2; }
die()  { printf '\033[1;31m[actualizar]\033[0m %s\n' "$*" >&2; exit 1; }

while [ $# -gt 0 ]; do
  case "$1" in
    -y|--yes)    ASSUME_YES="yes" ;;
    --force)     FORCE="yes" ;;
    --check|--dry-run) CHECK_ONLY="yes" ;;
    --target)    shift; TARGET_OVERRIDE="${1:-}" ;;
    --target=*)  TARGET_OVERRIDE="${1#*=}" ;;
    -h|--help)   usage; exit 0 ;;
    *)           die "Opción desconocida: $1 (usa --help)." ;;
  esac
  shift
done

env_get() {
  # Lee una clave de un .env sin evaluar el archivo completo.
  local key="$1" file="$2"
  sed -n "s/^${key}=//p" "$file" 2>/dev/null | tail -n1 | tr -d '\r' \
    | sed -e 's/^"//' -e 's/"$//' -e "s/^'//" -e "s/'$//"
}

set_env() {
  local key="$1" value="$2" file="$3"
  if grep -q "^${key}=" "$file" 2>/dev/null; then
    sed -i "s|^${key}=.*|${key}=${value}|" "$file"
  else
    printf '\n%s=%s\n' "$key" "$value" >> "$file"
  fi
}

prepare_file_secrets() {
  # M4: el compose base lee secretos de secrets.d/ y deja vacías las
  # variables directas. Si el despliegue anterior tenía secretos en claro en
  # .env.docker o ya usaba secrets.d/, se migran sin cambiar la clave de
  # sesión ni la contraseña de bind.
  local env_file="$TARGET_DIR/.env.docker"
  local secrets_dir="$TARGET_DIR/secrets.d"
  local name env_name value target

  mkdir -p "$secrets_dir"
  chmod 700 "$secrets_dir"

  for pair in \
      "acc_secret_key:ACC_SECRET_KEY" \
      "acc_admin_password:ACC_ADMIN_PASSWORD" \
      "acc_ldap_bind_password:ACC_LDAP_BIND_PASSWORD"; do
    name="${pair%%:*}"
    env_name="${pair#*:}"
    target="$secrets_dir/$name"
    if [ -s "$target" ]; then
      continue
    fi
    value="$(env_get "$env_name" "$env_file")"
    if [ -z "$value" ] && [ "$name" = "acc_ldap_bind_password" ] \
       && [ -n "$OLD_IMAGE" ] \
       && docker volume inspect hora-admin_acc_secrets >/dev/null 2>&1; then
      # Instalaciones antiguas guardaban el bind en /secrets dentro del
      # volumen; se conserva al migrar a Docker secrets.
      value="$(docker run --rm -v hora-admin_acc_secrets:/vol:ro \
        --entrypoint sh "$OLD_IMAGE" \
        -c 'cat /vol/acc_ldap_bind_password 2>/dev/null' 2>/dev/null || true)"
    fi
    if [ -n "$value" ]; then
      ( umask 077; printf '%s\n' "$value" > "$target" )
      chmod 600 "$target"
      log "Secreto $env_name migrado al directorio secrets.d/$name."
    fi
  done

  # Completa los ficheros que falten (clave de sesión/contraseña aleatorias)
  # y crea el marcador vacío de LDAPS si no aplica.
  if [ -x "$TARGET_DIR/herramientas/generate-secrets.sh" ]; then
    "$TARGET_DIR/herramientas/generate-secrets.sh" "$secrets_dir" >/dev/null
  else
    ( cd "$TARGET_DIR" && ./docker/generate-secrets.sh "$secrets_dir" >/dev/null )
  fi
  chmod 700 "$secrets_dir"
  chmod 600 "$secrets_dir"/*
  # Los secretos de fichero de Compose conservan uid/gid/modo del host y la
  # app corre como uid 10001: deben pertenecerle para poder leerlos (0600).
  chown 10001:10001 "$secrets_dir"/acc_secret_key \
    "$secrets_dir"/acc_admin_password "$secrets_dir"/acc_ldap_bind_password

  # Las variables directas ya no las lee docker-compose.yml (M4). Se retiran
  # del .env.docker destino para no dejar secretos en claro en disco; el
  # .env.docker del despliegue anterior se conserva intacto para el rollback.
  sed -i -E '/^ACC_SECRET_KEY=/d; /^ACC_ADMIN_PASSWORD=/d; /^ACC_LDAP_BIND_PASSWORD=/d' \
    "$env_file"
}

check_command() {
  command -v "$1" >/dev/null 2>&1 \
    || die "Falta el comando '$1' en esta VM."
}

find_old_dir() {
  # 1) Etiqueta de Compose: la fuente más fiable.
  local candidate
  candidate="$(docker ps -a \
    --filter label=com.docker.compose.project=hora-admin \
    --format '{{.Label "com.docker.compose.project.working_dir"}}' \
    2>/dev/null | sed '/^$/d' | head -n1 || true)"
  if [ -n "$candidate" ] \
     && [ -f "$candidate/docker-compose.yml" ] \
     && [ -f "$candidate/.env.docker" ]; then
    printf '%s\n' "$candidate"
    return 0
  fi

  # 2) Búsqueda en ubicaciones habituales.
  for candidate in /opt/hora-admin* /srv/hora-admin* /opt/*/hora-admin*; do
    [ -d "$candidate" ] || continue
    if [ -f "$candidate/docker-compose.yml" ] \
       && [ -f "$candidate/.env.docker" ]; then
      printf '%s\n' "$candidate"
      return 0
    fi
  done
  return 1
}

check_space() {
  local path="$1" available
  available="$(df -Pk "$path" 2>/dev/null | awk 'NR==2 {print $4}')"
  [ -n "$available" ] || return 0
  if [ "$available" -lt 1048576 ]; then
    die "Quedan menos de 1 GB libres en $path. Libera espacio antes de actualizar."
  fi
}

show_logs() {
  if [ -n "$TARGET_DIR" ] && [ -f "$TARGET_DIR/docker-compose.yml" ]; then
    ( cd "$TARGET_DIR" \
      && docker compose --env-file .env.docker logs --tail=80 app nginx ) \
      >&2 || true
  fi
}

rollback() {
  set +e
  trap - EXIT INT TERM
  warn "La actualización no terminó correctamente."
  show_logs

  if [ -n "$OLD_DIR" ] && [ -f "$OLD_DIR/docker-compose.yml" ] \
     && [ -f "$OLD_DIR/.env.docker" ]; then
    warn "Intentando volver a la versión anterior en $OLD_DIR ..."
    ( cd "$OLD_DIR" \
      && docker compose --env-file .env.docker up -d --no-build --force-recreate ) \
      || warn "No se pudo recrear el despliegue anterior."

    local port="$HTTPS_PORT"
    if [ -f "$OLD_DIR/.env.docker" ]; then
      port="$(env_get ACC_HTTPS_PORT "$OLD_DIR/.env.docker")"
      port="${port:-443}"
    fi
    sleep 3
    if curl -fsk --max-time 5 "https://127.0.0.1:${port}/healthz" 2>/dev/null \
       | grep -q '"status"'; then
      warn "Rollback completado: la versión anterior responde en /healthz."
    else
      warn "La versión anterior no responde todavía. Revisa los logs."
    fi
  fi

  if [ -n "$BACKUP_DIR" ]; then
    warn "Respaldo previo: $BACKUP_DIR"
    warn "Si la versión anterior falla por esquema incompatible, restaura:"
    printf '  cd %q\n' "$OLD_DIR"
    printf '  ./herramientas/restaurar-datos.sh %q --yes --limpiar\n' \
      "${BACKUP_DIR}datos.tgz"
  else
    warn "No se llegó a crear un respaldo. Revisa el despliegue manualmente."
  fi
  warn "Log completo: $LOG"
}

cleanup() {
  local status=$?
  trap - EXIT INT TERM
  if [ "$status" -ne 0 ] && [ "$ROLLBACK_ARMED" = "1" ] \
     && [ "$COMPLETED" != "1" ]; then
    rollback
  fi
  exit "$status"
}
trap cleanup EXIT
trap 'exit 130' INT TERM

# ---------------------------------------------------------------------------
# 1. Comprobaciones previas (no modifican nada)
# ---------------------------------------------------------------------------
log "Paquete: $PKG_DIR"
[ -f "$PKG_DIR/VERSION" ] || die "Falta VERSION en el paquete."
NEW_VERSION="$(tr -d '[:space:]' < "$PKG_DIR/VERSION")"
[ -n "$NEW_VERSION" ] || die "VERSION está vacío."

IMAGES_TAR="$PKG_DIR/imagenes/ansible-control-center-images.tar"
[ -f "$IMAGES_TAR" ] || die "Falta imagenes/ansible-control-center-images.tar."
[ -f "$PKG_DIR/sha256sums.txt" ] || die "Falta sha256sums.txt."
[ -f "$PKG_DIR/docker-compose.yml" ] || die "Falta docker-compose.yml."

for cmd in docker tar sha256sum curl awk sed grep find df readlink; do
  check_command "$cmd"
done
docker info >/dev/null 2>&1 || die "El daemon de Docker no responde."
docker compose version >/dev/null 2>&1 || die "Docker Compose v2 no está disponible."

ARCH="$(docker info --format '{{.Architecture}}' 2>/dev/null || echo '?')"
case "$ARCH" in
  x86_64|amd64) : ;;
  *) die "La VM es '$ARCH' y el paquete es linux/amd64. No continúo." ;;
esac

log "Verificando la integridad del paquete ..."
# respaldo/ puede venir en el paquete (copias reales) o haberse omitido en la
# transferencia, que es lo recomendado: su ausencia no invalida el paquete.
( cd "$PKG_DIR" \
  && awk '$2 !~ /^\.\/respaldo\// && $2 != "./sha256sums.txt"' sha256sums.txt \
     | sha256sum -c - >/dev/null ) \
  || die "Las sumas SHA-256 no coinciden. Copia de nuevo el paquete."

log "Localizando el despliegue actual ..."
OLD_DIR="$(find_old_dir || true)"
[ -n "$OLD_DIR" ] \
  || die "No se encontró un despliegue con docker-compose.yml y .env.docker. Usa la guía de instalación."
OLD_DIR="$(readlink -f "$OLD_DIR")"
OLD_VERSION="$(tr -d '[:space:]' < "$OLD_DIR/VERSION" 2>/dev/null || printf 'desconocida')"
OLD_TAG="$(env_get ACC_IMAGE_TAG "$OLD_DIR/.env.docker")"
OLD_TAG="${OLD_TAG:-$OLD_VERSION}"
OLD_IMAGE="ansible-control-center:${OLD_TAG}"

if ! docker image inspect "$OLD_IMAGE" >/dev/null 2>&1; then
  if [ -f "$OLD_DIR/imagenes/ansible-control-center-images.tar" ]; then
    log "La imagen anterior no está cargada; cargando el paquete anterior ..."
    docker load -i "$OLD_DIR/imagenes/ansible-control-center-images.tar" \
      || die "No se pudo cargar la imagen anterior $OLD_IMAGE."
  fi
fi
docker image inspect "$OLD_IMAGE" >/dev/null 2>&1 \
  || die "No existe la imagen anterior $OLD_IMAGE. No puedo respaldar con seguridad."

if [ -n "$TARGET_OVERRIDE" ]; then
  TARGET_DIR="$(readlink -m "$TARGET_OVERRIDE")"
else
  TARGET_DIR="$(readlink -m "$(dirname "$OLD_DIR")/hora-admin-${NEW_VERSION}")"
fi
[ -n "$TARGET_DIR" ] || die "No se pudo determinar el directorio destino."

check_space "$(dirname "$TARGET_DIR")"
check_space /var/lib/docker

if [ "$OLD_VERSION" != "desconocida" ] && [ "$OLD_VERSION" != "$NEW_VERSION" ]; then
  HIGHEST="$(printf '%s\n%s\n' "$OLD_VERSION" "$NEW_VERSION" | sort -V | tail -n1)"
  if [ "$HIGHEST" != "$NEW_VERSION" ]; then
    [ "$FORCE" = "yes" ] \
      || die "La versión nueva ($NEW_VERSION) es menor que la instalada ($OLD_VERSION). Usa --force si es intencionado."
  fi
fi

log "Resumen"
printf '  Versión actual : %s (%s)\n' "$OLD_VERSION" "$OLD_DIR"
printf '  Versión nueva  : %s\n' "$NEW_VERSION"
printf '  Destino        : %s\n' "$TARGET_DIR"
printf '  Imagen         : ansible-control-center:%s\n' "$NEW_VERSION"

if [ "$CHECK_ONLY" = "yes" ]; then
  log "Comprobación completada. No se ha modificado nada."
  exit 0
fi

if [ "$ASSUME_YES" != "yes" ]; then
  printf '\nEscribe ACTUALIZAR para continuar: '
  read -r ANSWER || ANSWER=""
  [ "$ANSWER" = "ACTUALIZAR" ] || die "Cancelado por el usuario."
fi

# Desde aquí, cualquier fallo intenta volver a la versión anterior.
ROLLBACK_ARMED="1"

# ---------------------------------------------------------------------------
# 2. Respaldo completo del despliegue actual
# ---------------------------------------------------------------------------
log "Creando copia de seguridad del despliegue actual ..."
BACKUP_SCRIPT="$OLD_DIR/herramientas/respaldo-datos.sh"
if [ ! -x "$BACKUP_SCRIPT" ]; then
  mkdir -p "$OLD_DIR/herramientas"
  cp -a "$PKG_DIR/herramientas/respaldo-datos.sh" "$BACKUP_SCRIPT"
  chmod +x "$BACKUP_SCRIPT"
fi
( cd "$OLD_DIR" && ./herramientas/respaldo-datos.sh ) \
  || die "Falló el respaldo. No se ha modificado la aplicación."

BACKUP_DIR="$(ls -1dt "$OLD_DIR"/respaldo/*/ 2>/dev/null | head -n1 || true)"
[ -n "$BACKUP_DIR" ] && [ -s "${BACKUP_DIR}datos.tgz" ] \
  && [ -s "${BACKUP_DIR}configuracion.tgz" ] \
  || die "El respaldo no contiene datos.tgz y configuracion.tgz."
log "Respaldo verificado: $BACKUP_DIR"

# ---------------------------------------------------------------------------
# 3. Copiar el paquete y reutilizar la configuración
# ---------------------------------------------------------------------------
log "Copiando el paquete a $TARGET_DIR ..."
mkdir -p "$TARGET_DIR"
tar -C "$PKG_DIR" \
  --exclude='./.env.docker' \
  --exclude='./respaldo' \
  --exclude='./certs/*.pem' \
  --exclude='./certs/*.key' \
  -cf - . | tar -C "$TARGET_DIR" -xf -
chmod 700 "$TARGET_DIR"
chmod +x "$TARGET_DIR/actualizar.sh" "$TARGET_DIR"/herramientas/*.sh 2>/dev/null || true

if [ "$OLD_DIR" != "$TARGET_DIR" ]; then
  cp -a "$OLD_DIR/.env.docker" "$TARGET_DIR/.env.docker"
  if [ -d "$OLD_DIR/secrets.d" ]; then
    cp -a "$OLD_DIR/secrets.d" "$TARGET_DIR/secrets.d"
  fi
  mkdir -p "$TARGET_DIR/certs" "$TARGET_DIR/certs-ca"
  cp -a "$OLD_DIR/certs/." "$TARGET_DIR/certs/" 2>/dev/null || true
  cp -a "$OLD_DIR/certs-ca/." "$TARGET_DIR/certs-ca/" 2>/dev/null || true
  for override in docker-compose.override.yml docker-compose.override.yaml \
                  compose.override.yml compose.override.yaml; do
    if [ -f "$OLD_DIR/$override" ]; then
      cp -a "$OLD_DIR/$override" "$TARGET_DIR/$override"
    fi
  done
fi

[ -f "$TARGET_DIR/.env.docker" ] \
  || die "No se pudo reutilizar .env.docker del despliegue actual."
chmod 600 "$TARGET_DIR/.env.docker"
set_env ACC_IMAGE_TAG "$NEW_VERSION" "$TARGET_DIR/.env.docker"
HTTPS_PORT="$(env_get ACC_HTTPS_PORT "$TARGET_DIR/.env.docker")"
HTTPS_PORT="${HTTPS_PORT:-443}"

prepare_file_secrets

# Nginx pasa a correr sin privilegios (uid 101, L3): ./certs y los .pem
# copiados deben pertenecer a ese uid para poder generar/leer la clave TLS.
mkdir -p "$TARGET_DIR/certs"
chown -R 101:101 "$TARGET_DIR/certs"
chmod 750 "$TARGET_DIR/certs"
[ -f "$TARGET_DIR/certs/privkey.pem" ] && chmod 600 "$TARGET_DIR/certs/privkey.pem"

# ---------------------------------------------------------------------------
# 4. Cargar imágenes y validar compose
# ---------------------------------------------------------------------------
log "Cargando imágenes $NEW_VERSION ..."
docker load -i "$IMAGES_TAR" \
  || die "No se pudieron cargar las imágenes del paquete."

for image in "ansible-control-center:${NEW_VERSION}" \
             "ansible-control-center-nginx:${NEW_VERSION}"; do
  docker image inspect "$image" >/dev/null 2>&1 \
    || die "No se cargó la imagen $image."
done

IMAGE_VERSION="$(docker image inspect "ansible-control-center:${NEW_VERSION}" \
  --format '{{ index .Config.Labels "org.opencontainers.image.version" }}')"
[ "$IMAGE_VERSION" = "$NEW_VERSION" ] \
  || die "La imagen declara versión '$IMAGE_VERSION' y el paquete es '$NEW_VERSION'."

NEW_COMMIT="$(docker image inspect "ansible-control-center:${NEW_VERSION}" \
  --format '{{ index .Config.Labels "org.opencontainers.image.revision" }}' \
  2>/dev/null || true)"
if [ -n "$NEW_COMMIT" ]; then
  set_env APP_COMMIT "$NEW_COMMIT" "$TARGET_DIR/.env.docker"
fi

cd "$TARGET_DIR"
docker compose --env-file .env.docker config --quiet \
  || die "La configuración de Compose no es válida."

USE_SCHEDULER="no"
SERVICES="$(docker ps -a \
  --filter label=com.docker.compose.project=hora-admin \
  --format '{{.Label "com.docker.compose.service"}}' 2>/dev/null || true)"
if printf '%s\n' "$SERVICES" | grep -qx 'scheduler'; then
  USE_SCHEDULER="yes"
fi

# ---------------------------------------------------------------------------
# 5. Recrear contenedores y verificar
# ---------------------------------------------------------------------------
log "Recreando contenedores con $NEW_VERSION ..."
if [ "$USE_SCHEDULER" = "yes" ]; then
  docker compose --env-file .env.docker --profile scheduler \
    up -d --no-build --force-recreate
else
  docker compose --env-file .env.docker \
    up -d --no-build --force-recreate
fi

wait_healthy() {
  local i app_health nginx_health body running
  for i in $(seq 1 45); do
    app_health="$(docker inspect -f \
      '{{if .State.Health}}{{.State.Health.Status}}{{else}}{{.State.Status}}{{end}}' \
      hora-admin-app-1 2>/dev/null || printf 'missing')"
    nginx_health="$(docker inspect -f \
      '{{if .State.Health}}{{.State.Health.Status}}{{else}}{{.State.Status}}{{end}}' \
      hora-admin-nginx-1 2>/dev/null || printf 'missing')"
    body="$(curl -fsk --max-time 3 \
      "https://127.0.0.1:${HTTPS_PORT}/healthz" 2>/dev/null || true)"

    if [ "$app_health" = "healthy" ] \
       && [ "$nginx_health" = "healthy" ] \
       && printf '%s' "$body" | grep -q '"status"'; then
      running="$(docker compose --env-file .env.docker exec -T app \
        cat /app/VERSION 2>/dev/null | tr -d '[:space:]' || true)"
      [ "$running" = "$NEW_VERSION" ] || return 1
      [ "$(docker inspect -f '{{.Config.Image}}' hora-admin-app-1 2>/dev/null)" \
        = "ansible-control-center:${NEW_VERSION}" ] || return 1
      [ "$(docker inspect -f '{{.Config.Image}}' hora-admin-nginx-1 2>/dev/null)" \
        = "ansible-control-center-nginx:${NEW_VERSION}" ] || return 1
      return 0
    fi
    sleep 2
  done
  return 1
}

if ! wait_healthy; then
  die "Los contenedores no alcanzaron el estado saludable con la versión $NEW_VERSION."
fi

log "Contenedores saludables. Ejecutando la verificación del paquete ..."
./herramientas/verificar-despliegue.sh || \
  die "La verificación del despliegue ha fallado."

docker compose --env-file .env.docker exec -T app python -c "
import sqlite3
c = sqlite3.connect('/data/acc.db')
print('schema:', c.execute('PRAGMA user_version').fetchone()[0])
print('usuarios:', c.execute('SELECT count(*) FROM users').fetchone()[0])
" 2>/dev/null || warn "No se pudo consultar la base de datos; revisa la interfaz."

COMPLETED="1"
ROLLBACK_ARMED="0"

cat <<EOF

────────────────────────────────────────────────────────────────────────
Actualización completada
  Versión anterior : $OLD_VERSION  ($OLD_DIR)
  Versión nueva    : $NEW_VERSION  ($TARGET_DIR)
  Respaldo         : $BACKUP_DIR
  Log              : $LOG

Comprobaciones recomendadas:
  - Abre https://<IP-de-producción>:${HTTPS_PORT} e inicia sesión.
  - Revisa Sistema → Acerca de, Ejecuciones y Programaciones.
  - Lanza una vista previa o un DRY RUN contra un host de prueba.

Rollback manual (sin restaurar datos):
  cd "$OLD_DIR"
  docker compose --env-file .env.docker up -d --no-build
────────────────────────────────────────────────────────────────────────
EOF
