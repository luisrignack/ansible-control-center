# Despliegue con Docker

Este despliegue publica **solo Nginx** (HTTP/HTTPS). La aplicación Flask corre
en una red interna con Gunicorn y no expone su puerto al exterior.

```
Navegador ──HTTPS(443)──> nginx ──HTTP(8000)──> app (Gunicorn)
                            │
                            └── /etc/nginx/certs (autofirmado o real)
```

---

## 1. Requisitos

- Docker Engine 24+ y Docker Compose v2.
- Acceso al registro de imágenes (`python:3.12-slim` y `nginx:1.27-alpine`,
  fijadas por digest en los Dockerfile).
- Puertos 80 y 443 libres (o cámbialos en `.env.docker`).

---

## 2. Puesta en marcha

```bash
# 1. Variables de entorno y secretos por fichero (M4)
cp .env.docker.example .env.docker
chmod 600 .env.docker
./docker/generate-secrets.sh       # crea secrets.d/ (0700, ficheros 0600)
sudo chown 10001:10001 secrets.d/acc_*  # la app corre como uid 10001
sudo chown -R 101:101 certs        # Nginx corre sin privilegios (uid 101)
# Edita .env.docker:
#   ACC_ALLOWED_NETWORKS    -> redes que puede administrar
#   TLS_CN / TLS_SAN        -> nombre o IP real de acceso
# No escribas ACC_SECRET_KEY ni ACC_ADMIN_PASSWORD en claro: se leen de secrets.d/

# 2. Construir y arrancar
docker compose --env-file .env.docker up -d --build

# 3. Estado
docker compose ps
docker compose logs -f app
```

Abre `https://localhost` (o la IP/nombre configurado). El certificado es
**autofirmado**: el navegador mostrará una advertencia que debes aceptar
manualmente.

