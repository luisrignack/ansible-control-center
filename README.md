# Plataforma de automatización de tareas

Aplicación web Flask + Ansible para configurar **hora, zona horaria, NTP y RTC**
en grupos de equipos Ubuntu y estaciones Windows (WinRM), aplicar un
**tapiz de escritorio** en estaciones Linux con GNOME y ejecutar una
**actualización segura del sistema** (`apt-get upgrade`) con control de
espacio y política de migración. Incluye
autenticación, vault cifrado con `ansible-vault`, ejecución best-effort en
todos los hosts, vista previa, verificación posterior, idempotencia, lotes
auditables e historial en SQLite. La tarjeta operativa del catálogo aplica la
zona horaria **America/Caracas (UTC-4)** de forma permanente en Linux y
Windows, con backup previo de `/etc/timezone`; la tarjeta **Tapiz oficial**
permite subir una imagen y dejarla como fondo persistente en Linux/GNOME; y la
tarjeta **Actualización del sistema** aplica `apt-get upgrade` sin eliminar
paquetes ni reiniciar, omitiendo Ubuntu 20.04 y sus derivados para una
migración controlada. La tarjeta **Firewall** activa o desactiva el firewall
de la estación (ufw, o firewalld si está instalado) y permite añadir una IP o
red de confianza recargando las reglas al aplicarla. La consola incorpora
verificación en dos pasos (TOTP) opcional, reintento selectivo de hosts
fallidos, filtros y paginación del historial, y una vista de estaciones con
reinicio pendiente.

> **Uso responsable:** la aplicación prueba credenciales contra hosts y puede
> cambiar su reloj. Úsala únicamente sobre equipos para los que tengas
> autorización explícita.

---

## Regla de oro del proyecto

Toda modificación debe terminar con **commit y push a GitHub**. Una tarea no
se considera terminada hasta que el cambio está publicado en `origin/master`.
El procedimiento completo está en [AGENTS.md](AGENTS.md).

---

## Estado actual

Fases **P0–P4, P4.1, P4.2 y bloque de operación continua** completadas,
junto con las correcciones de alta prioridad del
[análisis profundo 2026-11-06](docs/ANALISIS_PROFUNDO_2026-11-06.md).
Suite de pruebas: **698 tests recopilados** (1 integración SSH opcional omitida
por defecto). Incluye empaquetado Docker con Nginx y TLS, y
escaneo de vulnerabilidades de las imágenes con Trivy en el CI.

| Fase | Contenido |
|---|---|
| P0 | Estructura unificada, login, sesión, errores, SSE, arranque en desarrollo |
| P1 | SQLite centralizado, migraciones versionadas, WAL, concurrencia |
| P2 | Vault real, Ansible real, inyección segura de credenciales, historial |
| P3 | CSRF, rate limiting, límites CIDR/hosts, cabeceras de seguridad |
| P4 | Grupo completo, best-effort, lotes, vista previa, verificación, idempotencia, UTC/local, política NTP |
| P4.1 | DRY RUN visible y persistido, `restore` fiel al estado previo, aviso `TIME`+`keep`, JSON sin caché |
| P4.2 | Vista previa real en simulación, intentos y tiempo acotados, hostnames, verificación en ruta legacy |
| Operación | Inventario persistente, programaciones, doble aprobación, notificaciones SMTP, informe PDF, usuarios y LDAPS |
| Mantenimiento | Actualización segura con `apt`, política de migración, umbral de espacio e informes de atención |
| Soporte | Ubuntu (systemd/timedatectl) y Windows (WinRM), con catálogo de tareas y roles |

### Versiones

La versión vigente está en [`VERSION`](VERSION) y se aplica con versionado
semántico (`MAJOR.MINOR.PATCH`). La misma cifra alimenta la aplicación, el tag
de Git (`v0.9.39`) y los tags de Docker:

| Tag | Uso |
|---|---|
| `ansible-control-center:0.9.39` | Versión exacta; es la que usa el paquete offline |
| `ansible-control-center:0.9` | Alias de la minor |
| `ansible-control-center:latest` | Alias de consulta; no usar para desplegar |
| `ansible-control-center:sha-<commit>` | Trazabilidad al commit exacto |

`/sistema?tab=acerca-de` muestra la versión y el commit de construcción. El paquete
`dist/hora-admin-despliegue` fija `ACC_IMAGE_TAG` a la versión exacta y
conserva una copia de `VERSION`.

---

## Características

### Operación

- **Objetivo único, CIDR o rango**: IP, hostname resuelto, rango CIDR acotado
  o rango inclusivo `inicio-fin`.
- **Todos los hosts**: la operación recorre el grupo completo; un fallo no
  detiene el resto (best-effort).
- **Reintento de contraseñas completo**: si una contraseña autentica pero el
  playbook falla, se prueban todas las candidatas del vault o del archivo, sin
  un tope artificial de intentos por host.
- **Vista previa**: inspecciona cada host sin cambiar nada y muestra su estado
  actual, el plan y si haría falta cambiar algo. La inspección es real aunque
  `DRY_RUN` esté activo: es de solo lectura y evita ocultar hosts caídos o
  credenciales inválidas.
- **Presupuesto de tiempo por lote**: al agotarse
  `ACC_BATCH_TIME_BUDGET` (1 h por defecto), los hosts pendientes se
  registran como omitidos en vez de dejar el lote abierto indefinidamente.
- **Consola en vivo**: muestra la salida de `ansible-playbook` línea a línea
  durante la ejecución, con auto-scroll, limpieza, descarga y redacción de
  secretos conocidos.
- **Verificación posterior**: `timedatectl show`, `date` y `hwclock`; el host
  solo cuenta como éxito si el estado final coincide con el objetivo.
- **Idempotencia**: no cambia zona horaria ni hora si ya son correctas, salvo
  que se marque “Forzar”.
- **Semántica explícita UTC/local** para la hora exacta.
- **Política NTP explícita**: `keep`, `off`, `restore` o `configure`;
  `restore` devuelve NTP a su estado previo.
- **RTC opcional**: `hwclock --systohc`.
- **Sesiones acotadas**: cookie permanente de 8 h por defecto, “recordarme”
  limitado a 7 días y cookies `HttpOnly`/`SameSite=Lax` (y `Secure` con
  `ACC_COOKIE_SECURE=1`).
- **Rotación de contraseña efectiva**: cambiar la contraseña incrementa
  `session_version` e invalida las sesiones y cookies «remember» emitidas
  antes, incluidas las del propio usuario.
- **Hashes con pepper**: los hashes de contraseñas candidatas usan
  HMAC-SHA256 con un pepper persistido en `DATA_DIR`, con compatibilidad de
  lectura para hashes heredados.
- **Reconciliación de lotes huérfanos**: al arrancar, los lotes `running` se
  marcan como `error`; también existe `flask --app app reconcile-batches`.
- **Confirmación e idempotencia**: la ejecución real pide confirmación con
  resumen y un UUID de operación evita lotes duplicados por doble clic.
- **DRY RUN** activo por defecto (`ACC_DRY_RUN=1`), visible en el panel,
  la página de progreso, el detalle del lote y el historial, y persistido en
  cada lote. Un administrador puede activarlo o desactivarlo desde
  **Sistema → Ajustes**; el cambio se guarda en SQLite y sobrevive a los
  reinicios.
- **Inventario persistente**: grupos con nombre, descripción y una lista de
  IPs, rangos `inicio-fin` o CIDR. Permite ejecutar contra un grupo sin repetir
  el rango: las entradas se expanden a hosts individuales al lanzar el lote.
  Cada grupo Linux puede tener una clave privada SSH propia (se guarda en
  `ACC_DATA_DIR` con permisos `0600`). La interfaz mantiene el inventario
  deliberadamente simple: plataforma, criticidad y ventana de mantenimiento
  siguen en el modelo/BD por compatibilidad, pero ya no se piden al crear el
  grupo. La interfaz permite exportar el inventario visible a CSV e importar
  hosts desde CSV con validación por fila.
- **Programaciones**: ejecuciones únicas, diarias o semanales contra una IP o
  un grupo del inventario. La contraseña maestra del vault se guarda cifrada
  con Fernet (`0600`) y las programaciones aplican las mismas validaciones
  que la ejecución manual (tarea activa, acción admitida, valor fijo de la
  tarea, NTP y zona horaria). Las tareas marcadas como no programables (por
  ejemplo, `tapiz`, que necesita una imagen subida) solo se ejecutan desde su
  tarjeta. El disparo usa un *claim* atómico y un lock de
  instancia, por lo que varios workers no duplican lotes; puede ejecutarse en
  un proceso dedicado con `flask --app app scheduler` (`ACC_ROLE=worker`) o
  con `docker compose --profile scheduler up -d`. Si
  al vencer la programación el grupo está fuera de su ventana, el disparo se
  pospone automáticamente hasta la próxima apertura.
- **Protección por criticidad**: una ejecución real sobre hosts `critical`
  fuera de su ventana se bloquea y se audita (`safety_blocked`). La vista
  previa y el DRY RUN nunca se bloquean. Un administrador puede autorizar una
  excepción explícita con motivo (mínimo 10 caracteres), auditada como
  `safety_override`; las programaciones no admiten excepciones.
