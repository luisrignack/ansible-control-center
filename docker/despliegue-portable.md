# Despliegue de Plataforma de automatización de tareas en otra PC (Docker)

Guía autocontenida para instalar Plataforma de automatización de tareas en un equipo **sin el código
fuente** y **sin acceso a Docker Hub**. Solo necesitas esta carpeta.

**Orden de lectura del paquete**: `01-INICIO-RAPIDO.txt` (pasos mínimos) →
`02-GUIA-COMPLETA-DESPLIEGUE.md` (este documento, amplía cada paso) →
`04-CHECKLIST-PRODUCCION.md` (lista de comprobación) →
`imagenes/03-INFORMACION-IMAGENES.txt` (metadatos de las imágenes).
Este archivo sustituye al antiguo `DESPLIEGUE.md` y ya no repite los pasos
rápidos; para la arrancada resume mira `01`.

```
Navegador ──HTTPS(443)──> nginx ──HTTP(8000)──> app (Gunicorn)
                            │
                            └── ./certs (autofirmado o real)
```

---

## 1. Contenido de la carpeta

| Ruta | Contenido |
|---|---|
| `01-INICIO-RAPIDO.txt` | Los 5 pasos mínimos (empieza aquí) |
| `02-GUIA-COMPLETA-DESPLIEGUE.md` | Esta guía |
| `imagenes/ansible-control-center-images.tar` | Imágenes `ansible-control-center` (app) y `ansible-control-center-nginx` |
| `imagenes/03-INFORMACION-IMAGENES.txt` | Arquitectura, fecha de empaquetado y digests |
| `docker-compose.yml` | Stack: app Flask + Nginx con TLS |
| `.env.docker.example` | Plantilla de configuración (copiar a `.env.docker`) |
| `VERSION` | Versión exacta del paquete; también fija `ACC_IMAGE_TAG` |
| `certs/` | Vacío; el certificado autofirmado se genera aquí al arrancar |
| `certs-ca/` | CA pública del directorio para LDAPS (opcional) |
| `herramientas/generate-secrets.sh` | Genera `secrets.d/` con los secretos por fichero |
| `herramientas/respaldo-datos.sh` | Exporta volúmenes y configuración para migrar |
| `herramientas/restaurar-datos.sh` | Restaura los volúmenes en la PC destino |
| `herramientas/verificar-despliegue.sh` | Comprueba imágenes, configuración y `/healthz` |
| `docker/` | Entrypoint y configuración de Nginx (ya dentro de la imagen) |
| `Dockerfile` | Referencia de la imagen; no se usa con `--no-build` (reconstruir requiere el código fuente y Docker Hub) |
| `04-CHECKLIST-PRODUCCION.md` | Lista de comprobación de paso a producción |
| `sha256sums.txt` | Sumas SHA-256 para comprobar la integridad del paquete |

---

## 2. Requisitos en la PC de destino

- Docker Engine 24+ y Docker Compose v2 (`docker compose version`).
- Docker habilitado al arranque (`sudo systemctl enable --now docker`).
- Puertos 80 y 443 libres (o cámbialos, ver §4).
- Arquitectura coincidente con la imagen
  (`imagenes/03-INFORMACION-IMAGENES.txt`).
- Conectividad del contenedor `app` hacia los equipos objetivo (misma red o
  VPN) y salida SSH (22/tcp) para Linux.
- Para estaciones Windows: WinRM accesible (**5986/tcp con HTTPS**, el valor
  por defecto; 5985/tcp con HTTP solo en laboratorio) y una cuenta con
  permisos de administrador local. `pywinrm` ya está incluido en la imagen.
- Las conexiones son **salientes**: en la PC de destino solo hay que publicar
  80/443 para la interfaz; no se abren puertos hacia los equipos objetivo.

Comprueba la arquitectura:

```bash
docker info --format '{{.Architecture}}'
cat imagenes/03-INFORMACION-IMAGENES.txt
```

---

## 3. Instalación en 5 pasos