> Si necesitas llevar el despliegue a otra PC, usa el empaquetado automático de
> la [sección 10](#10-llevar-el-despliegue-a-otra-pc-sin-registro).

> Con puertos personalizados (`ACC_HTTPS_PORT`) entra siempre por
> `https://host:<puerto>`: la redirección de HTTP a HTTPS no incluye el puerto
> no estándar.

### 2.1 Imágenes base según la ubicación de la red

Las imágenes base se piden a Docker Hub o al espejo corporativo según dónde
esté el equipo; los Dockerfile no cambian.

| Ubicación del equipo | Acceso a imágenes | Configuración |
|---|---|---|
| Red corporativa `etecsa.cu` (`172.17.x.x`) | Espejo interno `nexus.etecsa.cu:5000`; Docker Hub no resuelve | `PYTHON_IMAGE` y `NGINX_IMAGE` al espejo |
| Fuera de la red (WiFi con Internet) | Docker Hub directo | Variables sin definir o comentadas |

```bash
# .env.docker — solo dentro de la red corporativa (conserva el digest)
PYTHON_IMAGE=nexus.etecsa.cu:5000/library/python:3.12-slim@sha256:5b5fe805d367f8f5a359ded6ab2652b7f9a206453ee6ee789c0045ba6ec15016
NGINX_IMAGE=nexus.etecsa.cu:5000/library/nginx:1.27-alpine@sha256:65645c7bb6a0661892a8b03b89d0743208a18dd2f3f17a54ef4b76fb8e2f2a10
```

`docker compose --env-file .env.docker build` usa esas referencias en el
`FROM`. Sin las variables se mantienen las imágenes fijadas por digest de los
Dockerfile (`python:3.12-slim@sha256:…` y `nginx:1.27-alpine@sha256:…`); no
quites el digest al cambiar de registro.

Notas del espejo corporativo:

- `nexus.etecsa.cu` resuelve a `172.29.33.21` solo dentro de la red. El
  registro de imágenes es el puerto **5000** (el `:8443` es la interfaz de
  Nexus), no el 80/443.
- Usa el nombre `nexus.etecsa.cu:5000`, no la IP: el certificado solo tiene
  `DNS:nexus.etecsa.cu` y la conexión por IP falla con «certificate doesn't
  contain any IP SANs».
- Es un proxy de Docker Hub: el catálogo aparece vacío y las imágenes se
  descargan bajo demanda (`docker pull nexus.etecsa.cu:5000/library/python:3.12-slim`).
- Requiere `docker login nexus.etecsa.cu:5000` con la cuenta que entregue el
  área de infraestructura. **La contraseña no se guarda en el repositorio**;
  Docker la conserva en `~/.docker/config.json` del equipo.
- Fuera de la red corporativa el espejo no es alcanzable: comenta o borra esas
  variables para volver a Docker Hub.

El `apt-get` del Dockerfile sigue necesitando acceso a los repositorios de
Debian (o `APT_MIRROR` a un proxy interno) y `pip` resuelve con
`vendor/wheels`, `PIP_INDEX_URL` o su caché local.

> `APP_VERSION` y `APP_COMMIT` se escriben en las etiquetas OCI, que van antes
> del `apt-get`/`apk`: cada subida de versión invalida esas capas y obliga a
> descargar paquetes. En una red sin repositorios Debian/Alpine, reutiliza una
> imagen ya construida (`docker/export-images.sh --no-build` o
> `docker tag`) en lugar de reconstruirla.

### Certificado autofirmado

El contenedor de Nginx genera el certificado en el primer arranque dentro de
`./certs/`:

| Archivo | Contenido |
|---|---|
| `certs/fullchain.pem` | Certificado |
| `certs/privkey.pem` | Clave privada |

Ajusta `TLS_SAN` para que incluya la IP o el DNS de acceso:

```env
TLS_CN=acc.empresa.local
TLS_SAN=DNS:acc.empresa.local,IP:192.168.1.50
```

Para regenerarlo:

```bash
sudo rm -f certs/fullchain.pem certs/privkey.pem
docker compose --env-file .env.docker restart nginx
```

> El contenedor de Nginx corre como `nginx` (uid 101). El bind `./certs` debe
> pertenecer a ese uid (`sudo chown -R 101:101 certs`) para que pueda generar
> y leer los `.pem`; para regenerarlos hace falta `sudo` sobre el host.

> `ACC_HSTS=0` está puesto a propósito mientras el certificado sea
> autofirmado. Actívalo solo con un certificado real y un dominio estable.

---

## 3. Primer administrador

Si `secrets.d/acc_admin_password` tiene contenido y aún no existe ningún
usuario, el entrypoint crea el administrador al arrancar. La contraseña debe
tener al menos 12 caracteres y **solo se usa en el primer arranque**; después
los cambios de ese fichero no pisan la contraseña existente.

La aplicación admite `ACC_SECRET_KEY_FILE`, `ACC_PASSWORD_PEPPER_FILE`,
`ACC_ADMIN_PASSWORD_FILE`, `ACC_LDAP_BIND_PASSWORD_FILE` y
`ACC_AUDIT_KEY_FILE`. En Docker el compose base monta los secretos en
`/run/secrets` y apunta esas variables a los ficheros; las variables directas
se dejan vacías para que no aparezcan en `docker inspect`.

### 3.1 Secretos por fichero (por defecto en el compose base)

`docker-compose.yml` monta los secretos en `/run/secrets` y deja las variables
en claro vacías. El override `docker-compose.secrets.yml` se conserva
compatible para despliegues existentes, pero ya no hace falta incluirlo:

```bash
./docker/generate-secrets.sh      # crea secrets.d/ (0700, ficheros 0600)
sudo chown 10001:10001 secrets.d/acc_*   # legibles por la app (uid 10001)
docker compose --env-file .env.docker up -d
```

| Fichero | Variable que lo lee | Uso |
|---|---|---|
| `secrets.d/acc_secret_key` | `ACC_SECRET_KEY_FILE` | Clave de sesión de Flask |
| `secrets.d/acc_admin_password` | `ACC_ADMIN_PASSWORD_FILE` | Administrador del primer arranque |
| `secrets.d/acc_ldap_bind_password` | `ACC_LDAP_BIND_PASSWORD_FILE` | Bind LDAPS (vacío si no se usa) |

Notas:

- El script **no sobrescribe** ficheros existentes: se puede ejecutar en cada
  despliegue sin invalidar sesiones ni rotar contraseñas.
- Funciona **sin conexión**: solo usa `openssl` del sistema.
- Los Docker secrets de fichero de Compose conservan propietario y modo del
  host. Como la app corre como uid 10001, los ficheros deben pertenecer a
  `10001:10001` con modo `0600`; si no, el contenedor no podrá leerlos.
- `secrets.d/` está excluido por `.gitignore` y `.dockerignore`, así que nunca
  se versiona ni entra en la imagen.
- Si defines `secrets.d` en otra ruta, indica `ACC_SECRETS_FILES_DIR` en
  `.env.docker`; el compose la usa para los tres ficheros.
- La contraseña recién generada está en `secrets.d/acc_admin_password`; puedes
  rotarla después con `flask --app app init-admin`.

Para crearlo o rotarlo manualmente:

```bash
docker compose exec app flask --app app init-admin
```

Para comprobar cuántos usuarios hay:

```bash
docker compose exec app python -c \
  "from config import resolve_db_path; from models.user import User; \
   print(User.count(db_path=str(resolve_db_path())))"
```

---

## 4. Acceso SSH a los hosts

La app ejecuta Ansible desde el contenedor. Necesita:

- `sshpass` y `openssh-client` (ya incluidos en la imagen).
- Conectividad hacia los hosts (misma red/VPN).
- `known_hosts` con las claves de los hosts si
  `ACC_HOST_KEY_CHECKING=1` (valor por defecto).

Añade hosts al `known_hosts` persistente:

```bash
docker compose exec app sh -c \
  'ssh-keyscan 10.0.0.10 10.0.0.11 >> /home/acc/.ssh/known_hosts'
docker compose exec app chmod 600 /home/acc/.ssh/known_hosts
```

También puedes pasar las líneas al arrancar con `ACC_KNOWN_HOSTS`, indicar
otro fichero con `ACC_KNOWN_HOSTS_FILE`, o desactivar la verificación de forma
consciente:

```env
ACC_HOST_KEY_CHECKING=0
```

La app puede rellenar `known_hosts` con `ssh-keyscan`, pero está **desactivado
por defecto** porque aceptar una huella en el primer contacto debilita TOFU.
Actívalo solo en redes de gestión de confianza, preferiblemente con el perfil
de laboratorio en lugar de cambiar el `.env.docker` de producción:

```bash
docker compose -f docker-compose.yml -f docker-compose.lab.yml up -d
```

Ese perfil activa `ACC_SSH_HOST_KEYS_AUTO=1`. En producción, precarga huellas
verificadas con `flask --app app sync-known-hosts` o con `ssh-keyscan` revisado
manualmente. En un despliegue nuevo con el modo automático desactivado, el
primer lote fallará para los hosts que no estén en `known_hosts`: es el
comportamiento esperado (fail-closed).

Para una flota grande, `ACC_SSH_HOST_KEY_POLICY=accept-new` evita pre-registrar
cada huella: OpenSSH acepta y guarda la clave en el primer contacto sin
preguntar, pero sigue rechazando un host cuya clave haya cambiado. Es TOFU, así
que úsalo en la red de gestión o, preferiblemente, implanta certificados de
host firmados por una CA interna y una línea `@cert-authority` en
`known_hosts`.

Las contraseñas candidatas se guardan cifradas con `ansible-vault` en el volumen
`acc_secrets`. La contraseña maestra se introduce en la interfaz y no se
persiste. Los campos de contraseña maestra tampoco se autocompletan ni se
ofrecen a los gestores de contraseñas del navegador.

---

## 5. Volúmenes y copias de seguridad

| Volumen | Ruta | Contenido |
|---|---|---|
| `hora-admin_acc_data` | `/data` | SQLite, clave de sesión y pepper |
| `hora-admin_acc_secrets` | `/secrets` | Vault cifrado y temporales |
| `hora-admin_acc_scheduler_keys` | `/scheduler-keys` | Clave Fernet del planificador (M3) |
| `hora-admin_acc_logs` | `/logs` | Logs rotados |
| `hora-admin_acc_ssh` | `/home/acc/.ssh` | `known_hosts` |
| `./certs` (bind) | `/etc/nginx/certs` | Certificado TLS |
| `./certs-ca` (bind, solo lectura) | `/certs` | CA del directorio para LDAPS |

`./certs` y `./certs-ca` son **dos directorios distintos a propósito**:

- `./certs` lo escribe Nginx (que corre sin privilegios, uid 101) y contiene
  la clave privada TLS. Debe pertenecer a `101:101`, ser `0750` como máximo y
  la clave `0600`.
- `./certs-ca` solo lo lee la aplicación (uid 10001 en el contenedor) y
  contiene la CA pública de LDAPS. Recomendación simple y segura: `0755`
  con el `.pem` en `0644` (la CA es un certificado público). Si prefieres
  endurecer, `0750 root:10001` con el `.pem` en `0640 root:10001`: el
  grupo debe ser el del usuario de la aplicación. `root:root 0640` deja la
  CA ilegible para el contenedor y LDAPS falla dentro del handshake con
  «Permission denied» (incidente real de 2026-12-03).

Si ambos se mezclan en `./certs`, cualquier endurecimiento de permisos que
proteja la clave privada deja a la aplicación sin poder leer la CA y LDAPS
falla en producción. Para prepararlos:

```bash
sudo install -d -m 0750 -o 101 -g 101 certs
sudo install -d -m 0755 -o root -g root certs-ca
sudo install -m 0644 -o root -g root certs-ca/ca-etecsa.pem
python tools/check_permissions.py    # verifica modos y avisa si no coinciden
```

### 5.1 Clave del planificador y rotación (M3)

La clave Fernet que cifra las credenciales de las programaciones vive en un
volumen propio, `/scheduler-keys` (`hora-admin_acc_scheduler_keys`), fuera de
`/secrets`. Se puede inyectar una clave externa con `ACC_SCHEDULER_KEY` o
`ACC_SCHEDULER_KEY_FILE`.

Para rotarla y recifrar las programaciones existentes:

```bash
docker compose --env-file .env.docker exec app flask --app app scheduler-rotate-key
```

La rotación descifra primero todas las credenciales con la clave vigente y solo
entonces escribe la nueva; si algún token no se puede descifrar, no modifica
nada. Conserva la clave anterior como respaldo temporal durante la operación.
Incluye el volumen `hora-admin_acc_scheduler_keys` en las copias de seguridad.


Copia de seguridad de SQLite, del vault y de la clave del planificador:

```bash
docker compose stop app
docker run --rm --user 0:0 \
  -v hora-admin_acc_data:/data:ro \
  -v hora-admin_acc_secrets:/secrets:ro \
  -v hora-admin_acc_scheduler_keys:/scheduler-keys:ro \
  -v "$PWD/backup:/backup" \
  --entrypoint tar "ansible-control-center:$(cat VERSION)" \
  czf /backup/ansible-control-center-$(date +%F).tgz -C / data secrets scheduler-keys
docker compose start app
```

Detén la app antes de copiar SQLite en caliente para no arrastrar un WAL
inconsistente.

---

## 6. Actualizar

```bash
git pull
# Comprueba VERSION y actualiza ACC_IMAGE_TAG en .env.docker
docker compose --env-file .env.docker build --pull
docker compose --env-file .env.docker up -d
```

Las migraciones de SQLite se aplican solas al arrancar. Haz copia de seguridad
antes de actualizar entre versiones.

### 6.1 Entorno de desarrollo

En el equipo de desarrollo, `docker/actualizar-desarrollo.sh` hace los pasos
anteriores y verifica el resultado:

```bash
./docker/actualizar-desarrollo.sh            # usa VERSION tal cual
./docker/actualizar-desarrollo.sh --bump patch
./docker/actualizar-desarrollo.sh --no-build  # solo etiqueta y recrea
```

`--bump` sube `VERSION` (`patch`, `minor` o `major`), actualiza las referencias
de versión del README y de esta guía, y convierte la sección «Sin publicar» del
CHANGELOG en la versión nueva. El script construye las imágenes, las etiqueta
con la versión exacta, la minor, `latest` y `sha-<commit>`, fija `ACC_IMAGE_TAG`
en `.env.docker`, recrea los contenedores y comprueba que la aplicación en
marcha declara esa versión. No genera el paquete offline: eso es
`docker/export-images.sh`.

---

## 7. Certificado real

1. Coloca el certificado y la clave en `./certs/`:
   - `certs/fullchain.pem`
   - `certs/privkey.pem`
2. Asegura el propietario para el Nginx sin privilegios:
   `sudo chown -R 101:101 certs && sudo chmod 600 certs/privkey.pem`.
3. Ajusta `TLS_CN`/`TLS_SAN` a tu dominio si hace falta.
4. Reinicia Nginx:

```bash
docker compose restart nginx
```

El script solo genera un certificado si faltan los archivos, así que no
sobrescribe los reales. Cuando el certificado sea de confianza, activa HSTS:

```env
ACC_HSTS=1
```

---

## 8. Operación y diagnóstico

```bash
# Salud de la app y de Nginx
curl -fk https://localhost/healthz

# Logs
docker compose logs -f app nginx

# Shell en el contenedor
docker compose exec app sh

# Reconciliar lotes huérfanos manualmente
docker compose exec app flask --app app reconcile-batches
```

| Síntoma | Causa probable | Solución |
|---|---|---|
| `403 Forbidden` al construir | Registro Docker bloqueado o sin login | Configura un mirror o `docker login` |
| `pull access denied` o límite de pulls | Límite anónimo de Docker Hub | Autentica con `docker login` y repite |
| `image not found` con `--no-build` | El `.tar` no se cargó o es de otra etiqueta | `docker load -i imagenes/ansible-control-center-images.tar` |
| Nginx no arranca | Certificado ausente/corrupto o `./certs` no pertenece a uid 101 | Ejecuta `sudo chown -R 101:101 certs`, borra `certs/*.pem` y reinicia nginx |
| `permission denied` en `/data` | Volumen con propietario incorrecto | Recrea el volumen o ajusta UID 10001 |
| Ansible no conecta | `known_hosts` vacío o red | Añade claves o revisa `HOST_KEY_CHECKING` |
| Progreso SSE se corta | Proxy/timeout | El timeout de Nginx es 360 s; revisa la red intermedia |

---

## 9. Notas de seguridad

- Solo Nginx publica puertos; la app no es accesible directamente.
- `ACC_COOKIE_SECURE=1` y `ACC_TRUST_PROXY=1` ya están fijados.
- Usa `ACC_ALLOWED_NETWORKS` para limitar los destinos.
- Mantén `ACC_DRY_RUN=1` hasta validar el laboratorio.
- El certificado autofirmado **no protege frente a un atacante en la red**:
  solo cifra el tráfico. Sustitúyelo por uno de una CA de confianza.
- No publiques `.env.docker`, `certs/privkey.pem` ni los volúmenes de secretos.

---

## 10. Llevar el despliegue a otra PC sin registro

Si la PC de destino no tiene acceso a Docker Hub (o no quieres publicar las
imágenes), empaqueta todo en el origen:

```bash
./docker/export-images.sh              # construye si hace falta
# ./docker/export-images.sh --build    # fuerza la reconstrucción con --pull
# ./docker/export-images.sh --no-build # usa las imágenes locales
# ./docker/export-images.sh --allow-dirty  # empaqueta cambios sin confirmar
```

El script se niega a empaquetar si el árbol tiene cambios sin confirmar (salvo
`--allow-dirty`) y comprueba que la imagen declara la misma versión y commit
que `VERSION`/`HEAD`, para no repetir el fallo de un tar con imágenes viejas.

El script deja una carpeta autocontenida (ignorada por git) en
`dist/hora-admin-despliegue/`, con los documentos numerados por orden
de lectura:

| Ruta | Contenido |
|---|---|
| `imagenes/ansible-control-center-images.tar` | Imágenes `ansible-control-center` y `ansible-control-center-nginx` |
| `imagenes/03-INFORMACION-IMAGENES.txt` | Arquitectura, fecha y digests de las imágenes |
| `docker-compose.yml` | Stack App + Nginx con TLS |
| `.env.docker.example` | Plantilla de configuración |
| `certs/` | Vacío; el certificado se genera al arrancar |
| `certs-ca/` | CA pública del directorio para LDAPS (`LEEME.txt`) |
| `herramientas/generate-secrets.sh` | Genera `secrets.d/` por fichero (M4) |
| `herramientas/respaldo-datos.sh` | Respaldo de volúmenes y configuración para migrar |
| `herramientas/restaurar-datos.sh` | Restauración en la PC destino |
| `herramientas/verificar-despliegue.sh` | Comprobación de imágenes, config y `/healthz` |
| `docker/` | Entrypoint, configuración de Nginx y el propio script |
| `Dockerfile` | Solo para reconstruir; no se usa con `--no-build` |
| `02-GUIA-COMPLETA-DESPLIEGUE.md` | Guía completa, autocontenida |
| `04-CHECKLIST-PRODUCCION.md` | Checklist de paso a producción |
| `01-INICIO-RAPIDO.txt` | Pasos mínimos (punto de entrada) |
| `sha256sums.txt` | Integridad de todo el paquete |

Copia esa carpeta a la PC de destino y allí:

```bash
sha256sum -c sha256sums.txt
docker load -i imagenes/ansible-control-center-images.tar
cp .env.docker.example .env.docker   # ajusta ACC_ALLOWED_NETWORKS, TLS_CN y TLS_SAN
./herramientas/generate-secrets.sh   # crea secrets.d/ con la clave y la contraseña inicial
sudo chown 10001:10001 secrets.d/acc_*  # legibles por la app (uid 10001)
sudo chown -R 101:101 certs          # propietario requerido por Nginx sin privilegios
docker compose --env-file .env.docker up -d --no-build
curl -fk https://localhost/healthz
```

No hace falta el código fuente: `--no-build` no lee el `Dockerfile`, así que el
paquete funciona aunque falten `app.py`, `models/` o `services/`.

Las imágenes deben ser para la misma arquitectura que la PC de destino.
Comprueba con:

```bash
docker image inspect "ansible-control-center:$(cat VERSION)" --format '{{.Os}}/{{.Architecture}}'
```

Si no coincide, construye en el origen con `--platform linux/amd64` (o
`linux/arm64`) y carga ese mismo paquete en el destino.

> El primer arranque genera el certificado autofirmado y aplica las migraciones
> de SQLite. No copies volúmenes de otra instalación salvo que quieras restaurar
> sus datos.

Alternativa manual, si prefieres no usar el script:

```bash
VERSION="$(cat VERSION)"
REVISION="$(git rev-parse HEAD)"
docker build -f Dockerfile \
  --label org.opencontainers.image.version="$VERSION" \
  --label org.opencontainers.image.revision="$REVISION" \
  -t "ansible-control-center:$VERSION" .
docker build -f docker/nginx/Dockerfile \
  --label org.opencontainers.image.version="$VERSION" \
  --label org.opencontainers.image.revision="$REVISION" \
  -t "ansible-control-center-nginx:$VERSION" docker/nginx
docker tag "ansible-control-center:$VERSION" ansible-control-center:latest
docker save \
  "ansible-control-center:$VERSION" ansible-control-center:latest \
  "ansible-control-center-nginx:$VERSION" ansible-control-center-nginx:latest \
  -o ansible-control-center-images.tar
```

---

## 11. Versiones e imágenes

La versión vive en `VERSION` y se aplica con SemVer. El script de exportación
etiqueta cada release así:

| Tag | Uso |
|---|---|
| `ansible-control-center:0.9.35` | Versión exacta; la usa el paquete offline |
| `ansible-control-center:0.9` | Alias de la minor |
| `ansible-control-center:latest` | Alias de consulta; no usar para desplegar |
| `ansible-control-center:sha-<commit>` | Trazabilidad al commit exacto |

La versión y el commit se aplican como labels OCI (`--label`), no como build
args: un build arg cambia el entorno de la capa de `apt`/`apk` y cada versión
obligaría a descargar paquetes, lo que impide reconstruir sin Internet. El
commit llega al contenedor como `ACC_BUILD_COMMIT` (definido en
`docker-compose.yml`), que alimenta `/sistema?tab=acerca-de`.
El paquete offline fija `ACC_IMAGE_TAG` a la versión exacta en
`.env.docker.example`; no lo cambies por `latest` en producción.