- **Doble aprobación**: las tareas marcadas como destructivas requieren la
  aprobación de un administrador distinto del ejecutor y son de un solo uso.
  La solicitud queda **pendiente de aprobación** durante
  `ACC_APPROVAL_REQUEST_TTL_HOURS` (24 h por defecto) y, una vez aprobada, el
  solicitante dispone de `ACC_APPROVAL_TTL_MINUTES` (24 h por defecto; el
  `docker-compose.yml` incluido fija 30 min) para
  lanzarla desde **Mis solicitudes**, sin volver a rellenar el formulario.
- **Reintento selectivo**: desde el detalle de un lote terminado se crea un
  lote nuevo solo con los hosts en estado `failure`, `error` o `attention`,
  conservando los parámetros estables de la operación original. Los secretos y
  el tapiz nunca se persisten, así que se solicitan de nuevo; el reintento pasa
  por la misma validación, política de criticidad, doble aprobación y auditoría
  (`batch_retry`) que una ejecución manual. No se permite sobre lotes en curso
  ni sobre vistas previas.
- **Historial filtrable y paginado**: `/ejecuciones?tab=historial` admite
  filtros por acción, resultado, operador y rango de fechas, búsqueda por IP,
  host, lote o destino, y paginación de 25 lotes conservando el ámbito del
  usuario (`?all=1` para la vista global del administrador). El detalle del
  lote permite buscar hosts por IP o nombre.
- **Reinicios pendientes**: `/reinicios` lista los hosts cuyo último estado
  explícito informó de `/var/run/reboot-required` en una ejecución APT, con
  búsqueda y ámbito por usuario. Inventario muestra una insignia por host y un
  botón con el contador, y el Panel añade un aviso cuando hay reinicios
  pendientes. La actualización APT sigue sin reiniciar automáticamente.
- **Notificaciones SMTP** opcionales de resultados (`failures` o `all`).
- **Informe PDF** por ejecución, generado sin dependencias externas. Incluye
  nombre/IP de la estación, fecha y hora del resultado, estado y causa del
  error, además del resumen del lote.
- **Tapiz oficial (Linux/GNOME)**: subida de imagen con validación por firma
  real (PNG, JPEG, WebP, GIF o BMP; SVG rechazado), miniatura de vista previa
  local antes de enviar, almacenamiento privado
  `0600` fuera de la raíz web y borrado al terminar el lote. El playbook copia
  la imagen, publica el fondo como valor predeterminado del sistema en su
  propia base `/etc/dconf/db/acc.d/00-acc-tapiz` y lo aplica a las sesiones
  GNOME activas: el tapiz se conserva tras reiniciar y al iniciar sesión. El
  perfil `/etc/dconf/profile/user` se reescribe garantizando `user-db:user`
  como primera línea, para no desactivar los ajustes del usuario (Dock, modo
  oscuro), y se retira el keyfile antiguo de `local.d` para no activar bloqueos
  ajenos. La tarjeta incluye su informe PDF de errores.
- **Actualización del sistema (Linux/apt)**: actualiza el índice y aplica
  `apt-get upgrade` (`upgrade: safe`) sin eliminar paquetes ni reiniciar. Usa
  `DEBIAN_FRONTEND=noninteractive`, `force-confdef`/`force-confold` y un
  `lock_timeout` acotado. Antes de ejecutar comprueba el sistema operativo y
  el espacio libre: Ubuntu 20.04, Linux Mint 20, Linux Lite 5 y MX 19 se
  omiten y se reportan como **“Requieren atención”** para migración de
  distribución; si el espacio libre no alcanza el umbral configurado (2 GB
  por defecto) ni la estimación de APT, la estación tampoco se modifica. El
  umbral se ajusta por ejecución y en las programaciones, y las estaciones
  afectadas se listan con IP, nombre y motivo en el informe general. El
  informe de migración se descarga aparte.
- **Contraseña administrativa (Linux)**: cambia la contraseña de un usuario
  local existente mediante un selector `ladmin` / `root` / «otro» (nombre
  manual). La nueva contraseña se escribe dos veces para evitar errores, se
  envía al host por `stdin` a `chpasswd` con `no_log` y **no se guarda** en
  SQLite, en el historial, en la consola ni en los informes. Si el usuario es
  `ladmin`, un administrador puede marcar el alta de la nueva contraseña en el
  vault; solo se aplica tras un cambio correcto en al menos una estación y
  nunca se duplica. La vista previa solo comprueba que el usuario exista; la
  ejecución real exige la contraseña y la doble aprobación de otro
  administrador. La tarjeta **no se puede programar por defecto**: una tarea
  destructiva requiere `ACC_ALLOW_DESTRUCTIVE_SCHEDULES=1` y un control humano
  externo que revise cada disparo; el alta en el vault solo está disponible en
  la ejecución manual o aprobada.
- **Firewall (Linux)**: activa o desactiva el firewall de la estación y
  permite añadir una IP o red de confianza (IPv4, IPv6 o CIDR). Detecta
  automáticamente **ufw** (Debian/Ubuntu) o **firewalld**; tras añadir una
  regla ejecuta `ufw reload` o `firewall-cmd --reload`, que aplica los cambios
  sin cortar la sesión SSH en curso. Se rechaza `0.0.0.0/0` y `::/0` para no
  abrir el firewall a cualquier origen. La vista previa muestra el gestor, si
  está activo y las reglas de origen actuales. Solo `admin`, no programable.
- **Métricas de rendimiento**: `/sistema?tab=rendimiento` (solo `admin`)
  muestra p50/p95 por ruta y `/api/metricas` las expone en JSON; cada lote
  incluye p50/p95 por host desde SQLite. Los SLO están en
  [docs/RENDIMIENTO.md](docs/RENDIMIENTO.md).
- **Auditoría de acceso**: `/sistema?tab=auditoria` registra logins, cambios de
  rol y bloqueos; `/usuarios` permite crear y eliminar cuentas locales, cambiar
  su contraseña, asignar roles y gestionar las cuentas LDAPS.

### Seguridad

- Login con Flask-Login y hash Werkzeug, con mensaje genérico único ante
  credenciales incorrectas, cuenta bloqueada o desactivada y fallo LDAPS (L1).
- **Verificación en dos pasos (TOTP) configurable**: un interruptor en
  `/usuarios` (solo el admin local) la activa o desactiva para toda la
  instalación. Con el interruptor activo, un administrador que haya dado de
  alta el segundo factor debe escribir el código de 6 dígitos al iniciar
  sesión. El alta se hace en **Mi cuenta** y entrega una sola vez los códigos
  de recuperación. El secreto se guarda cifrado con Fernet y clave local
  `0600`; un código no se puede reutilizar. Los administradores sin alta pueden
  entrar con un aviso persistente (no se bloquea el único admin). Soporte de
  emergencia: `flask --app app totp-disable USUARIO`.
- **Login corporativo opcional por LDAPS**: la app busca el `uid` en el
  directorio (bind de solo lectura) y valida la contraseña con un bind
  simple al DN del usuario (modelo Nuxeo). La
  contraseña no se guarda en la aplicación; en el primer login se crea una
  cuenta sombra **pendiente de aprobación**: el usuario solo ve la vista
  `/acceso-pendiente`, que le informa de que se ha enviado un mensaje a los
  administradores solicitando su acceso. Los administradores ven un
  **cintillo naranja** en la parte superior del sistema que enlaza a
  `/usuarios`; al asignar un rol a la cuenta el cintillo desaparece y el
  usuario obtiene acceso. En `/usuarios` se asignan roles
  (`operator`/`admin`) y se activan o desactivan cuentas. Además,
  `/usuarios` permite **crear cuentas locales**
  con contraseña propia, **cambiarla** y **eliminarlas**; al eliminar una
  cuenta local, sus programaciones y grupos privados pasan al admin que
  ejecuta el borrado. Las cuentas LDAPS se validan siempre en el directorio,
  así que su contraseña no se cambia desde la aplicación. El nombre de una
  cuenta local nunca puede ser tomado por un uid del directorio: la cuenta
  local tiene prioridad.
  El acceso por LDAPS se activa/desactiva con un **interruptor en
  `/usuarios`, maniobrable únicamente por el admin local**; su estado se
  guarda en la base de datos (antes del primer cambio decide
  `ACC_LDAP_ENABLED`) y no requiere reiniciar el servicio.
- CSRF en todos los métodos mutables, con caducidad configurable.
- Rate limiting en login, ejecuciones y operaciones del vault.
- Límites de CIDR/hosts antes de enumerar el rango.
- CSP con nonce, `X-Frame-Options`, `nosniff`, `Referrer-Policy`,
  `Permissions-Policy`, HSTS opcional y `Cache-Control: no-store`.
- Contraseñas candidatas cifradas con `ansible-vault`; la contraseña maestra
  nunca se persiste ni se registra.
- Credenciales de Ansible en ficheros temporales `0600` mediante
  `--extra-vars @fichero`, nunca en la línea de comandos.
- Verificación estricta de clave SSH (`known_hosts`) por defecto. El
  provisionamiento automático con `ssh-keyscan` es **opcional y desactivado
  por defecto**, también en Docker (`ACC_SSH_HOST_KEYS_AUTO=0`): aceptar una
  huella en el primer contacto debilita el modelo TOFU. Para flotas grandes
  existe `ACC_SSH_HOST_KEY_POLICY=accept-new`, que registra la huella en el
  primer acceso sin preguntar pero sigue rechazando un cambio de clave. Para
  laboratorio existe `docker-compose.lab.yml`.
- Consola, log y estado de una tarea visibles solo para su dueño y los
  administradores: `/api/task-status`, la página de progreso y el SSE aplican
  la misma regla; el resto recibe el mismo 404 que una tarea inexistente.