```bash
# 0. Comprobar integridad (opcional)
sha256sum -c sha256sums.txt

# 1. Cargar las imágenes
docker load -i imagenes/ansible-control-center-images.tar

# 2. Crear la configuración y los secretos por fichero (M4)
cp .env.docker.example .env.docker
chmod 600 .env.docker
./herramientas/generate-secrets.sh   # crea secrets.d/ (0700, ficheros 0600)
sudo chown 10001:10001 secrets.d/acc_*  # legibles por la app (uid 10001)
sudo chown -R 101:101 certs          # Nginx corre sin privilegios (uid 101)

# 3. Editar .env.docker
#    ACC_IMAGE_TAG ya viene fijado a la versión exacta del paquete
#    (por ejemplo 0.9.24); no lo cambies por latest en producción.
#    ACC_ENV=production
#    ACC_ALLOWED_NETWORKS=<redes que puede administrar, p. ej. 10.0.0.0/8>
#    TLS_CN / TLS_SAN=<nombre o IP real de acceso>
#    No escribas ACC_SECRET_KEY ni ACC_ADMIN_PASSWORD en claro: se leen de
#    secrets.d/ (acc_secret_key y acc_admin_password).

# 4. Arrancar (sin reconstruir: no hace falta el código)
docker compose --env-file .env.docker up -d --no-build

# 5. Comprobar
docker compose ps
curl -fk https://localhost/healthz
./herramientas/verificar-despliegue.sh
```

`verificar-despliegue.sh` comprueba la arquitectura, la versión de la imagen,
las sumas del paquete, la configuración de producción, los secretos por
fichero, el propietario de `certs/`, el estado de los contenedores y
`/healthz`. Devuelve un código de error si algo obligatorio falla. Puedes
ejecutarlo antes de arrancar (avisa de lo que falta) y después de arrancar
(valida el servicio).

Abre `https://localhost` (o el nombre/IP configurado) e inicia sesión con
`ACC_ADMIN_USERNAME` / la contraseña de `secrets.d/acc_admin_password`:

```bash
cat secrets.d/acc_admin_password
```

> Con `ACC_ENV=production` (valor por defecto) la aplicación **no arranca** si
> `ACC_ALLOWED_NETWORKS` está vacía. Es una protección deliberada: indica qué
> redes puede administrar. Si solo quieres probar en local, usa
> `ACC_ENV=development`.

El certificado es **autofirmado**: el navegador mostrará una advertencia que
hay que aceptar una vez. `curl` necesita `-k` (o `--cacert certs/fullchain.pem`).

---

## 4. Configuración (`env.docker`)

| Variable | Por defecto | Descripción |
|---|---|---|
| `ACC_SECRETS_FILES_DIR` | `./secrets.d` | Directorio de los secretos que monta `docker-compose.yml` |
| `ACC_SECRET_KEY` / `_FILE` | `secrets.d/acc_secret_key` | **Obligatoria.** Clave de sesión Flask (el compose base usa `_FILE`) |
| `ACC_ENV` | `production` | `production` activa las validaciones de seguridad (allowlist, clave y SSH) |
| `ACC_ADMIN_USERNAME` | `admin` | Usuario inicial |
| `ACC_ADMIN_PASSWORD` / `_FILE` | `secrets.d/acc_admin_password` | Contraseña inicial (≥ 12 caracteres). Solo se usa si aún no hay usuarios |
| `ACC_AUDIT_KEY` / `_FILE` | derivada de la sesión | Clave dedicada opcional para firmar checkpoints de auditoría (L4) |
| `ACC_DRY_RUN` | `1` | Modo simulación inicial. Después se controla en **Sistema → Ajustes** |
| `ACC_HOST_KEY_CHECKING` | `1` | Verificación estricta de clave SSH |
| `ACC_SSH_HOST_KEY_POLICY` | `strict` | `strict` exige la huella registrada; `accept-new` la registra en el primer contacto y rechaza cambios de clave |
| `ACC_ALLOWED_NETWORKS` | — | **Obligatoria con `ACC_ENV=production`.** Allowlist de redes destino, p. ej. `10.0.0.0/8,192.168.1.0/24` |
| `ACC_HSTS` | `0` | Déjalo en `0` con certificado autofirmado |
| `ACC_HTTP_PORT` | `80` | Puerto HTTP publicado por Nginx (redirige a HTTPS) |
| `ACC_HTTPS_PORT` | `443` | Puerto HTTPS publicado por Nginx |
| `TLS_CN` | `localhost` | Common Name del certificado |
| `TLS_SAN` | `DNS:localhost,IP:127.0.0.1` | Nombres/IPs válidos del certificado |
| `TLS_DAYS` | `825` | Validez del certificado en días |
| `ACC_LDAP_ENABLED` | `0` | Estado **inicial** del acceso por LDAPS; después se conmuta en la web (`/usuarios`, solo admin local) |
| `ACC_LDAP_URL` | `ldaps://ldap.example.local:636` | URL del directorio corporativo (ajusta el dominio) |
| `ACC_LDAP_BIND_DN` | `uid=rouser,ou=Special Users,dc=example,dc=local` | Usuario de solo lectura para buscar |
| `ACC_LDAP_BIND_PASSWORD` / `_FILE` | `secrets.d/acc_ldap_bind_password` | Contraseña del bind (en el compose base se lee por `_FILE`) |
| `ACC_LDAP_USER_BASE` | `ou=people,dc=example,dc=local` | Base de búsqueda de usuarios |
| `ACC_LDAP_USER_FILTER` | `(objectClass=person)` | Filtro de búsqueda |
| `ACC_LDAP_USER_SCOPE` | `onelevel` | `onelevel` o `subtree` |
| `ACC_LDAP_USERNAME_ATTR` | `uid` | Atributo que contiene el nombre de usuario |
| `ACC_LDAP_TLS_VERIFY` | `1` | Validar el certificado TLS del directorio |
| `ACC_LDAP_TLS_CA_FILE` | CA del sistema | Archivo de la CA del directorio (monta el CRT) |
| `ACC_LDAP_DEFAULT_ROLE` | `viewer` | Rol de la cuenta en el primer login corporativo |

