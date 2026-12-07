#!/usr/bin/env bash
#
# actualizar-desarrollo.sh - Reconstruye y redespliega el entorno local de
# desarrollo con la versión de VERSION (o la siguiente, con --bump).
#
#   * Opcionalmente sube la versión en VERSION y en las referencias del README
#     y de la documentación de Docker.
#   * Construye las imágenes con la versión y el commit como labels OCI.
#   * Las etiqueta con la versión exacta, la minor, latest y sha-<commit>.
#   * Fija ACC_IMAGE_TAG en .env.docker y recrea los contenedores.
#   * Verifica que la imagen y el contenedor en marcha declaran esa versión.
#
# Uso:
#   ./docker/actualizar-desarrollo.sh                  # usa VERSION tal cual
#   ./docker/actualizar-desarrollo.sh --bump patch     # 0.9.15 -> 0.9.16
#   ./docker/actualizar-desarrollo.sh --bump minor     # 0.9.15 -> 0.10.0
#   ./docker/actualizar-desarrollo.sh --no-build       # solo etiqueta y recrea
#   ./docker/actualizar-desarrollo.sh --allow-dirty    # permite cambios sin
#                                                      # confirmar (no usar en
#                                                      # un paquete)
#
# Pensado para el equipo de desarrollo: no genera el paquete offline (eso es
# docker/export-images.sh) ni toca producción.
#
set -Eeuo pipefail

SCRIPT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
ROOT_DIR="$(cd -- "$SCRIPT_DIR/.." && pwd)"
cd "$ROOT_DIR"

APP_IMAGE_NAME="ansible-control-center"
NGINX_IMAGE_NAME="ansible-control-center-nginx"
BUMP=""
BUILD_MODE="auto"
ALLOW_DIRTY="no"
ENV_FILE=".env.docker"

log()  { printf '\033[1;36m[ansible-control-center]\033[0m %s\n' "$*"; }
warn() { printf '\033[1;33m[ansible-control-center]\033[0m %s\n' "$*" >&2; }
die()  { printf '\033[1;31m[ansible-control-center]\033[0m %s\n' "$*" >&2; exit 1; }

while [ $# -gt 0 ]; do
  case "$1" in
    --bump)     shift; BUMP="${1:-}" ;;
    --no-build) BUILD_MODE="never" ;;
    --allow-dirty) ALLOW_DIRTY="si" ;;
    -h|--help)  sed -n '2,27p' "$0" | sed 's/^# \{0,1\}//'; exit 0 ;;
    *)          die "Opción desconocida: $1 (usa --help)." ;;
  esac
  shift
done

# ---------------------------------------------------------------------------
# 1. Requisitos
# ---------------------------------------------------------------------------
command -v docker >/dev/null 2>&1 || die "Docker no está instalado."
docker info >/dev/null 2>&1 || die "El daemon de Docker no responde."
if docker compose version >/dev/null 2>&1; then
  COMPOSE=(docker compose)
elif command -v docker-compose >/dev/null 2>&1; then
  COMPOSE=(docker-compose)
else
  die "Docker Compose v2 no está disponible."
fi
[ -f "$ENV_FILE" ] || die "Falta $ENV_FILE; crea la configuración local antes de actualizar."
[ -f "docker-compose.yml" ] || die "No se encontró docker-compose.yml en $ROOT_DIR."

# Si el --bump se aplica pero la construcción falla (por ejemplo, sin red para
# la imagen base), el árbol vuelve a la versión anterior: una versión que no
# llegó a desplegarse no debe quedar en VERSION ni en la documentación.
BUMP_APPLIED="no"
DEPLOY_READY="no"
restore_on_failure() {
  local status=$?
  [ "$status" -eq 0 ] && return 0
  if [ "$BUMP_APPLIED" = "si" ] && [ "$DEPLOY_READY" = "no" ]; then
    warn "Actualización fallida; se restaura la versión $PREVIOUS_VERSION."
    printf '%s\n' "$PREVIOUS_VERSION" > VERSION
    for doc in README.md docs/DOCKER.md; do
      [ -f "$doc" ] && sed -i "s/$VERSION/$PREVIOUS_VERSION/g" "$doc"
    done
  fi
  return 0
}
trap restore_on_failure EXIT