- Con credenciales SMTP, el envío exige STARTTLS o TLS implícito: el
  notificador rechaza el correo sin cifrar.
- Panel personalizable: cada usuario puede ocultar tarjetas del catálogo con
  la **×** y recuperarlas desde **Tareas → Ocultas**. La preferencia es por
  usuario y solo afecta a su vista; no cambia permisos ni el catálogo de los
  demás. `ACC_UI_CONFIG_PANEL=0` desactiva la personalización sin tocar la
  base de datos.
- Modo temporal `.txt`: el archivo se procesa en memoria y no se guarda.

### Registro y auditoría

- **Lote** (`execution_batches`): `batch_id`, operador, objetivo, acción,
  valor, semántica de hora, política NTP, estado global, contadores y duración.
- **Resultado por host** (`execution_hosts`): resultado, error, duración,
  estado previo, estado posterior, hash corto de la contraseña usada y origen.
- **Ejecuciones** (`/ejecuciones`) con lotes en curso, historial y detalle por host
  (`/batches/<batch_id>`). Cada usuario ve **su propio historial**; el
  administrador puede abrir la vista global con `?all=1` (igual que en
  Inventario y Programaciones). El historial se puede **exportar en JSON** y un
  administrador puede **borrarlo**; antes de borrar se guarda una copia en
  `data/backups/`, la acción queda registrada en Auditoría y nunca elimina
  lotes en curso.
- Se conserva el registro heredado `executions` por compatibilidad.

### Interfaz

- Navegación agrupada: **Operación** (Panel · Tareas · Ejecuciones ·
  Inventario · Programaciones), **Seguridad** (Solicitudes · Credenciales) y
  **Administración** (Usuarios · Sistema). El avatar queda reservado para la
  cuenta: Mi cuenta, Preferencias y Cerrar sesión.
- **Ejecuciones** unifica los lotes en curso y el historial; **Solicitudes**
  reúne Mis solicitudes y, para administradores, la bandeja de Aprobaciones.
- **Sistema** agrupa Auditoría, Rendimiento, Ajustes y Acerca de en pestañas.
- Buscador de comandos con **⌘K / Ctrl+K** para ir a páginas, abrir tareas o
  crear una ejecución o programación.
- Panel de configuración con vista previa y ejecución.
- Progreso en tiempo real por SSE con **consola de Ansible en vivo**, resumen
  de hitos y enlace al detalle del lote.
- Detalle de lote con tabla por host y estados antes/después.
- Gestión del vault: alta manual, importación `.txt`/`.yml`, borrado.
- Ejecuciones en curso, historial de lotes y estadísticas.

---

## Arquitectura

```
app.py                     Punto de entrada: crea la app y reexporta la fachada
VERSION                    Versión única de la aplicación y de las imágenes
acc/                       Paquete de la aplicación (dominio, ejecución y rutas)
  version.py               Versión y commit de construcción
  runtime.py               Rutas, SQLite, modo simulación, vault y cola de trabajos
  task_state.py            Estado de tareas, SSE e idempotencia de operaciones
  security.py              Roles, propiedad de filas y límites de peticiones
  operations.py            Análisis y validación de formularios
  execution.py             Lotes: vista previa, aplicación y progreso
  console.py               Consola saneada y progreso por host
  safety.py                Criticidad y ventana de mantenimiento
  approvals.py             Parámetros y payload de aprobaciones
  scheduling.py            Validación y lanzamiento de programaciones
  cli.py                   Comandos del CLI de Flask
  bootstrap.py             create_app() y configuración de arranque
  web/                     Rutas y hooks por dominio (auth, tasks, inventory…)
config.py                  Configuración central y rutas con fallback
gunicorn.conf.py           Configuración de Gunicorn
Dockerfile                 Imagen de la aplicación (Gunicorn + Tini)
docker-compose.yml         App + Nginx con TLS
docker/                    Entrypoint, Nginx y empaquetado para otra PC
certs/                     Certificado TLS de Nginx (autofirmado o real)
certs-ca/                  CA del directorio para LDAPS (solo lectura)
models/
  db.py                    Conexiones SQLite, WAL, busy_timeout y migraciones
  user.py                  Usuarios, roles, bloqueo y auditoría de acceso
  password.py              Hashes de contraseñas candidatas
  execution.py             Historial heredado por host
  batch.py                 Lotes y resultados por host (P4)
  ops.py                   Inventario, programaciones y doble aprobación
services/
  ansible_runner.py        inspect_host, apply_host y ejecución segura
  password_tester.py       Ping y prueba de contraseñas candidatas
  host_resolver.py         Validación y resolución de IP/CIDR
  vault_manager.py         Cifrado/descifrado con ansible-vault
  secure_temp.py           Ficheros y directorios temporales 0600/0700
  csrf.py                  Protección CSRF
  rate_limiter.py          Ventana deslizante en memoria
  task_catalog.py          Catálogo de tareas y validación por rol
  job_queue.py             Cola acotada de trabajos en segundo plano
  scheduler.py             Disparo de programaciones y cifrado Fernet
  ssh_host_keys.py         Provisionamiento opcional de known_hosts
  notifier.py              Correo SMTP de resultados de lotes
  ldap_auth.py             Autenticación corporativa LDAPS
  time_utils.py            Zonas IANA, DST y conversión a epoch
  wallpaper.py             Validación y almacenamiento privado de imágenes de tapiz
  pdf_report.py            Informe PDF de una ejecución
templates/                 Vistas Jinja2
ansible/
  cambiar_hora.yml         Playbook de cambio + verificación
  estado_hora.yml          Playbook de inspección (solo lectura)
  tasks/leer_estado.yml    Lectura de TZ, NTP, hora y RTC
tests/                     Pruebas pytest
docs/                      Documentación técnica y operativa
```

### Flujo de una ejecución

1. El formulario se valida en `_parse_operation_form`.
2. Se resuelve el objetivo con `resolve_target`.
3. Se descifra el vault o se usan las contraseñas temporales.
4. Se crea un lote en `execution_batches`.
5. Por cada host:
   - se prueba `ansible -m ping` con cada candidata;
   - si autentica, se ejecuta `cambiar_hora.yml` con `apply_host`;
   - si el playbook falla, se prueban las siguientes candidatas;
   - se guarda `execution_hosts` y el registro heredado `executions`.
6. `finish_batch` recalcula contadores y estado global.
7. El navegador sigue el progreso por SSE, muestra la salida de Ansible en
   vivo y enlaza al detalle del lote.

En **vista previa** se usa `estado_hora.yml` (`inspect_host`), se registra un
lote en estado `preview` y **nunca** se llama a `apply_host`.

---

## Requisitos

- Python 3.11+ (probado con 3.14).
- `ansible-core` (`ansible`, `ansible-playbook`, `ansible-vault`).
- `sshpass` en el servidor para SSH con contraseña.
- Gunicorn para producción.
- Equipos objetivo Ubuntu con `systemd`/`timedatectl`.

---

## Arranque rápido (desarrollo)

```bash
python3 -m venv .venv
source .venv/bin/activate

# Si tu equipo usa un mirror corporativo y no estás en esa red:
# PIP_CONFIG_FILE=/dev/null python -m pip install -r requirements.txt
# Para reproducir las versiones exactas validadas:
# python -m pip install -r requirements.lock
python -m pip install -r requirements.txt

# Solo para ejecutar pruebas:
# python -m pip install -r requirements-test.txt
# Para ruff, black, mypy, bandit y pip-audit (CI):
# python -m pip install -r requirements-dev.txt

# Base de datos y usuario administrador
flask --app app init-db
flask --app app init-admin
# Otros roles: --role viewer | operator | admin

# Servidor de desarrollo (solo 127.0.0.1 por defecto)
python app.py
```

Abre `http://127.0.0.1:5000` e inicia sesión con el usuario creado.

Si no hay ningún administrador, la pantalla de login lo indica y muestra el
comando `flask --app app init-admin`.

---

## Arranque rápido con Docker (HTTPS)

El despliegue publica solo **Nginx** (80/443); la app queda en una red interna.
El certificado es autofirmado y se genera en el primer arranque.

```bash
cp .env.docker.example .env.docker
chmod 600 .env.docker

# Secretos por fichero (M4): crea secrets.d/ con la clave de sesión y la
# contraseña inicial del administrador.
./docker/generate-secrets.sh
sudo chown 10001:10001 secrets.d/acc_*     # la app corre como uid 10001
sudo chown -R 101:101 certs                # Nginx corre como uid 101

docker compose --env-file .env.docker up -d --build
curl -fk https://localhost/healthz
```

Para llevarlo a otra PC (con o sin acceso a Docker Hub) y arrancarlo allí sin
reconstruir nada:

```bash
./docker/export-images.sh
# genera dist/hora-admin-despliegue/
#   (01-INICIO-RAPIDO.txt, 02-GUIA-COMPLETA-DESPLIEGUE.md,
#    04-CHECKLIST-PRODUCCION.md, herramientas/ y certs-ca/)

# en la PC de destino, dentro de esa carpeta:
sha256sum -c sha256sums.txt
docker load -i imagenes/ansible-control-center-images.tar
cp .env.docker.example .env.docker
chmod 600 .env.docker
./herramientas/generate-secrets.sh
sudo chown 10001:10001 secrets.d/acc_*
sudo chown -R 101:101 certs
docker compose --env-file .env.docker up -d --no-build
./herramientas/verificar-despliegue.sh
```