> Si cambias `ACC_HTTPS_PORT`, entra siempre por
> `https://host:<puerto>`: la redirección de HTTP a HTTPS no arrastra el puerto
> no estándar.

### Variables operativas adicionales

| Variable | Por defecto | Descripción |
|---|---|---|
| `ACC_BATCH_TIME_BUDGET` | `3600` | Presupuesto de tiempo por lote (segundos); los hosts pendientes quedan `skipped` |
| `ACC_RECOVERY_STALE_MINUTES` | `15` | Minutos sin actividad para considerar huérfana una tarea o lote |
| `ACC_APPROVAL_TTL_MINUTES` | `30` | Vigencia de una aprobación de tarea destructiva |
| `ACC_PLAYBOOK_TIMEOUT` | `300` | Timeout por playbook (segundos) |
| `ACC_MAX_HOSTS` | `256` | Máximo de hosts por operación |
| `ACC_WINRM_PORT` | `5986` | Puerto WinRM (HTTPS); 5985 queda para laboratorio |
| `ACC_WINRM_ALLOW_INSECURE` | `0` | Permite 5985/`basic`/`ignore` en producción (solo laboratorio) |
| `ACC_WINRM_TRANSPORT` | `ntlm` | `ntlm`, `basic` o `credssp` |
| `ACC_WINRM_SERVER_CERT_VALIDATION` | `validate` | Validación del certificado WinRM; no lo desactives en producción |
| `ACC_REQUEST_METRICS` | `1` | Métricas de rendimiento en `/metricas` (solo admin) |
| `ACC_SLOW_REQUEST_MS` | `1000` | Umbral de petición lenta para el log |

El resto de parámetros (timeouts de red, NTP, retención, notificaciones SMTP)
están comentados en `.env.docker.example` o en `docker-compose.yml`.

Ajusta `TLS_CN`/`TLS_SAN` antes del primer arranque para que el certificado
cubra el nombre o IP reales:

```env
TLS_CN=acc.empresa.local
TLS_SAN=DNS:acc.empresa.local,IP:192.168.1.50
```

Las variables de esta guía ya están mapeadas en `docker-compose.yml`, así que
basta definirlas en `.env.docker`. Para cualquier otro parámetro de `config.py`
que no aparezca, añádelo a `environment:` del compose (o usa un
`docker-compose.override.yml`) y recrea el contenedor.

### Acceso por directorio (LDAPS, opcional)

La app autentica con la cuenta corporativa además del admin local. El
**admin local siempre entra igual** y es quien otorga roles: los usuarios
LDAPS entran con rol `viewer` en su primer login y deben ser promovidos a
`operator`/`admin` desde la vista **Usuarios** de la aplicación.