GIT_COMMIT="$(git rev-parse --short=12 HEAD 2>/dev/null || printf 'desconocido')"
if ! git diff --quiet --ignore-submodules HEAD 2>/dev/null && [ "$ALLOW_DIRTY" != "si" ]; then
  die "El árbol de trabajo tiene cambios sin confirmar. Confirma o descarta los cambios, o usa --allow-dirty."
fi

# ---------------------------------------------------------------------------
# 2. Versión
# ---------------------------------------------------------------------------
bump_version() {
  local version="$1" part="$2" major minor patch
  case "$version" in
    [0-9]*.[0-9]*.[0-9]*) : ;;
    *) die "VERSION no es MAJOR.MINOR.PATCH: $version" ;;
  esac
  IFS=. read -r major minor patch <<<"$version"
  case "$part" in
    major) major=$((major + 1)); minor=0; patch=0 ;;
    minor) minor=$((minor + 1)); patch=0 ;;
    patch) patch=$((patch + 1)) ;;
    *)     die "--bump admite major, minor o patch." ;;
  esac
  printf '%s.%s.%s' "$major" "$minor" "$patch"
}

VERSION="$(tr -d '[:space:]' < VERSION 2>/dev/null || true)"
[ -n "$VERSION" ] || die "Falta VERSION o está vacío."
PREVIOUS_VERSION="$VERSION"

if [ -n "$BUMP" ]; then
  VERSION="$(bump_version "$PREVIOUS_VERSION" "$BUMP")"
  log "Subiendo la versión $PREVIOUS_VERSION -> $VERSION"
  printf '%s\n' "$VERSION" > VERSION
  # README y la tabla de tags de Docker solo citan la versión vigente.
  for doc in README.md docs/DOCKER.md; do
    [ -f "$doc" ] || continue
    sed -i "s/$PREVIOUS_VERSION/$VERSION/g" "$doc"
  done
  BUMP_APPLIED="si"
  warn "Revisa README.md y docs/DOCKER.md antes de confirmar la versión."
fi

MAJOR_MINOR="${VERSION%.*}"
APP_IMAGE="$APP_IMAGE_NAME:$VERSION"
NGINX_IMAGE="$NGINX_IMAGE_NAME:$VERSION"

# Compose usa ACC_IMAGE_TAG para arrancar la imagen exacta y recibe el commit
# en ejecución (ACC_BUILD_COMMIT) para la página Acerca de.
export APP_COMMIT="$GIT_COMMIT"
export ACC_IMAGE_TAG="$VERSION"

GIT_SHA="$(git rev-parse HEAD 2>/dev/null || printf '')"
[ -n "$GIT_SHA" ] || GIT_SHA="$GIT_COMMIT"

# Valor de una clave del .env local sin evaluar el fichero completo: puede
# contener contraseñas con caracteres especiales.
env_value() {
  grep -m1 "^$1=" "$ENV_FILE" 2>/dev/null | cut -d= -f2- || true
}

# Las imágenes base y los espejos de apt/pip se pasan como build args. La
# versión y el commit NO: un build arg cambia el entorno de la capa de
# apt/apk, así que cada versión obligaría a descargar paquetes y rompería la
# reconstrucción sin Internet. Se aplican como labels OCI, que no invalidan
# esas capas.
app_args=()
nginx_args=()
for key in APT_MIRROR PIP_INDEX_URL PIP_TRUSTED_HOST; do
  value="$(env_value "$key")"
  [ -n "$value" ] && app_args+=(--build-arg "$key=$value")
done
python_image="$(env_value PYTHON_IMAGE)"
nginx_base="$(env_value NGINX_IMAGE)"
[ -n "$python_image" ] && app_args+=(--build-arg "PYTHON_IMAGE=$python_image")
[ -n "$nginx_base" ] && nginx_args+=(--build-arg "NGINX_IMAGE=$nginx_base")

# ---------------------------------------------------------------------------
# 3. Imágenes
# ---------------------------------------------------------------------------
have_images() {
  docker image inspect "$APP_IMAGE" >/dev/null 2>&1 \
    && docker image inspect "$NGINX_IMAGE" >/dev/null 2>&1
}

if [ "$BUILD_MODE" = "never" ]; then
  have_images || die "No existen $APP_IMAGE o $NGINX_IMAGE; quita --no-build."
  log "Usando las imágenes locales $VERSION."