Si vienes de otra PC con datos, el paquete incluye
`herramientas/respaldo-datos.sh` y `herramientas/restaurar-datos.sh` para
migrar SQLite, el vault y `known_hosts` (guía 02, §7). El procedimiento
completo de paso a producción está en
[04-CHECKLIST-PRODUCCION.md](docker/CHECKLIST-PRODUCCION.md).

Ajusta `TLS_CN`/`TLS_SAN` al nombre o IP real de acceso para evitar avisos del
navegador por el nombre del certificado. Guía completa, copias de seguridad,
certificado real y diagnóstico en [docs/DOCKER.md](docs/DOCKER.md).

---

## Configuración

Se lee de `.env` (opcional) o del entorno real. `install.sh` genera `.env` con
una `ACC_SECRET_KEY` aleatoria.

### Rutas y sesión

| Variable | Por defecto | Descripción |
|---|---|---|
| `ACC_SECRET_KEY` / `_FILE` | generada | Clave de sesión Flask; `_FILE` permite un Docker secret o credencial externa |
| `ACC_PASSWORD_PEPPER` / `_FILE` | generado | Pepper de hashes de contraseñas; se persiste en `DATA_DIR` |
| `ACC_ADMIN_PASSWORD` / `_FILE` | vacío | Contraseña del administrador inicial (solo si no hay usuarios) |
| `ACC_AUDIT_KEY` / `_FILE` | derivada de la sesión | Clave dedicada opcional para firmar checkpoints de auditoría (L4) |
| `ACC_SCHEDULER_KEY` | vacío | Clave Fernet externa del planificador (M3); alternativa a `ACC_SCHEDULER_KEY_FILE` |
| `ACC_SCHEDULER_KEY_FILE` | `<SECRETS_DIR>/../scheduler-keys/scheduler_password.key` | Fichero de la clave Fernet del planificador, fuera del volumen de secretos |
| `ACC_SECRETS_DIR` | `/etc/ansible-control-center/secrets` | Secretos y vault |
| `ACC_DATA_DIR` | `/var/lib/ansible-control-center` | SQLite y clave de sesión |
| `ACC_LOG_DIR` | `/var/log/ansible-control-center` | Logs |
| `ACC_SESSION_HOURS` | `8` | Duración de sesión (1–72 h) |
| `ACC_JOB_RETENTION_HOURS` | `24` | Retención de instantáneas de tareas (mínimo 1 h) |
| `ACC_REMEMBER_DAYS` | `7` | Duración de la cookie “recordarme” (1–30 días) |
| `ACC_MAX_UPLOAD_BYTES` | `2097152` | Tamaño máximo de subida |
| `ACC_HOST` / `ACC_PORT` | `127.0.0.1` / `5000` | Servidor de desarrollo |

### Ejecución

| Variable | Por defecto | Descripción |
|---|---|---|
| `ACC_DRY_RUN` | `1` | No ejecuta Ansible real |
| `ACC_HOST_KEY_CHECKING` | `1` | Verificación estricta de clave SSH |
| `ACC_SSH_HOST_KEYS_AUTO` | `0` | Provisiona `known_hosts` con `ssh-keyscan` (debilita TOFU; solo redes de confianza). El `docker-compose.yml` incluido mantiene `0`; el perfil `docker-compose.lab.yml` lo activa |
| `ACC_SSH_HOST_KEY_POLICY` | `strict` | `strict` exige la huella ya registrada; `accept-new` la registra en el primer contacto y sigue rechazando un cambio de clave |
| `ACC_KNOWN_HOSTS_FILE` | vacío | Ruta alternativa de `known_hosts`; vacío usa `$HOME/.ssh/known_hosts` |
| `ACC_MAX_HOSTS` | `256` | Máximo de hosts por ejecución |
| `ACC_MIN_CIDR_PREFIX` | `22` | Prefijo IPv4 mínimo aceptado |
| `ACC_ALLOWED_NETWORKS` | vacío | Allowlist de redes separadas por comas. **Obligatoria en producción**; vacío solo se acepta en desarrollo |
| `ACC_MAX_PASSWORDS` | `200` | Máximo de contraseñas por vault/archivo |
| `ACC_MAX_PASSWORD_LENGTH` | `512` | Longitud máxima de una contraseña |
| `ACC_PING_TIMEOUT` | `30` | Timeout de `ansible -m ping` (s) |
| `ACC_PLAYBOOK_TIMEOUT` | `300` | Timeout de playbook (s) |
| `ACC_CONNECT_TIMEOUT` | `10` | Timeout de conexión SSH (s) |
| `ACC_TIME_TOLERANCE` | `2` | Desviación máxima al verificar hora (s) |
| `ACC_TIME_REQUIRE_NTP_OFF` | `1` | Rechaza `TIME` + NTP `keep` en ejecución (la vista previa solo avisa) |
| `ACC_NTP_SETTLE_SECONDS` | `3` | Espera tras reactivar NTP antes de verificar (s) |
| `ACC_BATCH_TIME_BUDGET` | `3600` | Presupuesto de tiempo del lote (s) |
| `ACC_BATCH_HOST_CONCURRENCY` | `4` | Hosts procesados en paralelo dentro de un lote |
| `ACC_GLOBAL_HOST_CONCURRENCY` | `8` | Playbooks Ansible simultáneos en el proceso, sumando todos los lotes |
| `ACC_APT_MIN_FREE_GB` | `2` | Umbral mínimo de espacio libre (GiB) para la actualización APT (0,5–100) |
| `ACC_APT_MIN_FREE_GB_FLOOR` | `0,5` | Valor mínimo aceptado en el formulario |
| `ACC_APT_MIN_FREE_GB_CEILING` | `100` | Valor máximo aceptado en el formulario |
| `ACC_APT_BLOCKED_OS` | `ubuntu:20.04,linuxmint:20,linuxlite:5,mx:19` | Distribuciones `id:prefijo_version` que requieren migración y no se actualizan |
| `ACC_OS_PASSWORD_DEFAULT_USER` | `ladmin` | Usuario del sistema propuesto por defecto en la tarjeta de contraseña |
| `ACC_OS_PASSWORD_MIN_LENGTH` | `8` | Longitud mínima de la nueva contraseña (8–128) |
| `ACC_DEFAULT_NTP_SERVERS` | `pool.ntp.org` | Servidores NTP por defecto |
| `ACC_MAX_NTP_SERVERS` | `8` | Máximo de servidores NTP |
| `ACC_JOB_WORKERS` | `2` | Trabajos concurrentes de la cola |
| `ACC_JOB_QUEUE_SIZE` | `10` | Trabajos en espera antes de rechazar con error |
| `ACC_HOST_LOCK_TTL` | `1800` | Vigencia de la reserva por host (s) |
| `ACC_JOB_SHUTDOWN_GRACE` | `10` | Espera de apagado ordenado (s) |
| `ACC_MAX_MEMORY_TASKS` | `200` | Instantáneas de tarea en memoria |
| `ACC_MAX_TASK_STATE_ROWS` | `500` | Filas máximas de `task_state` |
| `ACC_TASK_PERSIST_INTERVAL` | `2` | Intervalo mínimo entre escrituras de consola/log en SQLite (s; `0` desactiva el agrupado) |
| `ACC_REQUEST_METRICS` | `1` | Activa la instrumentación de latencia por ruta |
| `ACC_REQUEST_METRICS_WINDOW` | `500` | Muestras por endpoint para p50/p95 (50–10.000) |
| `ACC_SLOW_REQUEST_MS` | `1000` | Umbral para registrar una petición lenta en el log |
| `ACC_UI_HIDE_PANEL` | `0` | Oculta el acceso al **Panel** en el menú lateral y en el buscador; el login pasa a **Tareas**. La ruta `/panel` sigue existiendo y con `0` todo vuelve a mostrarse |
| `ACC_UI_CONFIG_PANEL` | `1` | Permite ocultar tarjetas del catálogo y usar la pestaña **Tareas → Ocultas**. Con `0` todas las tarjetas se muestran siempre y `/modulos` desaparece |
| `ACC_HISTORY_DAYS` | `180` | Retención del historial de lotes (días) |
| `ACC_AUTH_EVENT_DAYS` | `365` | Retención de eventos de autenticación (días) |
| `ACC_RETENTION_INTERVAL_HOURS` | `24` | Cada cuántas horas el scheduler reaplica la retención (1–720) |
| `ACC_LOGIN_LOCKOUT_THRESHOLD` | `5` | Fallos de login antes de bloquear la cuenta |
| `ACC_LOGIN_LOCKOUT_MINUTES` | `15` | Duración del bloqueo (min) |

### Seguridad