1. Contraseña del binding de solo lectura en
   `secrets.d/acc_ldap_bind_password` (nunca en `.env.docker` en claro):

   ```bash
   printf '%s\n' 'contraseña-del-rouser' | sudo tee secrets.d/acc_ldap_bind_password >/dev/null
   sudo chown 10001:10001 secrets.d/acc_ldap_bind_password
   sudo chmod 600 secrets.d/acc_ldap_bind_password
   ```

   El compose base la monta en `/run/secrets/acc_ldap_bind_password` y la
   aplicación la lee con `ACC_LDAP_BIND_PASSWORD_FILE`.

2. Certificado de la CA del directorio (si TLS con CA propia) en
   `certs-ca/` del paquete. Se monta como `/certs` (solo lectura) y no
   necesita permisos especiales en el host:

   ```bash
   cp ca-etecsa.pem certs-ca/
   ```

3. En `.env.docker` descomenta el bloque `ACC_LDAP_*` (URL del directorio,
   bind DN, base de búsqueda, `ACC_LDAP_TLS_CA_FILE=/certs/ca-etecsa.pem`).
   La contraseña del bind ya se monta desde `secrets.d/`; todas las variables
   están mapeadas en el `docker-compose.yml` del paquete.

4. `docker compose --env-file .env.docker up -d` y, en la web:
   **Usuarios → “Activar acceso LDAPS”** (solo lo ve y lo usa el admin
   local; un usuario LDAP promovido a admin no puede conmutar el acceso).
   Al activar, la app **prueba el bind del directorio en ese momento**: si
   el servidor no acepta la conexión (URL, bind, contraseña o CA mal
   puestos, o firewall), el interruptor se queda en OFF con el motivo en
   pantalla. El estado queda en la base de datos: los cambios posteriores
   no requieren reiniciar el contenedor. Comprueba con el badge
   “LDAPS activo” de la misma vista.

> Requisito de red: el contenedor `app` debe alcanzar el puerto **636** del
> servidor LDAPS. Si el firewall lo bloquea, el login corporativo mostrará
> “Servidor LDAP no disponible”; el admin local sigue entrando con
> normalidad.

### Cuentas locales y roles

En **Usuarios** (`/usuarios`, solo `admin`) se gestionan las cuentas locales
además de las corporativas:

- **Crear**: «Nuevo usuario local» pide usuario, contraseña, confirmación, rol
  y estado inicial. El nombre admite letras, números, punto, guion, guion bajo
  o `@`, sin espacios, y no puede repetir una cuenta existente. La contraseña
  debe tener al menos `ACC_ADMIN_PASSWORD_MIN_LENGTH` caracteres (12 por
  defecto).
- **Cambiar contraseña**: botón «Contraseña» de la fila. Sustituye el hash,
  desbloquea la cuenta si estaba bloqueada por intentos fallidos y no cierra
  las sesiones ya abiertas.
- **Eliminar**: botón «Eliminar», escribiendo el nombre exacto para confirmar.
  Sus programaciones y grupos privados de inventario pasan al administrador que
  ejecuta el borrado, nunca a todos los usuarios.
- **LDAPS**: no tienen contraseña local ni se eliminan desde la aplicación. Su
  contraseña se cambia en el directorio y, para bloquear el acceso, se usa
  «Desactivar». El sistema impide eliminar, desactivar o retirar el rol a la
  última cuenta de administración **local** activa.

El alta, el cambio de contraseña y la baja quedan registrados en `/audit`
como `local_user_created`, `password_changed` y `local_user_deleted`.

---

## 5. Certificado

El contenedor de Nginx genera el par en el primer arranque:

| Archivo | Contenido |
|---|---|
| `certs/fullchain.pem` | Certificado |
| `certs/privkey.pem` | Clave privada |

Para regenerarlo (Nginx corre sin privilegios, uid 101, y escribe en
`certs/`):

```bash
sudo chown -R 101:101 certs
sudo rm -f certs/fullchain.pem certs/privkey.pem
docker compose --env-file .env.docker restart nginx
```