else
  log "Construyendo imágenes $VERSION desde HEAD ($GIT_COMMIT) ..."
  docker build -f Dockerfile \
    "${app_args[@]}" \
    --label org.opencontainers.image.version="$VERSION" \
    --label org.opencontainers.image.revision="$GIT_SHA" \
    -t "$APP_IMAGE" .
  docker build -f docker/nginx/Dockerfile \
    "${nginx_args[@]}" \
    --label org.opencontainers.image.version="$VERSION" \
    --label org.opencontainers.image.revision="$GIT_SHA" \
    -t "$NGINX_IMAGE" docker/nginx
fi

tag_release() {
  local name="$1"
  docker tag "$name:$VERSION" "$name:$MAJOR_MINOR"
  docker tag "$name:$VERSION" "$name:latest"
  if [ "$GIT_COMMIT" != "desconocido" ]; then
    docker tag "$name:$VERSION" "$name:sha-$GIT_COMMIT"
  fi
}
tag_release "$APP_IMAGE_NAME"
tag_release "$NGINX_IMAGE_NAME"
# Las imágenes ya existen con la versión nueva: desde aquí un fallo del
# redespliegue no debe revertir VERSION.
DEPLOY_READY="si"

# La imagen debe declarar la versión y el commit que vamos a desplegar: un
# build fallido o cacheado de otra rama dejaría el entorno sirviendo código
# distinto del que muestra la interfaz.
IMAGE_VERSION="$(docker image inspect "$APP_IMAGE" --format '{{ index .Config.Labels "org.opencontainers.image.version" }}')"
[ "$IMAGE_VERSION" = "$VERSION" ] \
  || die "La imagen $APP_IMAGE declara versión '$IMAGE_VERSION' y VERSION es '$VERSION'."
IMAGE_REVISION="$(docker image inspect "$APP_IMAGE" --format '{{ index .Config.Labels "org.opencontainers.image.revision" }}' 2>/dev/null || true)"
if [ "$GIT_COMMIT" != "desconocido" ] && [ -n "$IMAGE_REVISION" ]; then
  case "$IMAGE_REVISION" in
    "$GIT_COMMIT"*) : ;;
    *) die "La imagen se construyó desde '$IMAGE_REVISION' y HEAD es '$GIT_COMMIT'." ;;
  esac
fi

# ---------------------------------------------------------------------------
# 4. Redespliegue
# ---------------------------------------------------------------------------
if grep -q '^ACC_IMAGE_TAG=' "$ENV_FILE"; then
  sed -i "s/^ACC_IMAGE_TAG=.*/ACC_IMAGE_TAG=$VERSION/" "$ENV_FILE"
else
  printf '\nACC_IMAGE_TAG=%s\n' "$VERSION" >> "$ENV_FILE"
fi
log "ACC_IMAGE_TAG=$VERSION fijado en $ENV_FILE."

log "Recreando contenedores ..."
"${COMPOSE[@]}" --env-file "$ENV_FILE" up -d --no-build

# ---------------------------------------------------------------------------
# 5. Verificación
# ---------------------------------------------------------------------------
CONTAINER_VERSION="$("${COMPOSE[@]}" --env-file "$ENV_FILE" exec -T app cat /app/VERSION 2>/dev/null | tr -d '[:space:]' || true)"
if [ "$CONTAINER_VERSION" != "$VERSION" ]; then
  die "El contenedor declara '$CONTAINER_VERSION' y se esperaba '$VERSION'. Revisa «docker compose logs app»."
fi

# La cabecera del CHANGELOG se reescribe solo cuando el despliegue ya está
# verificado, para no dejar un historial de una versión sin desplegar.
if [ "$BUMP_APPLIED" = "si" ] && grep -q '^## \[Sin publicar\]' CHANGELOG.md 2>/dev/null; then
  sed -i "s/^## \[Sin publicar\]/## [$VERSION] — $(date -u '+%Y-%m-%d')/" CHANGELOG.md
fi

log "Entorno de desarrollo actualizado a $VERSION (commit $GIT_COMMIT)."
cat <<EOF

  Imágenes : $APP_IMAGE_NAME:$VERSION, :$MAJOR_MINOR, :latest, :sha-$GIT_COMMIT
  Comprobación: la aplicación en marcha declara la versión $VERSION.
  Interfaz  : /sistema?tab=acerca-de debe mostrar $VERSION.
  Recordatorio: el paquete offline se genera con docker/export-images.sh.
  Si has usado --bump, revisa CHANGELOG.md y confirma los cambios de versión.

EOF