| Variable | Por defecto | Descripción |
|---|---|---|
| `ACC_DEBUG` | `0` | Depurador Flask (nunca en producción) |
| `ACC_COOKIE_SECURE` | `0` | Cookies solo por HTTPS |
| `ACC_PASSWORD_PEPPER` | generado | Pepper de los hashes de contraseñas (se persiste en `DATA_DIR`) |
| `ACC_TRUST_PROXY` | `0` | Leer `X-Forwarded-For/Proto` tras proxy |
| `ACC_HSTS` | según cookie | Cabecera HSTS |
| `ACC_HSTS_MAX_AGE` | `31536000` | `max-age` de HSTS |
| `ACC_SECURITY_HEADERS` | `1` | Cabeceras de seguridad |
| `ACC_CSP_ENABLED` | `1` | Content-Security-Policy con nonce |
| `ACC_CSRF_ENABLED` | `1` | Protección CSRF |
| `ACC_CSRF_TIME_LIMIT` | `28800` | Caducidad del token CSRF (s) |
| `ACC_TOTP_ENABLED` | `0` | Estado inicial del interruptor de verificación en dos pasos; después manda la BD |
| `ACC_TOTP_ISSUER` | `Plataforma de automatización de tareas` | Nombre de la cuenta en la app de autenticación |
| `ACC_TOTP_WINDOW` | `1` | Pasos de 30 s aceptados a cada lado (0–5) |
| `ACC_TOTP_PENDING_MINUTES` | `5` | Vigencia del primer paso del login (1–30 min) |
| `ACC_TOTP_RECOVERY_CODES` | `8` | Códigos de recuperación generados al activar (4–16) |
| `ACC_TOTP_REQUIRE_ADMIN` | `1` | Solo los administradores usan el segundo factor |
| `ACC_TOTP_KEY_FILE` | `<DATA_DIR>/totp.key` | Clave Fernet del secreto TOTP, `0600` |
| `ACC_RATE_LIMIT_ENABLED` | `1` | Rate limiting |
| `ACC_LOGIN_RATE_LIMIT` | `10` | Intentos de login por ventana |
| `ACC_LOGIN_RATE_WINDOW` | `300` | Ventana de login (s) |
| `ACC_EXEC_RATE_LIMIT` | `10` | Ejecuciones por ventana |
| `ACC_EXEC_RATE_WINDOW` | `60` | Ventana de ejecución (s) |
| `ACC_VAULT_RATE_LIMIT` | `20` | Operaciones de vault por ventana |
| `ACC_VAULT_RATE_WINDOW` | `60` | Ventana de vault (s) |
| `ACC_ADMIN_PASSWORD_MIN_LENGTH` | `12` | Longitud mínima del admin |
| `ACC_ADMIN_USERNAME` | `admin` | Usuario por defecto de `init-admin` (`ACC_USERNAME` se acepta como alias heredado) |

### LDAPS (autenticación corporativa)

| Variable | Por defecto | Descripción |
|---|---|---|
| `ACC_LDAP_ENABLED` | `0` | Estado INICIAL del acceso LDAPS; después se conmuta en la web (`/usuarios`, solo admin local) |
| `ACC_LDAP_URL` | `ldaps://ldap.example.local:636` | URL del directorio (636/TLS); ajusta el dominio a tu entorno |
| `ACC_LDAP_BIND_DN` | `uid=rouser,ou=Special Users,dc=example,dc=local` | Usuario de solo lectura para buscar |
| `ACC_LDAP_BIND_PASSWORD` / `_FILE` | — | Contraseña del bind (usar `_FILE` como Docker secret) |
| `ACC_LDAP_USER_BASE` | `ou=people,dc=example,dc=local` | Base de búsqueda de usuarios |
| `ACC_LDAP_USER_FILTER` | `(objectClass=person)` | Filtro de búsqueda |
| `ACC_LDAP_USER_SCOPE` | `onelevel` | `onelevel` o `subtree` |
| `ACC_LDAP_USERNAME_ATTR` | `uid` | Atributo del nombre de usuario |
| `ACC_LDAP_SEARCH_SIZE_LIMIT` | `200` | Máximo de entradas |
| `ACC_LDAP_SEARCH_TIMEOUT` | `10` | Límite de la búsqueda (s) |
| `ACC_LDAP_CONNECT_TIMEOUT` | `5` | Timeout de conexión (s) |
| `ACC_LDAP_RETRIES` | `2` | Reintentos ante fallo de red |
| `ACC_LDAP_TLS_VERIFY` | `1` | Validar el certificado TLS |
| `ACC_LDAP_TLS_CA_FILE` | CA del sistema | Archivo de la CA del directorio |
| `ACC_LDAP_DEFAULT_ROLE` | `operator` | Rol provisional de la cuenta sombra (el acceso efectivo lo asigna un admin en `/usuarios`) |

### Notificaciones por correo

| Variable | Por defecto | Descripción |
|---|---|---|
| `ACC_SMTP_HOST` | vacío | Servidor SMTP; vacío desactiva el envío |
| `ACC_SMTP_PORT` | `25` | Puerto SMTP (`587` con STARTTLS, `465` con TLS implícito) |
| `ACC_SMTP_USER` / `ACC_SMTP_PASSWORD` | — | Credenciales opcionales |
| `ACC_SMTP_FROM` | usuario SMTP | Remitente |
| `ACC_SMTP_STARTTLS` | `1` en 587 | STARTTLS |
| `ACC_SMTP_SSL` | `1` en 465 | TLS implícito (SMTPS) |
| `ACC_NOTIFY_TO` | vacío | Destinatarios separados por comas |
| `ACC_NOTIFY_LEVEL` | `off` | `off`, `failures` o `all` |

Con credenciales SMTP, el envío exige cifrado: si no hay STARTTLS ni TLS
implícito, el notificador rechaza el correo y deja el motivo en la consola del
lote, en lugar de enviar la contraseña en claro.

### Programaciones

| Variable | Por defecto | Descripción |
|---|---|---|
| `ACC_APPROVAL_REQUEST_TTL_HOURS` | `24` | Plazo de una solicitud pendiente de decisión |
| `ACC_APPROVAL_TTL_MINUTES` | `1440` | Validez de una aprobación ya concedida (24 h). El compose incluido usa `30` |
| `ACC_ALLOW_DESTRUCTIVE_SCHEDULES` | `0` | Permite programar tareas `destructive`. Con `0` se rechazan al crear/editar y el disparo desactiva las existentes; actívalo solo con un control humano externo |
| `ACC_SCHEDULER_KEY_FILE` | como en la tabla de rutas | Clave Fernet del planificador; se rota con `flask --app app scheduler-rotate-key` |

### Logging

| Variable | Por defecto | Descripción |
|---|---|---|
| `ACC_LOG_LEVEL` | `INFO` | Nivel de log |
| `ACC_LOG_TO_FILE` | `1` | Escribir en fichero rotativo |
| `ACC_LOG_MAX_BYTES` | `5242880` | Tamaño máximo por fichero |
| `ACC_LOG_BACKUPS` | `5` | Número de backups |

### Binarios de Ansible

| Variable | Por defecto | Descripción |
|---|---|---|
| `ACC_ANSIBLE_BIN` | autodetectado | Ruta de `ansible` |
| `ACC_ANSIBLE_PLAYBOOK_BIN` | autodetectado | Ruta de `ansible-playbook` |
| `ACC_ANSIBLE_VAULT_BIN` | autodetectado | Ruta de `ansible-vault` |
| `ACC_ANSIBLE_GALAXY_BIN` | autodetectado | Ruta de `ansible-galaxy` |

### Gunicorn

Estas variables las lee `gunicorn.conf.py`, no `config.py`:

| Variable | Por defecto | Descripción |
|---|---|---|
| `ACC_BIND` | `127.0.0.1:5000` | Dirección de escucha |
| `ACC_WORKERS` | `1` | Workers web; subirlo es seguro para lecturas y SSE, pero la ejecución/cancelación sigue siendo por proceso |
| `ACC_GUNICORN_WORKER_CLASS` | `gthread` | Clase de worker (`gthread` evita bloquear con SSE) |
| `ACC_GUNICORN_THREADS` | `8` | Hilos por worker con `gthread` |
| `ACC_GUNICORN_TIMEOUT` | `330` | Timeout del worker (s), mayor que el SSE |
| `ACC_GUNICORN_GRACEFUL_TIMEOUT` | `30` | Espera de parada ordenada (s) |

> Copia `.env.example` a `.env` y ajusta los valores. En producción usa HTTPS,
> `ACC_COOKIE_SECURE=1`, `ACC_HSTS=1` y un usuario de servicio
> sin privilegios.

---

## Flujo de uso

1. **Crear administrador**: `flask --app app init-admin`.
2. **Contraseñas**: alta manual, importación `.txt` o vault `.yml/.yaml` ya
   cifrado. Se requiere la contraseña maestra.
3. **Panel**: IP/CIDR/rango, usuario admin, origen de contraseñas, acción
   (`TZ`/`TIME`/`APT`/`PASSWORD`), valor, semántica UTC/local, política NTP,
   servidores NTP, RTC y “Forzar”. Para `APT` se indica el umbral mínimo de
   espacio libre en GB. Para `PASSWORD` se indica el usuario del sistema
   (`ladmin` por defecto) y la nueva contraseña repetida dos veces.
4. **Vista previa (recomendada)**: inspecciona todos los hosts sin cambiar
   nada y muestra estado actual, plan y si haría falta cambiar algo. Se ejecuta
   también con `DRY_RUN=1` porque es de solo lectura.
5. **Ejecución**: aplica el cambio en todos los hosts, verifica el estado final
   y registra un lote con el resultado de cada host.
6. **Progreso**: `/progress/<task_id>` con SSE y consola de Ansible en vivo;
   al terminar enlaza al detalle.
7. **Ejecuciones**: `/ejecuciones?tab=historial` muestra lotes, contadores, operador y duración.

Con `ACC_DRY_RUN=1` el playbook de cambio no se ejecuta: se simula el
resultado y el lote queda marcado como simulación. La vista previa sí
inspecciona los hosts de verdad (solo lectura). Para ejecutar de verdad, un
administrador desactiva **Modo simulación** en **Sistema → Ajustes**
(o define `ACC_DRY_RUN=0` y reinicia el servicio si aún no hay valor guardado).

### Acciones