Para usar un certificado real: coloca `fullchain.pem` y `privkey.pem` en
`certs/`, ejecuta `sudo chown -R 101:101 certs` y reinicia Nginx. El script no
sobrescribe archivos existentes; deja `privkey.pem` en `0600`.
Cuando el certificado sea de confianza, activa HSTS:

```env
ACC_HSTS=1
```

---

## 6. Acceso a los equipos objetivo (SSH y WinRM)

La app ejecuta Ansible desde el contenedor. Necesita `known_hosts` con las
claves de los hosts si `ACC_HOST_KEY_CHECKING=1`. El `docker-compose.yml`
incluido deja `ACC_SSH_HOST_KEYS_AUTO=0`: la verificación estricta es el
valor seguro y no acepta huellas al primer contacto. Para poblar el volumen
`acc_ssh`, precarga las huellas verificadas fuera de banda o usa
`ssh-keyscan` de forma consciente:

```bash
# Opción TOFU (acepta la huella del primer contacto; red de gestión de confianza)
docker compose exec app flask --app app sync-known-hosts

# Opción verificada: añade líneas conocidas de antemano
docker compose exec app sh -c \
  'cat >> /home/acc/.ssh/known_hosts' < known_hosts_verificado
docker compose exec app chmod 600 /home/acc/.ssh/known_hosts
```

También puedes pasar las líneas al arrancar con `ACC_KNOWN_HOSTS` o indicar
otro fichero con `ACC_KNOWN_HOSTS_FILE`. Si activas
`ACC_SSH_HOST_KEYS_AUTO=1`, antes de cada lote se añaden las huellas que
falten, incluidas las IPs nuevas: úsalo solo en redes de gestión de confianza.
No desactives `ACC_HOST_KEY_CHECKING` en producción.

Si no quieres pre-registrar cientos de huellas, `ACC_SSH_HOST_KEY_POLICY=accept-new`
hace que OpenSSH acepte y guarde la clave en el primer contacto, sin prompt,
pero siga rechazando un host cuya clave haya cambiado. Es TOFU: úsalo en la
red de gestión o implanta certificados de host con una CA interna.

```env
ACC_SSH_HOST_KEY_POLICY=accept-new
```

### Estaciones Windows (WinRM)

Las estaciones Windows se administran por WinRM con las credenciales que se
introducen en la ejecución. En cada estación:

1. Habilita WinRM (`winrm quickconfig` o la política corporativa equivalente).
2. Permite el puerto en el firewall: **5986/tcp** con HTTPS (recomendado);
   **5985/tcp** con HTTP solo en una red de laboratorio aislada.
3. Usa una cuenta con permisos de administrador local. Con `ntlm` suele
   bastar; `basic` puede requerir `LocalAccountTokenFilterPolicy` en equipos
   fuera de dominio.

Valores por defecto en el contenedor:

```env
ACC_WINRM_PORT=5986
ACC_WINRM_TRANSPORT=ntlm
ACC_WINRM_SERVER_CERT_VALIDATION=validate
```

Con `ACC_ENV=production`, el arranque falla si se usa 5985, el transporte
`basic` o `ignore` sin definir `ACC_WINRM_ALLOW_INSECURE=1`.

No desactives la validación del certificado WinRM en producción. Si usas
5986 con certificado autofirmado, instala la CA correspondiente en el
contenedor o usa un certificado de confianza; evita
`ACC_WINRM_SERVER_CERT_VALIDATION=ignore` salvo en laboratorio aislado.

---

## 7. Datos, volúmenes y copias de seguridad

| Volumen | Ruta | Contenido |
|---|---|---|
| `hora-admin_acc_data` | `/data` | SQLite, clave de sesión y pepper |
| `hora-admin_acc_secrets` | `/secrets` | Vault cifrado (`ansible-vault`) |
| `hora-admin_acc_scheduler_keys` | `/scheduler-keys` | Clave Fernet del planificador (M3) |
| `hora-admin_acc_logs` | `/logs` | Logs rotados |
| `hora-admin_acc_ssh` | `/home/acc/.ssh` | `known_hosts` |
| `./certs` (bind) | `/etc/nginx/certs` | Certificado TLS (propietario uid 101) |
| `./certs-ca` (bind) | `/certs` | CA pública para LDAPS (solo lectura) |

### 7.1 Copia de seguridad