- **TZ**: cambia la zona horaria con `timedatectl set-timezone`. Antes del
  cambio guarda el archivo actual en `/etc/timezone.bak` (si ya existe, no lo
  sobrescribe) y lo copia también al servidor de operación en
  `ACC_DATA_DIR/timezone_backups/<lote>/<estación>/etc/timezone.bak`
  (variable extra `acc_backup_dir`). La zona aplicada sobrevive al reinicio:
  el playbook verifica que `/etc/timezone` quede con la zona nueva.
- **TIME**: fija la hora con `date -s @<epoch>`.
  - `time_mode=utc`: el valor se interpreta como UTC; mismo instante en todos.
  - `time_mode=local`: el valor se interpreta en la zona IANA seleccionada
    (`time_zone`) y se aplica el **mismo instante** a todos los hosts del lote.
    No se usa la zona particular de cada host.
- **APT**: actualiza paquetes en hosts Linux con `apt`. Solo se admite el modo
  seguro (`apt-get upgrade`): no elimina paquetes, no instala dependencias
  nuevas y no ejecuta `dist-upgrade`/`full-upgrade`. Antes de ejecutar:
  - omite Ubuntu 20.04 y derivados basados en focal (Linux Mint 20, Linux
    Lite 5, MX 19) y los marca como **migración** pendiente;
  - exige `max(umbral configurado, estimación de APT + margen)` de espacio
    libre; si no se cumple, la estación queda como **espacio insuficiente**;
  - los paquetes que sigan pendientes tras la actualización (retenidos o por
    fases) se avisan en la consola y en el estado, sin hacer fallar el lote.

  La plataforma **no** actualiza la distribución ni reinicia el host; solo
  informa de `/var/run/reboot-required` para programar el reinicio.
- **PASSWORD**: cambia la contraseña de un usuario local existente en hosts
  Linux. El operador escribe el usuario (por defecto
  `ACC_OS_PASSWORD_DEFAULT_USER`, `ladmin`) y la nueva contraseña dos veces;
  el servidor valida que coincidan y que cumplan
  `ACC_OS_PASSWORD_MIN_LENGTH`. La contraseña viaja al playbook en un fichero
  temporal `0600` y se entrega a `chpasswd` por `stdin` con `no_log: true`.
  La vista previa solo comprueba que el usuario exista y su estado; la
  ejecución real exige el secreto y, por ser una tarea destructiva, la
  aprobación de otro administrador. El secreto queda excluido de los
  parámetros y del payload de aprobación: al ejecutar desde **Mis
  solicitudes** hay que volver a escribirlo. También queda excluido del
  historial, de la consola y de los informes.
  La tarjeta **no se puede programar por defecto**: es destructiva y el
  secreto no se persiste; solo se habilita con
  `ACC_ALLOW_DESTRUCTIVE_SCHEDULES=1`.

### Políticas NTP

| Política | Comportamiento |
|---|---|
| `keep` | No toca la configuración NTP existente |
| `off` | Desactiva NTP y lo deja desactivado |
| `restore` | Desactiva NTP para fijar la hora y restaura su estado previo (si estaba activo, lo reactiva; si estaba apagado, lo deja apagado) |
| `configure` | Configura servidores NTP en chrony o systemd-timesyncd y activa NTP |

---

## Endpoints

| Método | Ruta | Auth | Descripción |
|---|---|---:|---|
| GET/POST | `/login` | No | Inicio de sesión |
| GET/POST | `/login/totp` | No | Segundo paso: código TOTP o de recuperación |
| GET | `/healthz` | No | Salud para Docker/balanceadores |
| POST | `/logout` | Sí | Cierre de sesión |
| GET/POST | `/` | Sí | Panel de control; POST de operaciones desde el catálogo |
| GET | `/panel` | Sí | Alias del panel |
| GET/POST | `/tareas` | Sí | Catálogo de tareas; `?tab=ocultas` muestra las ocultas |
| GET | `/tarea/<task_id>` | Sí | Detalle y formulario de la tarea (`?mode=schedule` preselecciona Programar) |
| GET | `/tarea/<task_id>/informe.pdf` | Sí | Informe PDF de la ejecución |
| GET | `/tarea/<task_id>/migracion.pdf` | Sí | Informe PDF de migración de la última corrida |
| POST | `/preview` | Sí | Alias explícito de vista previa |
| POST | `/execute` | Sí | Alias explícito de ejecución |
| GET/POST | `/inventario` | Sí | Grupos y hosts (admin para cambios); muestra insignia de reinicio pendiente por host |
| GET | `/inventario/exportar.csv` | Sí | Exporta el inventario visible en CSV |
| POST | `/inventario/importar` | Admin/operador | Importa hosts desde CSV al grupo indicado |
| GET | `/reinicios` | Sí | Hosts con reinicio pendiente (`?all=1` solo admin: vista global) |
| GET/POST | `/programaciones` | Sí | Programaciones (admin para cambios) |
| GET | `/programaciones/nueva` | Admin | Selector de tarea para crear una programación |
| GET | `/ejecuciones` | Sí | Ejecuciones: `tab=curso` (por defecto) e historial propio (`?all=1` solo admin: vista global) con filtros `action`, `status`, `operator`, `date_from`, `date_to`, búsqueda `q` y paginación `page` (25 por página) |
| POST | `/ejecuciones/borrar` | Admin | Borra el historial terminado (confirmación `BORRAR`) tras copiarlo a `data/backups/` |
| GET | `/ejecuciones/exportar` | Sí | Descarga en JSON el historial visible (el propio, o todo con `?all=1` si es admin) |
| GET | `/estadisticas` | Sí | Estadísticas propias (globales para admin) y vista previa del informe |
| GET | `/estadisticas/informe.pdf` | Sí | Informe PDF de estadísticas (`?descargar=1` para descarga) |
| GET | `/solicitudes` | Operador | `tab=mias` y, para admin, `tab=aprobaciones` |
| GET/POST | `/solicitudes/<id>/ejecutar` | Operador | Ejecuta una solicitud propia aprobada y vigente |
| GET | `/credenciales` | Sí | Gestión del vault de credenciales |
| GET | `/sistema` | Admin | Sistema: `tab=auditoria`, `rendimiento`, `ajustes`, `acerca-de` |
| GET | `/cuenta` | Sí | Cuenta, preferencias y alta del segundo factor (`?totp=alta`) |
| POST | `/cuenta/totp/iniciar` | Sí | Empieza el alta del segundo factor |
| POST | `/cuenta/totp/activar` | Sí | Confirma el alta y muestra los códigos de recuperación |
| POST | `/cuenta/totp/desactivar` | Sí | Desactiva el segundo factor (exige un código vigente) |
| GET | `/progress/<task_id>` | Sí | Página de progreso |
| GET | `/progress/<task_id>/events` | Sí | Stream SSE de progreso |
| GET | `/api/task-status/<task_id>` | Sí | Estado JSON de la tarea |
| POST | `/tasks/<task_id>/cancel` | Sí | Cancela un trabajo en cola o solicita cancelación cooperativa de una tarea en curso (propietario o admin) |
| GET | `/batches/<batch_id>` | Sí | Detalle del lote, búsqueda de hosts y formulario de reintento selectivo |
| POST | `/batches/<batch_id>/retry` | Operador | Crea un lote nuevo solo con hosts `failure`/`error`/`attention` y los mismos parámetros |
| GET | `/batches/<batch_id>/migracion.pdf` | Sí | Informe PDF de migración de un lote |
| GET | `/preview/<batch_id>` | Sí | Redirección al detalle del lote |
| GET | `/acceso-pendiente` | Sesión | Aviso para cuentas LDAPS nuevas pendientes de rol |
| GET | `/usuarios` | Admin | Cuentas locales y LDAPS, roles y acceso LDAPS |
| POST | `/usuarios/crear` | Admin | Alta de cuenta local con contraseña |
| POST | `/usuarios/password` | Admin | Cambio de contraseña local |
| POST | `/usuarios/eliminar` | Admin | Baja de cuenta local con transferencia de datos |
| POST | `/usuarios/totp` | Admin local | Enciende o apaga la verificación en dos pasos |

Rutas antiguas conservadas como redirecciones de compatibilidad. Las
respuestas GET/HEAD de estas rutas incluyen `Deprecation: true` y
`X-ACC-Deprecated`; el inventario y la fecha de retirada están en
[docs/DEPRECACIONES.md](docs/DEPRECACIONES.md).:

| Ruta | Destino |
|---|---|
| `/history` | `/ejecuciones?tab=historial` |
| `/modulos` | `/tareas?tab=ocultas` |
| `/aprobaciones` | `/solicitudes?tab=aprobaciones` |
| `/mis-solicitudes` | `/solicitudes?tab=mias` |
| `/passwords` | `/credenciales` (los POST se siguen aceptando) |
| `/audit` | `/sistema?tab=auditoria` |
| `/metricas` | `/sistema?tab=rendimiento` |
| `/configuracion` | `/sistema?tab=ajustes` |
| `/acerca-de` | `/sistema?tab=acerca-de` |

CLI:

```bash
flask --app app init-db
flask --app app init-admin [--username USUARIO] [--role viewer|operator|admin]
flask --app app reconcile-batches
flask --app app seed-demo --yes [--reset | --purge] [--no-running] [--force]
flask --app app totp-status [--username USUARIO]
flask --app app totp-disable USUARIO [--yes]
```

---

## Modelo de datos

### `execution_batches`