El script detiene `app` para no copiar un WAL de SQLite a medias y vuelve a
arrancarla al terminar:

```bash
./herramientas/respaldo-datos.sh
# respaldo/<fecha>/datos.tgz          data + secrets + scheduler-keys + ssh
# respaldo/<fecha>/configuracion.tgz  .env.docker + secrets.d + certs + certs-ca
# respaldo/<fecha>/MANIFIESTO.txt     versión, imagen y commit
```

Guarda la carpeta `respaldo/` cifrada y con permisos `0600`: contiene el
vault, el pepper, secretos LDAPS y la clave del planificador.

### 7.2 Migrar los datos a otra PC

En la **PC de origen**, con el paquete antiguo:

```bash
./herramientas/respaldo-datos.sh
```

Copia el paquete nuevo **y** la carpeta `respaldo/` a la PC destino. Allí:

```bash
# 1) Configuración y certificados
tar xzf respaldo/<fecha>/configuracion.tgz -C .
chmod 600 .env.docker secrets.d/* && chmod 700 secrets.d
sudo chown 10001:10001 secrets.d/acc_*
sudo chown -R 101:101 certs

# 2) Datos (data, secrets, scheduler-keys y ssh)
./herramientas/restaurar-datos.sh respaldo/<fecha>/datos.tgz

# 3) Si el destino ya tenía datos y quieres sustituirlos por completo
./herramientas/restaurar-datos.sh --limpiar respaldo/<fecha>/datos.tgz

# 4) Verifica
./herramientas/verificar-despliegue.sh
```

Requisitos para que la restauración sea válida:

- La contraseña maestra del vault debe ser la misma que en origen.
- El usuario administrador local se conserva en `data/acc.db`.
- `known_hosts` se conserva en `ssh/`; si cambian las IPs, vuelve a
  sincronizarlo (guía 02, §6).
- El certificado TLS se restaura desde `configuracion.tgz`; si la PC destino
  tiene otro nombre/IP, ajusta `TLS_CN`/`TLS_SAN` y regenera el certificado.
- No ejecutes `docker compose down -v`: **borra** los volúmenes.

---

## 8. Actualizar a un paquete nuevo

```bash
./herramientas/respaldo-datos.sh        # imprescindible antes de actualizar
docker compose --env-file .env.docker down   # conserva los volúmenes
# copia el nuevo contenido del paquete sobre esta carpeta
docker load -i imagenes/ansible-control-center-images.tar
# actualiza ACC_IMAGE_TAG en .env.docker con la versión del nuevo VERSION
docker compose --env-file .env.docker up -d --no-build
./herramientas/verificar-despliegue.sh
```

Comprueba la versión antes y después:

```bash
cat VERSION
curl -fk https://localhost/acerca-de    # tras iniciar sesión
```

Las migraciones de SQLite se aplican solas al arrancar y son no destructivas.
Haz copia de seguridad antes de actualizar. Para volver a la versión anterior,
restaura el `VERSION`/`ACC_IMAGE_TAG` y las imágenes del paquete previo; los
volúmenes se conservan mientras no uses `down -v`.

---

## 9. Operación y diagnóstico

```bash
curl -fk https://localhost/healthz         # salud a través de Nginx
docker compose ps                          # estado y healthchecks
docker compose logs -f app nginx           # logs
docker compose exec app sh                 # shell en el contenedor
docker compose exec app flask --app app reconcile-batches   # lotes huérfanos
```

Vistas útiles de la interfaz (según rol):

| Vista | Uso |
|---|---|
| `/inventario` | Grupos con nombre, descripción e IPs, rangos o CIDR |
| `/programaciones` | Ejecuciones únicas, diarias o semanales |
| `/solicitudes` | Solicitudes propias y bandeja de aprobación (pestañas) |
| `/credenciales` | Contraseñas candidatas y bóveda cifrada |
| `/usuarios` | Cuentas locales (alta, contraseña, baja), roles y acceso corporativo LDAPS (solo admin local para el interruptor) |
| `/ejecuciones` | Lotes en curso e historial, con exportación y borrado (admin) |
| `/sistema` | Auditoría, rendimiento, ajustes y «Acerca de» (pestañas) |
| `/cuenta` | Identidad, rol y preferencias del usuario |