`batch_id`, `created_at`, `finished_at`, `operator`, `action`, `value`,
`target`, `time_mode`, `ntp_policy`, `status`, `total_hosts`,
`success_count`, `failure_count`, `skipped_count`, `error_count`,
`preview_count`, `attention_count`, `min_free_gb`, `task_id`,
`owner_user_id` (usuario que lanzó el lote; `0` = solo vista global de
administración, como los datos de demostración y el historial no atribuible).

Estados: `running`, `success`, `partial`, `failure`, `preview`, `error`.
`attention_count` cuenta estaciones que no se modificaron por política de
migración o espacio insuficiente; un lote con atenciones y éxitos queda en
`partial`.

### `execution_hosts`

`batch_id`, `host`, `result`, `error`, `duration_ms`, `before_state`,
`after_state`, `password_hash`, `password_origin`, `created_at`.

Resultados: `success`, `failure`, `skipped`, `error`, `preview`,
`attention`. `attention` indica que la estación quedó fuera de la
actualización por política (migración o espacio) y guarda en `after_state`
`attention_kind` (`migration`/`space`) y `attention_reason`.

### Inventario y operación

- `host_groups`: grupos del inventario, con nombre, descripción y plataforma.
  Conserva columnas heredadas de criticidad, ventana de mantenimiento y
  `ssh_key_path` para no romper instalaciones existentes; la interfaz actual no
  las configura.
- `inventory_hosts`: entradas de cada grupo: una IP, un rango inclusivo
  `inicio-fin` o un CIDR. La expansión a hosts individuales se hace al
  ejecutar; `criticality` se conserva como dato heredado opcional.
- `schedules`: programaciones (`run_at`, recurrencia, `params` JSON con la
  contraseña maestra cifrada, último resultado y error, y reserva
  `claimed_at`/`claimed_by` para que solo un proceso lance cada vencimiento).
- `approvals`: solicitudes de doble aprobación con caducidad, aprobador,
  estado (`pending`/`approved`/`reserved`/`rejected`/`consumed`/`expired`),
  consumo único y `payload` con el formulario original sin secretos para
  poder ejecutar la solicitud aprobada desde **Mis solicitudes**.
- `operation_ids`: reservas de idempotencia de envíos, compartidas entre
  workers y persistentes.
- `app_settings`: preferencias persistentes (p. ej. el interruptor DRY RUN o
  el acceso LDAPS).

### Tablas heredadas

`users`, `passwords`, `executions`, `execution_summaries`. El historial
principal es el lote; `executions` se conserva por compatibilidad.

Esquema actual: `PRAGMA user_version = 23`. La tabla `users` guarda además el
segundo factor: `totp_secret` (cifrado con Fernet), `totp_enabled`,
`totp_confirmed_at`, `totp_last_step` (evita reutilizar un código) y
`totp_recovery_hashes` (JSON con hashes de códigos de un solo uso).

---

## Playbooks y contrato

### `ansible/cambiar_hora.yml`

Variables:

| Variable | Descripción |
|---|---|
| `accion` | `TZ` o `TIME` |
| `valor` | Zona horaria o `AAAA-MM-DDTHH:MM` |
| `modo_hora` | `utc` o `local` |
| `valor_epoch` | Epoch objetivo calculado por la app (UTC o local) |
| `ntp_policy` | `keep`, `off`, `restore`, `configure` |
| `ntp_servers` | Lista de servidores NTP |
| `sync_rtc` | Sincronizar RTC con `hwclock --systohc` |
| `force` | Aplicar aunque ya coincida |
| `tolerancia` | Desviación máxima al verificar (s) |

Marcadores publicados:

| Marcador | Contenido |
|---|---|
| `HORA_BEFORE_B64` | Estado inicial (JSON base64) |
| `HORA_STATE_B64` | Estado final (JSON base64) |
| `HORA_CHANGED` | `true`/`false` |
| `HORA_VERIFIED` | `true`/`false` |
| `HORA_ERRORS_B64` | Errores de verificación |
| `HORA_WARNINGS_B64` | Advertencias |
| `HORA_DEVIATION` | Desviación en segundos |

### `ansible/estado_hora.yml`

Solo lectura. Publica `HORA_STATE_B64` con el estado actual.

### `ansible/tasks/leer_estado.yml`

Define `hora_estado` con: `timezone`, `ntp`, `ntp_synchronized`,
`local_rtc`, `utc`, `local`, `epoch`, `rtc`.

### `ansible/apt_upgrade.yml`

Actualización segura de paquetes. Variables:

| Variable | Descripción |
|---|---|
| `accion` | Debe ser `APT` |
| `valor` | Debe ser `safe` (`apt-get upgrade`) |
| `min_free_gb` | Umbral mínimo de espacio libre en GiB |
| `blocked_os` | Lista `id:prefijo_version` de distribuciones bloqueadas |

Marcadores publicados:

| Marcador | Contenido |
|---|---|
| `APT_BEFORE_B64` | Estado inicial (JSON base64) |
| `APT_STATE_B64` | Estado final (JSON base64) |
| `APT_CHANGED` | `true`/`false` |
| `APT_VERIFIED` | `true`/`false` |
| `APT_SKIP` | `true` si se omitió por política |
| `APT_REMAINING` | Paquetes que siguen pendientes |
| `APT_REBOOT_REQUIRED` | Aviso de `/var/run/reboot-required` |

### `ansible/apt_estado.yml`

Solo lectura. Reutiliza `ansible/tasks/apt_facts.yml` y publica
`APT_STATE_B64` con sistema operativo, RAM, CPU, disco, paquetes pendientes,
estimación de APT y la evaluación de política/espacio.

### `ansible/tasks/apt_facts.yml`

Hechos compartidos por la inspección y la actualización. No ejecuta
`apt-get update` ni modifica la caché: estima con `apt-get -s upgrade` y
compara el espacio libre de `/` y de `/var/cache/apt/archives` con
`max(umbral, estimación + margen)`. El margen es `max(20 %, 256 MB)` y, si
APT no estima nada, se exige al menos 1 GB adicional al umbral.

### `ansible/contrasena.yml`

Cambio de contraseña de un usuario local. Variables:

| Variable | Descripción |
|---|---|
| `target_user` | Usuario local existente (por defecto `ladmin`) |
| `new_password` | Contraseña nueva; se entrega a `chpasswd` por `stdin` con `no_log` |

Marcadores publicados:

| Marcador | Contenido |
|---|---|
| `PASSWORD_BEFORE_B64` | Estado inicial del usuario (JSON base64) |
| `PASSWORD_STATE_B64` | Estado final del usuario (JSON base64) |
| `PASSWORD_CHANGED` | `true`/`false` |
| `PASSWORD_VERIFIED` | `true`/`false` tras comprobar el estado `P` de `passwd -S` |

El playbook rechaza usuarios inexistentes, valida el nombre y la longitud de
la contraseña, y nunca imprime el secreto. Los marcadores solo contienen
usuario, UID, shell y estado de la contraseña.

### `ansible/contrasena_estado.yml`

Solo lectura. Comprueba que el usuario exista y publica `PASSWORD_STATE_B64`
con usuario, existencia, UID, shell y estado de la contraseña. No modifica
nada y se ejecuta también en `DRY_RUN` y en la vista previa.

---

## Seguridad

- No hay contraseña maestra por defecto: se pide en cada operación.
- `SECRET_KEY` se genera y guarda con permisos `0600` si no se define.
- El depurador Flask está desactivado por defecto.
- Las contraseñas candidatas se cifran con `ansible-vault`; SQLite solo guarda
  hashes cortos para la interfaz.
- Las credenciales de conexión viajan en ficheros temporales `0600` y se borran
  tras cada ejecución.
- CSRF activo por defecto.
- Rate limiting en memoria; con varios workers cada proceso lleva su ventana.
- Los rangos CIDR y los rangos inclusivos `inicio-fin` se validan y acotan
  antes de enumerarse.
- La allowlist de destino es obligatoria en producción y se comprueba contra
  **todas** las direcciones de un hostname; loopback, link-local (incluido
  `169.254.169.254`) y rangos reservados se bloquean siempre. El hostname se
  resuelve una sola vez y se fija una IP literal para evitar DNS rebinding.
- CSP estricta con nonce, sin CDN ni `unsafe-inline`; Bootstrap e iconos se
  sirven desde `static/vendor/`.
- Roles `viewer` (solo lectura), `operator` (vista previa/ejecución/vault) y
  `admin` (todo, incluida la auditoría). Bloqueo progresivo de cuentas y
  registro de eventos de acceso en `auth_events`.
- En producción: HTTPS, `ACC_COOKIE_SECURE=1`, `ACC_HSTS=1`,
  `ACC_TRUST_PROXY=1` solo tras proxy de confianza y usuario de
  servicio sin privilegios.
- Secretos por fichero (`*_FILE`) en el compose base (M4), imágenes fijadas
  por digest e instalación con `--require-hashes` (L2), contenedores sin
  privilegios con raíz de solo lectura (L3) y clave Fernet del planificador en
  un volumen propio con rotación (M3).
- Checkpoints de auditoría firmados con una clave derivada con dominio propio
  y opcionalmente con `ACC_AUDIT_KEY`; se aceptan firmas heredadas (L4).

---

## Limitaciones conocidas

- **Snapshots por proceso**: el SSE y la consola se sirven desde memoria, pero
  las lecturas refrescan desde `task_state` cuando la petición cae en otro
  worker. La ejecución y la cancelación siguen siendo por proceso; para varios
  workers de ejecución hace falta una cola compartida. El worker `gthread` y
  un `timeout` superior al SSE evitan bloqueos.