| Síntoma | Causa probable | Solución |
|---|---|---|
| `RuntimeError: Configuración insegura` | `ACC_ENV=production` sin secretos o sin allowlist | Ejecuta `./herramientas/generate-secrets.sh` y define `ACC_ALLOWED_NETWORKS` en `.env.docker` |
| El contenedor reinicia en bucle | `docker compose` sin `--env-file .env.docker` | Usa siempre `--env-file .env.docker` (o crea un `.env` equivalente) |
| `image not found` con `--no-build` | El `.tar` no se cargó | `docker load -i imagenes/ansible-control-center-images.tar` |
| `port is already allocated` | 80/443 ocupados | Cambia `ACC_HTTP_PORT`/`ACC_HTTPS_PORT` |
| Nginx no arranca | Certificado corrupto o `certs/` de otro uid | `sudo chown -R 101:101 certs`, `sudo rm -f certs/*.pem` y reinicia nginx |
| Aviso de certificado en el navegador | Autofirmado | Acéptalo una vez o instala uno real |
| `permission denied` en `/data` | Volumen con propietario incorrecto | Ejecuta `restaurar-datos.sh --limpiar` o ajusta UID 10001 |
| LDAPS no conecta | CA no montada o 636 bloqueado | Copia la CA en `certs-ca/`, define `ACC_LDAP_TLS_CA_FILE` y revisa el firewall |
| La restauración no arranca | `.env.docker`/certs sin restaurar o UID incorrecto | Restaura `configuracion.tgz`, revisa `docker compose logs app` |
| Ansible no conecta | `known_hosts` vacío o red | Añade claves o revisa `ACC_HOST_KEY_CHECKING` |
| Progreso SSE se corta | Proxy/timeout intermedio | El timeout de Nginx es 360 s |
| Lote queda `running` | Proceso reiniciado | Se marca `error` al arrancar; usa `reconcile-batches` |
| NTP revierte el cambio | Política `keep` con NTP activo | Usa `off`, `restore` o `configure` |
| Ejecución bloqueada en un host `critical` | Grupo heredado con criticidad y ventana configuradas antes de 0.9.21 | Autoriza una excepción con motivo (solo admin); la interfaz actual ya no edita la política |
| WinRM no conecta | Puerto, transporte o certificado | Revisa 5986/TLS por defecto, `ACC_WINRM_TRANSPORT` y `ACC_WINRM_SERVER_CERT_VALIDATION`; 5985 exige `ACC_WINRM_ALLOW_INSECURE=1` |
| «Actualización del sistema» omite el host | Ubuntu 20.04, Linux Mint 20, Linux Lite 5 o MX 19 | Requieren migración de distribución; usa una versión soportada |
| La actualización avisa de reinicio | Kernel o librerías del sistema actualizadas | Programa el reinicio en la ventana de mantenimiento; la tarjeta no reinicia |
| El tapiz falla en una estación | Sin GNOME/dconf, sin `gsettings` o imagen no válida | Comprueba que sea Linux con GNOME; la imagen se valida por firma (PNG/JPEG/WebP/GIF/BMP) y el informe PDF indica la causa |

---

## 10. Notas de seguridad

- Solo Nginx publica puertos; la app queda en la red interna `backend`.
- `ACC_COOKIE_SECURE=1` y `ACC_TRUST_PROXY=1` ya vienen fijados en
  el compose: no los cambies detrás de este Nginx.
- Mantén `ACC_DRY_RUN=1` hasta validar el flujo en laboratorio. Después, un
  administrador puede cambiar el modo en **Sistema → Ajustes**; el estado se
  guarda en SQLite y sobrevive a los reinicios.
- El certificado autofirmado **cifra** el tráfico pero no protege frente a un
  atacante en la red: sustitúyelo por uno de una CA de confianza.
- Los secretos de fichero de Compose conservan propietario y modo del host:
  deben pertenecer a `10001:10001` (`0600`) para que la app los lea.
- No copies fuera de este equipo `.env.docker`, `secrets.d/`, `certs/privkey.pem`
  ni los volúmenes `acc_secrets`/`acc_data`/`acc_scheduler_keys`.
- La clave del planificador se guarda en `/scheduler-keys` (fuera de
  `/secrets`); rótala con
  `docker compose exec app flask --app app scheduler-rotate-key`.