- **Consola acotada**: se conservan las últimas 300 líneas y se recorta cada
  línea a 500 caracteres. El snapshot persistido puede perder la última fracción
  de segundo antes de un reinicio.
- **Paralelismo acotado dentro del lote**: cada lote procesa hasta
  `ACC_BATCH_HOST_CONCURRENCY` hosts a la vez y todos los lotes comparten un
  cupo global de `ACC_GLOBAL_HOST_CONCURRENCY` playbooks. La cola limita
  cuántos lotes corren a la vez (`ACC_JOB_WORKERS`) y permite cancelar; el
  reintento selectivo cubre `failure`, `error` y `attention` en un lote nuevo.
  Las vistas previas siguen siendo secuenciales.
- **Reserva por host**: antes de aplicar un cambio se toma una reserva en
  `host_locks` (vigencia `ACC_HOST_LOCK_TTL`). Si otro lote está trabajando en
  la misma IP, el host se registra como `skipped` en vez de competir por el
  mismo estado final. Las vistas previas no toman la reserva porque no
  modifican nada.
- **Segundo factor opcional**: la verificación en dos pasos (TOTP) se activa
  globalmente para administradores desde `/usuarios`; la allowlist de red sigue
  siendo global.
- **Inventario manual con CSV**: los grupos y hosts se mantienen desde la web
  (con exportación e importación CSV); no hay API de inventario ni
  descubrimiento automático.
- **Sistemas soportados**: Ubuntu/Debian con systemd (`timedatectl`) y
  Windows por WinRM. No hay playbooks para RHEL, macOS ni dispositivos de red.
- **Actualización APT sin migración automática**: la tarjeta actualiza
  paquetes, no la distribución. Ubuntu 20.04 y derivados quedan como
  “Requieren atención” para una migración planificada; tampoco se reinicia el
  host automáticamente. Los hosts que dejan `/var/run/reboot-required` se
  consultan en `/reinicios` y se marcan en el detalle del lote e inventario.
- **Programaciones sin calendario complejo**: solo única, diaria o semanal.
- **Retención periódica**: las instantáneas de tareas se purgan según
  `ACC_JOB_RETENTION_HOURS`, el historial de lotes según
  `ACC_HISTORY_DAYS`, los eventos de acceso según
  `ACC_AUTH_EVENT_DAYS` y `task_state` se recorta a
  `ACC_MAX_TASK_STATE_ROWS`. Además de aplicarse al arrancar, el scheduler la
  reaplica cada `ACC_RETENTION_INTERVAL_HOURS` (24 h por defecto) sin
  necesidad de reiniciar.
- **Cancelación con propiedad**: un operador solo puede cancelar las
  operaciones que lanzó; un administrador puede cancelar cualquiera. La
  denegación y la cancelación quedan en `auth_events`.
- **Historial con propiedad**: cada lote guarda el usuario que lo lanzó
  (`execution_batches.owner_user_id`). El historial, los informes PDF y la
  exportación JSON solo muestran los lotes propios; los lotes desatendidos
  heredan el dueño de la programación. El administrador abre la vista global
  con `?all=1`. La migración v20 atribuye el historial anterior por su
  operador y, si no es posible, lo deja visible solo en esa vista global.
- **Sin API/CLI de ejecución**: solo endpoints internos de la interfaz.
- **IPv6**: `ipaddress` lo acepta, pero el flujo con Ansible no está probado.

---

## Tests

```bash
source .venv/bin/activate
python -m pytest -q
```

### Auditoría de dependencias (SCA)

`tools/audit_dependencies.py` envuelve `pip-audit` y resuelve el problema de
las redes corporativas que solo permiten Nexus:

```bash
# Audita el entorno instalado (rápido, incluye dependencias transitivas).
python tools/audit_dependencies.py

# Resuelve requirements.txt probando primero el índice configurado en pip
# (Nexus) y, si no responde, PyPI directo (https://pypi.org/simple).
python tools/audit_dependencies.py --resolve
```

El fallback se aplica también al pip interno que `pip-audit` usa en su venv
temporal, y si el índice configurado falla por infraestructura se reintenta
con PyPI. El CI ejecuta el modo rápido en cada push/PR.

Módulos:

- `test_app.py`: login, CSRF, cabeceras, validación, historial.
- `test_estructura_app.py`: mapa de URLs/endpoints, CLI, hooks y fachada.
- `test_version.py`: `VERSION` como fuente única y versión en `/sistema?tab=acerca-de`.
- `test_security.py`: CSRF, rate limiter, CIDR.
- `test_db.py`: migraciones, idempotencia, concurrencia, paginación.
- `test_ansible_runner.py`: dry-run, fichero seguro, ping.
- `test_vault_manager.py`: cifrado, descifrado, borrado.
- `test_services.py`: resolución y servicios.
- `test_p4.py`: lotes, todos los hosts, reintento de contraseñas, preview y
  propagación de opciones de hora/NTP.
- `test_sprint01.py`: allowlist/loopback/metadatos, fijación de IP, DST,
  cola acotada, roles/bloqueo/auditoría, CSP y assets locales, lock del vault,
  entorno mínimo de Ansible, estados de lote y guardia de esquema futuro.
- `test_ops.py`: inventario, ejecución por grupo, programaciones, valor fijo
  del catálogo, notificaciones, doble aprobación, re-ejecución y cifrado
  Fernet de credenciales.
- `test_ldap.py`: cliente LDAPS con conexión falsa, primer login, colisión con
  cuentas locales, permisos de `/usuarios` y cambios de rol.
- `test_usuarios_locales_2026_11_12.py`: alta, cambio de contraseña y baja de
  cuentas locales, protección del último admin local y transferencia de datos.
- `test_windows.py`: playbooks y marcadores de soporte WinRM.
- `test_ssh_host_keys.py`: `ssh-keyscan`, deduplicación y permisos de
  `known_hosts` sin red.
- `test_cli_admin.py`: `init-admin` aplica el rol solicitado a cuentas
  existentes.
- `test_report_about.py`: informe PDF y página de diagnóstico.
- `test_dry_run_switch.py`: persistencia del modo simulación.
- `test_mejoras_2026_11_06_parte2.py`: validador único manual/programado,
  ownership de cancelación, retención periódica y persistencia agrupada.
- `test_tapiz_2026_11_07.py`: firmas de imagen, almacenamiento privado,
  playbook de tapiz y informe de errores.
- `test_catalog_apt_2026_11_07.py`: tarjeta APT, política de bloqueo, umbral
  de espacio, playbooks, resultado `attention` e informes PDF.
- `test_contrasena_2026_11_07.py`: tarjeta de contraseña, validación del
  usuario y de la repetición, playbooks `chpasswd`/inspección, exclusión del
  secreto en aprobaciones y formulario.
- `test_safety_2026_11_07.py`: criticidad, ventanas y migraciones de esquema.
- `test_totp_2026_12_22.py`: vector RFC 6238, cifrado del secreto, interruptor
  global, alta y baja, segundo paso del login, replay, códigos de recuperación
  y comando `totp-disable`.
- `test_mejoras_operacion_2026_12_29.py`: login genérico de Ansible, reintento
  selectivo (secretos, tapiz y doble aprobación), filtros/paginación del
  historial, reinicios pendientes y cabeceras `Deprecation`.
- `test_ssh_container.py`: integración opcional con un contenedor SSH; se
  omite salvo `ACC_RUN_SSH_TESTS=1` y Docker disponible.

---

## Documentación

- [Índice de documentación](docs/README.md)
- [Despliegue](DEPLOYMENT.md)
- [Despliegue con Docker](docs/DOCKER.md)
- [Actualización en producción sin Internet](docs/ACTUALIZACION_PRODUCCION.md)
- [Arquitectura y flujos](docs/ARQUITECTURA.md)
- [Referencia técnica](docs/REFERENCIA.md)
- [Deprecaciones y compatibilidad](docs/DEPRECACIONES.md)
- [Operación y runbook](docs/OPERACION.md)
- [Recuperar una estación tras el tapiz](docs/RECUPERACION_TAPIZ_DCONF.md)
- [Ansible sobre equipos de red](docs/ANSIBLE_REDES.md)
- [Rendimiento y SLO](docs/RENDIMIENTO.md)
- [Análisis profundo y recomendaciones](docs/ANALISIS_Y_RECOMENDACIONES.md)
- [Auditoría técnica 2026-11-08](docs/AUDITORIA_TECNICA_2026-11-08.md)
- [Análisis de calidad ISO/IEC 25010:2023](docs/ANALISIS_CALIDAD_ISO_25010.md)
- [Mapeo ISO/IEC 27001:2022 y análisis de brechas](docs/ANALISIS_SEGURIDAD_ISO_27001.md)
- [Análisis funcional y roadmap](ANALISIS.md)
- [Changelog](CHANGELOG.md)

---

## Licencia

Uso interno, todos los derechos reservados. Consulta [LICENSE](LICENSE).

---

## Roadmap

### P5 — Operación (restante)

- Descubrimiento automático de inventario y exclusiones.
- Canario y ventanas de mantenimiento por host con excepciones temporales con
  caducidad.
- API/CLI de ejecución, webhooks y exportación firmada de auditoría.
- Reinicio remoto opcional tras actualización APT con doble aprobación.

### P6 — Multiplataforma

- RHEL/Rocky, Windows (`w32tm`), dispositivos de red.
- Casos especiales de VMs y contenedores.