- Los checkpoints de auditoría usan una clave derivada con dominio propio; si
  quieres custodiar una clave dedicada, define `ACC_AUDIT_KEY` o
  `ACC_AUDIT_KEY_FILE`.
- Roles `admin`, `operator` y `viewer` (sin MFA). Usa `ACC_ALLOWED_NETWORKS`
  para acotar los destinos.
- **Cuentas LDAPS**: un uid del directorio nunca puede tomar el nombre de la
  cuenta local `admin` (la local tiene prioridad). Un usuario LDAP promovido
  a `admin` administra cuentas y roles, pero no puede activar/desactivar el
  acceso LDAPS: ese interruptor es exclusivo del admin local. Tampoco puede
  retirar el rol admin ni desactivar al **último admin local activo**: si
  el directorio deja de alcanzarse, el sistema conserva una puerta de
  administración local.
- La tarjeta operativa **Zona horaria** aplica `America/Caracas` (UTC-4)
  permanente en Linux y Windows; antes del cambio guarda
  `/etc/timezone.bak` en la estación y una copia en el volumen
  `acc_data` (`/data/timezone_backups/<lote>/<estación>/`).
- **Tapiz oficial (Linux/GNOME)**: sube una imagen PNG, JPEG, WebP, GIF o BMP
  (máximo `ACC_MAX_UPLOAD_BYTES`, 2 MB por defecto) y la tarjeta muestra una
  miniatura de vista previa local. La imagen se valida por
  su firma real, se guarda con permisos `0600` fuera de la raíz web y se
  borra al terminar el lote. El fondo se publica en la base propia
  `/etc/dconf/db/acc.d/00-acc-tapiz` y se aplica a las sesiones GNOME activas:
  persiste tras reiniciar y al iniciar sesión. El perfil
  `/etc/dconf/profile/user` se reescribe con `user-db:user` como primera línea
  (conserva las bases ajenas y retira el keyfile antiguo de `local.d`), para no
  desactivar los ajustes del usuario ni activar bloqueos de otras imágenes. No
  se puede programar (la programación no transporta la imagen) y no soporta
  Windows.
- **Criticidad y ventanas (heredado)**: la interfaz actual solo pide nombre,
  descripción e IPs/rangos. Las columnas de criticidad y ventana siguen en el
  modelo y la base de datos para no romper grupos creados antes de 0.9.21.
  Si un grupo heredado es `critical` y tiene ventana, una ejecución real fuera
  de ella se bloquea y se audita como `safety_blocked`. La vista previa y el
  DRY RUN nunca se bloquean. Un administrador puede autorizar una excepción
  con motivo (mínimo 10 caracteres), auditada como `safety_override`; las
  programaciones no admiten excepciones y se posponen hasta la próxima
  apertura.
- **Doble aprobación**: las tareas destructivas requieren la aprobación de un
  administrador distinto del ejecutor. La aprobación caduca
  (`ACC_APPROVAL_TTL_MINUTES`) y es de un solo uso.
- **Actualización del sistema (apt)**: la tarjeta `apt-upgrade` está activa
  (rol admin, programable). Antes de ejecutar comprueba el espacio libre
  mínimo y omite Ubuntu 20.04 y derivados; aplica `apt-get upgrade` sin
  eliminar paquetes ni reiniciar, y al terminar informa de paquetes pendientes
  y de si el host requiere reinicio. Para una intervención manual, el
  equivalente es:

  ```bash
  sudo apt-get update
  sudo DEBIAN_FRONTEND=noninteractive apt-get -y \
    -o Dpkg::Options::=--force-confdef \
    -o Dpkg::Options::=--force-confold \
    -o DPkg::Lock::Timeout=300 \
    upgrade
  ```

  Usa `upgrade` (seguro): no elimina paquetes. No uses
  `dist-upgrade`/`full-upgrade` por defecto. No reinicia: comprueba
  `/var/run/reboot-required` y programa el reinicio en ventana.

---

## 11. Reconstruir las imágenes en esta PC (opcional)

Solo si tienes el código fuente del proyecto y Docker Hub accesible:

```bash
docker compose --env-file .env.docker build --pull
docker compose --env-file .env.docker up -d --build
```

En el equipo de origen, `./docker/export-images.sh` regenera este paquete.
