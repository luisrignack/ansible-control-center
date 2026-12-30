# Changelog — Ansible Control Center

Historial de cambios por fase. Desde la versión 0.9.0 el proyecto usa
versionado semántico (`MAJOR.MINOR.PATCH`); las fases anteriores se conservan
como historial.

Formato basado en [Keep a Changelog](https://keepachangelog.com/es-ES/1.1.0/).

## [0.9.40] — 2026-12-30

### Corregido

- **Botón de mostrar contraseña en el login:** el icono del ojo quedaba
  desplazado hacia arriba porque heredaba `transform: translateY(-50%)` del
  estilo global y el login lo posicionaba con un `top` fijo sin anular esa
  transformación. Ahora se centra verticalmente respecto al campo.

### Mejorado

- **Mensaje de error de acceso:** ante credenciales incorrectas se muestra
  «No se pudo iniciar sesión. Verifica tu usuario y contraseña e inténtalo de
  nuevo.», un mensaje genérico, claro y profesional que sigue sin revelar si la
  cuenta existe, está desactivada o bloqueada.

## [0.9.39] — 2026-12-29

### Añadido

- **Login rediseñado**: acceso en dos paneles con el estilo del prototipo
  *split mesh*, logotipo institucional, copy genérico de Ansible y de las
  capacidades de la consola (Linux/SSH, Windows/WinRM, vista previa,
  auditoría). Conserva CSRF, `next`, aviso `no_admin`, mensajes flash,
  «Recordarme» y el segundo paso TOTP con el mismo diseño. CSS propio en
  `static/css/login.css`, sin estilos inline y compatible con la CSP.
- **Reintento selectivo de hosts fallidos**: `POST /batches/<batch_id>/retry`
  crea un lote nuevo solo con los hosts en estado `failure`, `error` o
  `attention` y los mismos parámetros estables (acción, valor, destino,
  usuario, origen de contraseña, modo de hora y política NTP). Reutiliza
  `handle_execution`, por lo que aplica validación, criticidad, doble
  aprobación, idempotencia y auditoría (`batch_retry`); vuelve a pedir
  secretos y tapiz, y rechaza lotes en curso o vistas previas. El detalle del
  lote permite buscar hosts y muestra la columna «Reinicio».
- **Filtros y paginación en Ejecuciones**: el historial admite filtros por
  acción, resultado, operador y rango de fechas, búsqueda por IP/host/lote/
  destino y paginación de 25 lotes, conservando el ámbito del usuario y la
  vista global `?all=1` del administrador.
- **Reinicios pendientes**: `/reinicios` lista los hosts cuyo último estado
  explícito informó de `/var/run/reboot-required` en una ejecución APT, con
  búsqueda y ámbito por usuario. Inventario marca cada host con una insignia
  y un botón con contador, y el Panel avisa de los reinicios pendientes.

### Cambiado

- **Deprecación explícita del legado**: las rutas GET/HEAD heredadas
  (`/history`, `/audit`, `/metricas`, `/configuracion`, `/acerca-de`,
  `/passwords`, `/mis-solicitudes`, `/modulos`, `/preview/<batch_id>`) añaden
  `Deprecation: true` y `X-ACC-Deprecated`. `models/execution.py` y las tablas
  `executions`/`execution_summaries` quedan documentados como heredados en
  `docs/DEPRECACIONES.md`.
- **Limpieza de prototipos**: se retiran `static/prototipos/`,
  `docs/propuestas-login/`, `docs/propuestas-ui/` y `docs/prototipo-ui.html`.
- **Documentación al día**: README, referencia, runbook y guía Docker
  actualizados con TOTP, importación/exportación CSV, reintento selectivo,
  reinicios pendientes, filtros y política de deprecación.
- **Pruebas**: nueva suite `tests/test_mejoras_operacion_2026_12_29.py` para
  login, reintento selectivo, filtros/paginación, reinicios pendientes y
  cabeceras de deprecación (698 tests recopilados).

## [0.9.38] — 2026-12-29

### Añadido

- **Vuelta a la consola en vivo:** la vista de la tarea, el Panel, la pestaña
  de lotes en curso de Ejecuciones y el detalle del lote enlazan a
  `/progress/<task_id>` para reabrir el log en vivo de una ejecución activa.
  En la vista de la tarea se muestra además un aviso de ejecuciones en curso
  con el enlace directo, sin depender de que el host esté reservado en ese
  instante.

### Mejorado

- **Botón de cancelar siempre disponible:** la página de progreso pinta el
  formulario de cancelación desde el servidor cuando la tarea sigue activa y
  el usuario puede cancelarla, en lugar de esperar a que el JavaScript lo
  muestre. Así se puede detener la operación aunque la consola aún no haya
  recibido el primer evento SSE.

## [0.9.37] — 2026-12-29

### Corregido

- **Pantalla de progreso de ejecución:** `static/js/progress.js` intentaba
  actualizar el badge `dryRunBadge`, retirado de la plantilla en la 0.9.31.
  Al recibir el primer evento SSE lanzaba `TypeError` y la consola de Ansible
  nunca se pintaba. Se elimina la referencia y se añade una prueba que
  comprueba que todos los IDs usados por `progress.js` existen en la página.

## [0.9.36] — 2026-12-26

### Cambiado

- **Estadísticas solo con datos reales:** se retira el bloque de ejemplo y la
  opción de informe de ejemplo de `/estadisticas`; la vista muestra únicamente
  el historial real del usuario o la vista global de administración.
- **Cabecera institucional de los informes PDF:** la línea de organización pasa
  de «Grupo de Migración a Código Abierto / DCTI - ETECSA» a
  «Dirección de infraestructura y Microinformática / DCTI».

## [0.9.35] — 2026-12-26

### Añadido

- **Ejemplos y vista previa en Estadísticas:** `/estadisticas` muestra un
  conjunto ficticio completo (contadores, distribución de resultados,
  resultados por acción y lotes recientes) cuando no hay historial, una guía
  de tres pasos y una vista previa tipo documento del informe.
- **Informe PDF de estadísticas:** nueva ruta
  `/estadisticas/informe.pdf` (con `?ejemplo=1` para el ejemplo y
  `?descargar=1` para descarga) que resume contadores, resultados por acción y
  lotes recientes respetando el ámbito global o personal.

## [0.9.34] — 2026-12-26

### Añadido

- **Aprobación de cuentas LDAPS nuevas:** en su primer login, la cuenta
  sombra queda pendiente (`users.access_pending`, esquema v25) y solo puede
  ver `/acceso-pendiente`, que le informa de que se ha enviado un mensaje a
  los administradores solicitando su acceso. Cualquier otra ruta la redirige
  a ese aviso y puede cerrar sesión.
- **Cintillo naranja para administradores:** en la parte superior del sistema
  aparece un aviso con las cuentas nuevas pendientes y un enlace a
  `/usuarios`; en la tabla de usuarios se marcan como «pendiente de rol».
  Al asignar un rol (`/usuarios/rol`) el acceso queda habilitado y el cintillo
  desaparece. Las cuentas LDAPS ya existentes conservan su acceso.

## [0.9.33] — 2026-12-26

### Eliminado

- **Subtítulo de marca duplicado:** se retira «Consola de automatización» de
  debajo de «Plataforma de automatización de tareas» en la barra lateral.

## [0.9.32] — 2026-12-26

### Añadido

- **15 propuestas modernas de login** en `static/prototipos/login/`, con
  galería `index.html`, README y la paleta real de la aplicación.

### Cambiado

- **Renombrado de la interfaz** de «Ansible Control Center» a
  **«Plataforma de automatización de tareas»** en plantillas, login, «Acerca
  de», descargas de progreso, informes PDF, emisor TOTP, prototipos y
  artefactos de despliegue. Se mantienen los nombres técnicos de imágenes y
  servicios para no romper despliegues existentes.

## [0.9.30] — 2026-12-24

### Corregido

- **Referencias de versión en la documentación.** `README.md` y
  `docs/DOCKER.md` citaban `0.9.25` como versión vigente y tag exacto de las
  imágenes; ahora se alinean con `VERSION`.
- Se añade una prueba de regresión que comprueba que las tablas de tags de
  `README.md` y `docs/DOCKER.md` coinciden con `VERSION` y la minor actual.

## [0.9.29] — 2026-12-23

### Corregido

- **Directorio de control SSH de Ansible en contenedor de solo lectura.**
  Ansible intentaba crear `~/.ansible/cp` y fallaba con `Read-only file
  system`. Se fija `ANSIBLE_SSH_CONTROL_PATH_DIR` en `/tmp/ansible-ssh-cp`
  en la imagen, el compose y el entorno de ejecución.

## [0.9.28] — 2026-12-22

### Cambiado

- **Botón «Eliminar grupo» en `/inventario`.** Ahora es un botón pequeño,
  con icono, alineado a la derecha. Antes ocupaba media fila vacía. En los
  grupos Windows comparte fila con el aviso de WinRM.

## [0.9.27] — 2026-12-22

### Corregido

- **Campos desalineados en `/inventario`.** En el alta de host, «IP o rango»
  y «Etiqueta» ya comparten línea de etiqueta e input; el texto de ayuda pasa
  a una línea propia. En la importación CSV ocurre lo mismo con «Grupo de
  destino» y «Fichero CSV».

## [0.9.26] — 2026-12-22

### Eliminado

- **Clave privada SSH (.pem) por grupo.** Se retira el formulario de subida
  en `/inventario`, el aviso de «clave activa», la acción `upload_key` y el uso
  de `ssh_key_path` al ejecutar. La columna `ssh_key_path` se conserva en
  SQLite para no romper bases existentes. Las tareas usan usuario y
  contraseña.

## [0.9.25] — 2026-12-22

### Añadido

- **Verificación en dos pasos (TOTP) configurable.** Un interruptor en
  **Usuarios** (solo el admin local) activa o desactiva la política para toda
  la instalación; se guarda en SQLite y no requiere reiniciar el servicio.
  Con la política activa, un administrador que haya dado de alta el segundo
  factor debe escribir el código de 6 dígitos —o un código de recarga— tras
  la contraseña. El resto de roles no cambia.
- Alta en **Mi cuenta**: clave base32 y enlace `otpauth://` para la app de
  autenticación, confirmación con un código y entrega única de 8 códigos de
  recuperación de un solo uso. Baja con un código vigente, que además invalida
  las sesiones abiertas.
- El secreto TOTP se guarda **cifrado con Fernet** y una clave local `0600`
  (`ACC_TOTP_KEY_FILE`, por defecto en `ACC_DATA_DIR`). Un código no se puede
  reutilizar (`totp_last_step`) y la auditoría registra altas, bajas y fallos.
- Comandos de soporte `flask --app app totp-status` y
  `flask --app app totp-disable USUARIO` para cuando se pierde el dispositivo.
- **Escaneo de vulnerabilidades de las imágenes** en el CI con Trivy
  (`CRITICAL`/`HIGH` con corrección disponible), en la app y en Nginx.

### Cambiado

- Esquema de SQLite v23: columnas TOTP en `users`.
- `totp-status` no imprime secretos ni códigos.

## [0.9.24] — 2026-12-14

### Añadido

- **Desbloqueo manual de cuentas.** Un administrador puede levantar el bloqueo
  por intentos fallidos desde **Usuarios → Desbloquear**, sin esperar a que
  venza `ACC_LOGIN_LOCKOUT_MINUTES` ni cambiar la contraseña. Reinicia el
  contador de fallos, funciona también con cuentas LDAPS y queda registrado en
  la auditoría como `account_unlocked` con el nombre del admin.
- La tabla de usuarios muestra el estado **bloqueada**, la hora de fin del
  bloqueo y los fallos acumulados, además del botón de desbloqueo.
- **Diez propuestas de inicio de sesión** en `docs/propuestas-login/`, con
  galería comparativa: Command Center, Editorial claro, Aurora Glass, Soft Clay,
  Swiss Brutal, Bento Pop, Phosphor Terminal, Nordic Minimal, SaaS Indigo y
  Ops Data. Son HTML autocontenidos, sin CDN ni fuentes externas.

### Cambiado

- **La pantalla de login ya no muestra «Acceso Administrativo» ni
  «Identifícate para gestionar los equipos».** La marca y el formulario se
  explican solos.

### Corregido

- **La imagen ya no incluye `DEPLOYMENT.local.md`.** `.dockerignore` no lo
  excluía, así que el documento local con la contraseña SSH de producción
  quedaba dentro de la imagen al hacer `COPY . .`. Se excluyen también
  `*.local.md`.

## [0.9.23] — 2026-12-08

### Añadido

- **Guía de actualización en producción sin Internet**
  (`docs/ACTUALIZACION_PRODUCCION.md`). Cubre la preparación del paquete, la
  transferencia por un salto SSH, la verificación de sumas, el respaldo, la
  carga de imágenes, la actualización de contenedores y el rollback.
- El paquete offline incluye la guía como
  `05-ACTUALIZACION-PRODUCCION.md` y el arranque rápido la referencia.

### Corregido

- **La verificación de sumas del paquete ya no falla cuando falta `respaldo/`.**
  `export-images.sh` deja de incluir `respaldo/` en `sha256sums.txt`, y
  `actualizar.sh` y `verificar-despliegue.sh` toleran su ausencia, que es lo
  esperado porque la guía pide no transferir ese directorio (contiene copias
  reales con secretos). También se corrige el `--exclude` de `actualizar.sh`,
  que apuntaba a `./respaldos` en vez de `./respaldo`.
- La guía portable y el arranque rápido ya no mencionan el interruptor de
  simulación de la barra superior ni la edición de criticidad/ventana en el
  inventario; reflejan los cambios de 0.9.21 y 0.9.22.

## [0.9.22] — 2026-12-08

### Cambiado

- **La barra superior ya no muestra el interruptor de simulación.** El modo
  DRY RUN sigue disponible, pero se activa o desactiva desde
  **Sistema → Ajustes**. Se elimina también el indicador de simulación de la
  barra superior para dejar el encabezado más limpio.
- **Eliminado el recuadro «Salud del sistema» del pie de la barra lateral.**

## [0.9.21] — 2026-12-08

### Cambiado

- **Inventario más simple: nombre, descripción e IPs o rangos.** El alta de
  grupos ya no solicita plataforma, criticidad ni ventana de mantenimiento.
  Cada grupo muestra una lista de IPs, rangos `inicio-fin` o CIDR, y cada
  entrada conserva su icono de borrado.
- **El campo de dirección usa una máscara y validación en el navegador.** Solo
  admite dígitos, puntos, guiones y barras; al enviar valida una IPv4, un rango
  inclusivo o un CIDR. El servidor vuelve a validar con `pin_target`.
- **Los rangos del inventario se expanden al ejecutar.** Un lote contra un
  grupo convierte cada entrada en hosts individuales, con el límite global de
  `ACC_MAX_HOSTS` y las comprobaciones de allowlist de siempre.

## [0.9.20] — 2026-12-07

### Cambiado

- **El formulario de tarea ya no muestra un selector «Acción» de una sola
  opción.** Las tareas operativas actuales admiten una única acción, así que
  el campo pasa a enviarse como valor oculto y la confirmación sigue mostrando
  su nombre. Si una tarea admite varias acciones, el selector se conserva.

## [0.9.19] — 2026-12-07

### Seguridad

- **Las programaciones de tareas destructivas quedan deshabilitadas por
  defecto.** Una tarea marcada como `destructive` (por ejemplo, el cambio de
  contraseña administrativa) ya no ofrece «Programar», no se puede crear ni
  editar desde el formulario y, si existía una programación previa, el disparo
  la desactiva en vez de ejecutarla. Se habilita de forma consciente con
  `ACC_ALLOW_DESTRUCTIVE_SCHEDULES=1` cuando exista un control humano externo
  que revise cada disparo. Cierra el hallazgo **M1** del informe de seguridad.
- **Cambiar la contraseña invalida las sesiones y cookies «remember».** La
  versión de la credencial (`session_version`, esquema v22) forma parte del
  identificador de sesión de Flask-Login: cualquier sesión emitida antes del
  cambio deja de autenticar. Cierra el hallazgo **M2**.
- La preferencia de tarjetas ocultas se sigue guardando por `user.id`, no por
  el identificador versionado.

### Documentación

- Sincronizados el esquema (`user_version = 22`), el número de pruebas y la
  descripción de concurrencia y plataformas de `docs/ARQUITECTURA.md`.
- La herramienta local de escaneo de red y sus informes se movieron fuera del
  árbol versionado (a `respaldo/`), que ya está ignorado por Git.

## [0.9.18] — 2026-12-07

### Cambiado

- **La tarjeta de tarea ya no muestra los recuadros laterales «Resumen» ni
  «Programación»**: el formulario de configuración pasa a ocupar todo el
  ancho. Programar sigue disponible en el propio formulario («Programar» →
  «Crear programación») y los informes PDF se descargan desde las tarjetas del
  catálogo.

## [0.9.17] — 2026-12-07

### Añadido

- **Opción `ACC_UI_HIDE_PANEL`**: oculta el acceso al **Panel** en el menú
  lateral y en el buscador de comandos, y hace que el inicio de sesión (y los
  mensajes que redirigían al Panel) lleven a **Tareas**. No elimina nada: la
  ruta `/panel` sigue respondiendo a enlaces guardados y con `0` la interfaz
  vuelve a mostrarla. Pensada para desarrollo; en producción queda en `0` por
  defecto.

## [0.9.16] — 2026-12-07

### Corregido

- **La reparación de `/etc/timezone` no corregía la deriva**: `timedatectl
  set-timezone` devuelve 0 sin reescribir el fichero cuando la zona activa ya
  coincide, así que el host seguía fallando en «Verificar /etc/timezone tras la
  reparación». Ahora la reparación escribe el fichero con la zona pedida y el
  playbook termina correctamente (comprobado en 172.17.152.101, que estaba en
  `America/Caracas` con `/etc/timezone` en `America/Havana`).

## [0.9.15] — 2026-12-07

### Corregido

- **Hosts ya correctos abortaban con el error de `/etc/timezone`**: cuando
  `timedatectl` devolvía la zona pedida, la tarea de cambio se omitía y la
  comprobación de persistencia fallaba si el fichero había quedado
  desincronizado por una escritura anterior. Ahora el playbook detecta la
  deriva, reaplica la zona, lo registra como aviso y solo falla si el fichero
  sigue sin coincidir tras la reparación.
- **Contraseña de `sudo` distinta de la de SSH**: si Ansible rechaza la
  contraseña de `sudo`, se reintenta el playbook con el resto de candidatas del
  lote en vez de dar el host por fallido. La contraseña de conexión no cambia.

### Añadido

- La consola y el log del lote indican la acción y el valor aplicados (zona u
  hora), que antes no aparecían en el resumen.
- Las estaciones apagadas o fuera de red se registran como «Estación
  inaccesible» y muestran `INACCESIBLE` en la consola, en lugar de mezclarse con
  los fallos de credenciales o de verificación.
- `docker/actualizar-desarrollo.sh`: sube la versión (opcional), reconstruye y
  redespliega el entorno local, y verifica que la imagen y el contenedor en
  marcha declaran la versión de `VERSION`.
- **Imagen base configurable**: `PYTHON_IMAGE` y `NGINX_IMAGE` permiten
  construir con un registro interno (p. ej. `nexus.etecsa.cu:5000`) en redes sin
  salida a Docker Hub, sin editar los Dockerfile.

### Documentación

- `docs/DOCKER.md` §2.1 explica el acceso a imágenes según la red: espejo
  interno `nexus.etecsa.cu:5000` dentro de la red corporativa `172.17.x.x` y
  Docker Hub directo fuera de ella. `.env.docker.example` recoge las dos
  variantes comentadas.
- `docs/OPERACION.md` §8.11 documenta el servidor de producción (`srv-ansible`,
  `172.29.65.40`), la comprobación de versión y el procedimiento de actualización
  con `docker load` + `docker compose up -d --no-build`. Las contraseñas no se
  guardan en el repositorio.
- `docs/OPERACION.md`, `docs/REFERENCIA.md` y
  `docs/INFORME_TECNICO_SISTEMA.md` actualizados con el reintento de `sudo` y el
  diagnóstico de hosts inaccesibles; `docs/DOCKER.md`, con el script de
  actualización del entorno de desarrollo.

## [0.9.14] — 2026-12-06

### Añadido

- **Selector de usuario y alta en el vault** en la tarjeta «Contraseña
  administrativa»: se elige `ladmin`, `root` u «otro» (nombre manual) y, si el
  usuario efectivo es `ladmin`, aparece la casilla **Añadir la nueva
  contraseña al vault** con el contador actual (`5 → 6`).
- La contraseña solo se añade tras un cambio real y correcto en al menos una
  estación. Si ya existía en el vault no se duplica. Un fallo al escribir el
  vault se registra como aviso y no invalida el cambio de contraseña.
- La contraseña maestra se reutiliza si el origen es el vault; con archivo
  temporal se pide al marcar la casilla. El alta exige rol admin y no está
  disponible en vista previa, DRY RUN ni programaciones.

### Seguridad

- El flag `add_to_vault` viaja en la solicitud de aprobación, pero la
  contraseña nueva y la maestra siguen excluidas de los parámetros y del
  payload persistido. La pantalla de ejecución de una solicitud pide la
  contraseña maestra si la operación aprobada va a escribir en el vault.

### Pruebas

- Cobertura del selector, del alta solo para `ladmin`, del rol admin, de la
  contraseña maestra con archivo temporal, del rechazo en vista previa y DRY
  RUN, y del alta en el vault únicamente cuando el lote tiene algún éxito.

### Documentación

- `docs/OPERACION.md` actualizado con el selector de usuario, la casilla del
  vault y el comportamiento en ejecución manual, aprobaciones y
  programaciones.

## [0.9.13] — 2026-12-06

### Corregido

- **El tapiz ya no desactiva los ajustes del usuario**: el playbook escribe el
  perfil `/etc/dconf/profile/user` garantizando que `user-db:user` sea la
  primera línea. Una versión anterior podía crear el perfil con solo
  `system-db:local`, lo que hacía que GNOME ignorara las preferencias del
  usuario (iconos y posición del Dock, modo oscuro) y pareciera que estaban
  bloqueadas.
- **Base dconf propia**: el tapiz se publica en
  `/etc/dconf/db/acc.d/00-acc-tapiz` (`system-db:acc`) en lugar de
  `/etc/dconf/db/local.d/00-acc-tapiz`, para no activar bloqueos (`locks/`)
  que otras imágenes hayan dejado en la base `local`. El keyfile antiguo se
  retira al migrar y las líneas ajenas del perfil se conservan.
- Si el perfil contenía únicamente `system-db:local` (caso creado por la
  versión anterior de ACC), esa línea se descarta para restaurar los ajustes
  del usuario.

### Pruebas

- Renderizado del perfil dconf para perfil inexistente, perfil estándar,
  perfil roto con solo `local`, orden de `user-db:user` y deduplicación de
  bases.
- La inspección (`estado_tapiz.yml`) comprueba la nueva ruta de la base `acc`.

### Documentación

- Nueva guía [RECUPERACION_TAPIZ_DCONF](docs/RECUPERACION_TAPIZ_DCONF.md) con
  los pasos para recuperar una estación afectada, la reparación manual por SSH,
  la verificación y el tratamiento de bloqueos persistentes.

## [0.9.12] — 2026-12-06

### Añadido

- **Política de host keys configurable** (`ACC_SSH_HOST_KEY_POLICY`):
  - `strict` (por defecto): solo se aceptan hosts cuya huella ya esté en
    `known_hosts`.
  - `accept-new`: OpenSSH registra la huella en el primer contacto sin
    preguntar, pero sigue rechazando un host cuya clave haya cambiado. Es el
    equivalente no interactivo de responder «yes» una sola vez y evita
    pre-registrar cientos de huellas en flotas grandes.
  La política se traduce a `ANSIBLE_SSH_COMMON_ARGS` y se aplica tanto al
  ping como a los playbooks, sin desactivar `ACC_HOST_KEY_CHECKING`.

### Pruebas

- Cobertura de `accept-new`, de que `strict` descarta un
  `ANSIBLE_SSH_COMMON_ARGS` heredado y de la validación del valor.
- El compose de referencia mantiene `strict` por defecto.

## [0.9.11] — 2026-12-06

### Cambiado

- **Se prueban todas las contraseñas candidatas por host**: se elimina el
  tope artificial `ACC_MAX_PASSWORD_ATTEMPTS`. Si una credencial autentica
  pero el playbook falla, se continúa con la siguiente hasta agotar el vault
  o el archivo temporal. La lista sigue acotada por `ACC_MAX_PASSWORDS`
  (200 entradas). Se mantiene el corte cuando el ping falla por un error de
  red, porque probar otra contraseña no resolvería la conectividad.

### Pruebas

- Nueva `test_all_password_candidates_are_tried_per_host`: con 5 candidatas
  y un playbook que falla, se comprueban las 5 en orden.

## [0.9.10] — 2026-11-17

### Añadido

- **Cadena de integridad de auditoría** (esquema v21): cada evento de
  `auth_events` guarda `event_id`, `prev_hash` y `event_hash`
  (`SHA256(prev_hash + evento canónico)`). Se añaden `audit_checkpoints`
  firmados con HMAC y los comandos `flask audit-verify`, `audit-checkpoint` y
  `audit-export` (export JSON con permisos `0600`).
- **Estado «interrumpido»**: las tareas y lotes que quedan a medias por un
  reinicio se distinguen de un fallo real (`interrupted`, mensaje de resultado
  remoto desconocido). No se reintentan automáticamente.
- **Inventario CSV**: exportación (`/inventario/exportar.csv`) e importación
  (`/inventario/importar`) con validación IPv4/allowlist, límites y protección
  frente a fórmulas. La vista muestra la última ejecución y su resultado.
- **Métricas Prometheus** (`/metrics`): protegido por token Bearer o sesión de
  administrador, con etiquetas acotadas. No expone datos personales.
- **API de catálogo** (`/api/catalogo`): contrato JSON de solo lectura
  filtrado por rol.
- **Backup consistente de SQLite** (`flask backup-db`) con `quick_check` y
  permisos `0600`; utilidades `integrity_check` y `checkpoint_wal`.
- Documentación de auditoría en `docs/audit/` y `docs/features/`.

### Corregido

- La vista global del historial conserva `?all=1` en los enlaces al detalle del
  lote y al PDF, de modo que un administrador autorizado ya no recibe 404.
- Los fallos al escribir un evento de auditoría dejan de ignorarse en silencio:
  se registran como advertencia.

### Pruebas

- 17 pruebas nuevas (`tests/test_hardening_2026_11_16.py`); suite completa en
  609 passed, 1 skipped, cobertura 82 %.

## [0.9.9] — 2026-11-16

### Añadido

- **Historial privado por usuario**: cada lote guarda su dueño
  (`execution_batches.owner_user_id`, migración v20). `/ejecuciones`, el
  detalle del lote, los informes PDF y la exportación JSON muestran solo los
  lotes propios; los administradores abren la vista global con `?all=1`. Los
  lotes desatendidos heredan el dueño de la programación que los lanza y el
  historial anterior se atribuye por su operador.
- **`ansible-lint` en CI**: los playbooks se validan con el perfil
  `production` definido en `.ansible-lint`, además del parseo YAML.
- **Paquete de producción completo**: `docker/export-images.sh` incluye ahora
  la checklist de producción (`04-CHECKLIST-PRODUCCION.md`), la CA del
  directorio (`certs-ca/`) y las herramientas `respaldo-datos.sh`,
  `restaurar-datos.sh` y `verificar-despliegue.sh`. El paquete permite migrar
  SQLite, vault y `known_hosts` a otra PC y validar el despliegue antes y
  después de arrancar.
- **Guardas de empaquetado**: el script se niega a exportar con cambios sin
  confirmar (salvo `--allow-dirty`) y verifica que las imágenes declaren la
  misma versión y commit que `VERSION`/`HEAD`.

### Corregido

- **Cuentas desactivadas**: un intento de acceso con una cuenta desactivada ya
  no suma intentos fallidos ni puede bloquearla; se registra como
  `login_disabled` en auditoría y el mensaje al usuario sigue siendo genérico.
- **Error 500 coherente**: las llamadas `fetch`/API reciben JSON también en el
  error interno (mensaje genérico, detalle solo en el log), como ya ocurría con
  400/403/404/429.
- **Playbooks no idempotentes**: se corrigen los hallazgos de `ansible-lint`
  (líneas largas, `shell` innecesario en la detección de `chrony`, `pipefail`
  en la recolección de APT, `changed_when` en el cambio de zona de Windows y
  espaciado Jinja).
- **Valores de ejemplo sin infraestructura interna**: los defaults de LDAPS
  (`ACC_LDAP_URL`, `ACC_LDAP_BIND_DN`, `ACC_LDAP_USER_BASE`) usan
  `example.local`; cada despliegue declara los reales en su entorno.
- **Reintentos con error de conexión**: un fallo de red en el ping ya no prueba
  todas las contraseñas candidatas. Solo se reintenta si Ansible rechaza la
  credencial; un `UNREACHABLE`/timeout detiene los intentos para ese host.
- **Documentación de `known_hosts`**: la guía portable decía que
  `ACC_SSH_HOST_KEYS_AUTO` venía activado cuando el compose lo deja en `0`.
  Ahora describe el valor seguro y cómo precargar huellas verificadas.
- **Contraseña válida reportada como «Sin acceso»**: el ping de Ansible se
  ejecuta con `become` (activado en `ansible.cfg`), pero solo recibía
  `ansible_password`. Cuando la contraseña SSH era correcta, `sudo` pedía la
  suya y el ping fallaba; la app lo interpretaba como credencial inválida y no
  llegaba a probar el playbook. Ahora el ping envía también
  `ansible_become_password` con la misma contraseña, igual que el playbook.
- **Errores de Ansible ilegibles**: se elimina el flag `-o` (`oneline`, obsoleto
  en ansible-core 2.19). Era el que convertía fallos como «sudo: se requiere
  una contraseña» en el mensaje genérico «(traceback unavailable)».

## [0.9.8] — 2026-11-14

### Añadido

- **Cadena de build reproducible**: `requirements.lock` es la fuente de la
  imagen y `requirements.txt` solo declara dependencias de ejecución.
  `requirements-test.txt` (pytest, cobertura, timeout, PyYAML) y
  `requirements-dev.txt` (ruff, black, mypy, bandit, pip-audit) quedan fuera
  de la imagen de producción.
- **CI completo**: matriz de Python 3.12/3.13/3.14, instalación desde el lock,
  auditoría de dependencias, `docker build` de la aplicación y de Nginx, y
  cobertura mínima del 78 %.
- **Cobertura y timeout locales**: `pytest-cov` y `pytest-timeout` con
  `timeout` por prueba y umbral de cobertura, para reproducir el CI.
- **JavaScript estático**: los bloques inline de las plantillas se trasladan a
  `static/js/` (`app-shell`, `panel`, `progress`, `credentials`,
  `schedule-edit`, `tasks`, `theme-preference` y `login`). La configuración
  llega por JSON y `data-*`, sin interpolar Jinja en el JS.
- Aviso de arranque de Gunicorn cuando `ACC_WORKERS > 1`: la cancelación y el
  estado de las tareas siguen viviendo en memoria de cada proceso.
- `LICENSE` con el régimen de uso interno y todos los derechos reservados.

### Cambiado

- `_parse_operation_form` se apoya en `_read_operation_form` y
  `_resolve_operation_target`; el motor de lotes extrae `_wait_for_slot`,
  `_abort_without_slot` y `_classify_host_result`, y la resolución de
  objetivos de `execute_with_progress` pasa a `_resolve_batch_targets`.
- Se sustituyen `except Exception` genéricos por excepciones concretas
  (`sqlite3.Error`, `OSError`, `SMTPException`, `ValueError`/`TypeError`) en
  persistencia de tareas, auditoría de usuarios, notificador, programador y
  pruebas de contraseña. Las fronteras de hilo, el arranque y los callbacks
  conservan la salvaguarda amplia de forma deliberada.

### Corregido

- Las llamadas `fetch`/API que piden JSON reciben una respuesta JSON también
  en el error 404, en lugar de la página HTML.
- Las pruebas de frontend comprueban el JS estático y la configuración JSON
  en lugar de buscar bloques inline que ya no existen.

### Documentación

- `README.md` refleja la suite real (569/570), la versión 0.9.8, el TTL de
  aprobación del compose (30 min) y `ACC_ADMIN_USERNAME` (con `ACC_USERNAME`
  como alias heredado).
- `docs/README.md` enumera las 12 propuestas de interfaz.
- `docs/OPERACION.md`, `docs/AUDITORIA_TECNICA_2026-11-08.md` y la guía
  portable se alinean con el estado real; el arranque rápido generado ya no
  describe la actualización APT como «en preparación» y usa las rutas nuevas
  (`/ejecuciones`, `/sistema`, `/solicitudes`).
- `config.py` acepta `ACC_ADMIN_USERNAME` y mantiene `ACC_USERNAME` como
  alternativa para instalaciones existentes.

## [0.9.7] — 2026-11-14

### Añadido

- **Exportar historial** (`GET /ejecuciones/exportar`) en JSON, disponible
  para cualquier usuario autenticado desde Ejecuciones → Historial.
- **Copia previa al borrado**: antes de eliminar el historial se guarda
  `data/backups/historial-<fecha>.json` (`0600`, escritura atómica). Si la
  copia falla, no se borra nada.
- `docker-compose.secrets.yml` y `docker/generate-secrets.sh`: secretos por
  fichero en `/run/secrets`, sin exponerlos en `docker inspect`.
- `tools/check_permissions.py`: valida los modos de `certs/`, `certs-ca/` y
  `secrets.d/`.
- Gates de calidad en CI con versiones fijadas (`requirements-dev.txt`,
  `mypy.ini`): `ruff`, `black --check`, `mypy` y `bandit`.

### Cambiado

- **WinRM usa 5986 (HTTPS) por defecto** en lugar de 5985. El transporte
  sigue siendo NTLM, pero el canal va cifrado y el certificado se valida.
  En producción el arranque rechaza 5985, `basic` e `ignore` salvo con
  `ACC_WINRM_ALLOW_INSECURE=1` (perfil de laboratorio).
- La CA de LDAPS vive en `certs-ca/` en lugar de `certs/`, para poder
  restringir la clave privada TLS de Nginx sin dejar la aplicación sin CA.

### Corregido

- La purga de datos de demostración usa nombres y operadores exactos: ya no
  borra un operador real llamado `demo.fulano`, un grupo llamado «Demo · …»
  ni un evento real que mencione «[demo]».
- `mypy` vuelve a 0 errores (los tres de `services/demo_data.py`) y `bandit`
  queda sin hallazgos ni comentarios `nosec` en el código de producción.

### Seguridad

- `seed-demo` se niega a sembrar con `ACC_ENV=production` salvo `--force`;
  `--purge` sigue permitido porque solo elimina datos ficticios.

## [0.9.6] — 2026-11-14

### Añadido

- **Borrar historial** en Ejecuciones → Historial, disponible solo para
  administradores. Exige escribir `BORRAR`, conserva los lotes en curso y deja
  un evento `history_cleared` en Auditoría con el número de lotes eliminados.
- Comando `flask --app app seed-demo` para poblar una instalación con grupos,
  hosts, lotes, programaciones, solicitudes y eventos de auditoría ficticios.
  Todo lleva la marca «Demo», las programaciones quedan inactivas y
  `--purge` elimina únicamente esos datos.

### Documentación

- Guía de datos de demostración y borrado del historial en `docs/OPERACION.md`.

## [0.9.5] — 2026-11-13

### Añadido

- Navegación agrupada en **Operación** (Panel, Tareas, Ejecuciones, Inventario
  y Programaciones), **Seguridad** (Solicitudes y Credenciales) y
  **Administración** (Usuarios y Sistema). El menú del avatar queda reservado
  para la cuenta: Mi cuenta, Preferencias y Cerrar sesión.
- **Ejecuciones** unifica los lotes en curso y el historial en pestañas, con
  estadísticas y acceso al progreso de cada lote.
- **Solicitudes** reúne Mis solicitudes y, para administradores, la bandeja de
  Aprobaciones en una sola sección con pestañas y contador de pendientes.
- **Sistema** agrupa Auditoría, Rendimiento, Ajustes y Acerca de en pestañas;
  incluye el estado de LDAPS, la retención de auditoría y el cambio de tema.
- **Credenciales** pasa a ser una sección propia del grupo Seguridad.
- Paleta de comandos con **⌘K / Ctrl+K** para buscar páginas, abrir tareas o
  crear una ejecución, una programación o una credencial.
- Página **Mi cuenta** (`/cuenta`) con identidad, rol, origen de la cuenta y
  preferencias del navegador.
- Selector real de tarea en **Nueva programación**
  (`/programaciones/nueva`), que continúa en el formulario con la opción
  Programar ya seleccionada.

### Cambiado

- **Tareas** usa pestañas Catálogo/Ocultas, búsqueda local y acciones por
  tarjeta (informe, migración, programar y ocultar). Se elimina la vista
  separada de Módulos.
- La barra lateral muestra contadores de solicitudes pendientes y un buscador
  con atajo de teclado.
- Las secciones de Inventario, Programaciones, Usuarios y edición de
  programaciones dejan de mostrar las antiguas pestañas de Configuración.

### Eliminado

- El menú del avatar con Historial, Mis solicitudes, Aprobaciones,
  Credenciales, Configuración, Rendimiento y Acerca de.
- Las plantillas duplicadas `_config_tabs.html`, `modules.html`,
  `history.html`, `mis_solicitudes.html`, `approvals.html`, `audit.html`,
  `metrics.html`, `about.html` y `passwords.html`.

### Compatibilidad

- Las rutas antiguas se conservan como redirecciones permanentes:
  `/history` → `/ejecuciones?tab=historial`, `/modulos` →
  `/tareas?tab=ocultas`, `/aprobaciones` → `/solicitudes?tab=aprobaciones`,
  `/mis-solicitudes` → `/solicitudes?tab=mias`, `/passwords` →
  `/credenciales` (los POST siguen aceptándose), `/audit` →
  `/sistema?tab=auditoria`, `/metricas` → `/sistema?tab=rendimiento`,
  `/configuracion` → `/sistema?tab=ajustes` y `/acerca-de` →
  `/sistema?tab=acerca-de`.

## [0.9.4] — 2026-11-13

### Cambiado

- La interfaz adopta la propuesta «Institucional claro»: barra lateral azul
  marino ETECSA, superficies blancas y azul/cian institucionales en botones,
  enlaces, estados y gráficos.
- El tema claro pasa a ser el predeterminado; el tema oscuro se mantiene
  disponible desde el selector de la barra superior.

## [0.9.3] — 2026-11-13

### Cambiado

- El favicon de la aplicación pasa a ser el icono institucional de ETECSA,
  en 32, 48 y 180 px (este último para `apple-touch-icon`). Origen:
  <https://www.etecsa.cu/sites/default/files/favicon-01_0.png>.

## [0.9.2] — 2026-11-13

### Añadido

- Los informes PDF de ejecución y de migración incorporan el icono azul
  institucional en todas sus páginas.

### Cambiado

- La portada de «Acerca de» usa un resumen más breve de la plataforma.

### Corregido

- La sigla DCTI se desarrolla correctamente como «Dirección Central de
  Tecnologías de la Información» en la vista «Acerca de».
- Los informes de ejecución largos reparten las estaciones en todas sus
  páginas y dejan de generar páginas casi vacías.
- Los campos de la política de mantenimiento del inventario se alinean en una
  sola fila en pantallas medianas y grandes.

## [0.9.1] — 2026-11-13

### Añadido

- Rediseño de la vista «Acerca de» con identidad institucional, información
  del sistema, capacidades operativas, seguridad y contacto de soporte.
- Logotipos institucionales en la barra lateral, el inicio de sesión y
  «Acerca de», con variante azul/negra según el tema claro u oscuro.

### Cambiado

- La marca de la aplicación usa los logotipos oficiales sobre una placa clara
  para conservar el contraste en ambos temas.

## [0.9.0] — 2026-11-13

### Añadido

- **Sistema de versiones**: `VERSION` en la raíz es la fuente única de verdad.
  `acc/version.py` la expone a la aplicación y `/acerca-de` muestra la versión
  y el commit de construcción.
- **Tags de imagen reproducibles**: cada release se publica como
  `ansible-control-center:<versión>`, `<minor>`, `latest` y `sha-<commit>`;
  el paquete offline fija `ACC_IMAGE_TAG` a la versión exacta.
- Labels OCI (`org.opencontainers.image.version`, `revision`, `source`) en las
  imágenes de la aplicación y de Nginx.
- El paquete `dist/hora-admin-despliegue` incluye `VERSION`, la etiqueta
  exacta en `.env.docker.example` y la versión en sus metadatos.

### Cambiado

- `docker/export-images.sh` lee `VERSION`, construye con esa etiqueta y
  exporta todos los tags en el `.tar`.
- La etiqueta `latest` queda como alias de consulta; el despliegue
  reproducible usa siempre la versión exacta.

## [Troceado de `app.py` en el paquete `acc/`] — 2026-11-13

### Cambiado

- `app.py` deja de ser un monolito de ~6.740 líneas: pasa a ser una fachada de
  ~465 líneas que crea la aplicación con `acc.bootstrap.create_app()` y
  reexporta los 191 símbolos históricos.
- La lógica se reparte en `acc/`: dominio (`runtime`, `task_state`, `security`,
  `operations`, `safety`, `approvals`, `scheduling`), ejecución (`execution`,
  `console`) y presentación (`acc/web/*`).
- Las rutas se declaran con los decoradores habituales sobre un
  `RouteRegistry` (`acc/web/registry.py`) y se registran con `add_url_rule`.
  Se conservan los 42 endpoints, sus métodos y todas las referencias de
  `url_for` sin introducir blueprints.

### Añadido

- `tests/test_estructura_app.py`: caracterización del mapa de URLs, comandos
  del CLI, manipuladores de error, orden de hooks, raíz de plantillas/estáticos
  y fachada pública de `app.py`.
- `tools/quality_check.py` y CI (`compileall` y cobertura) incluyen `acc/`.

### Compatibilidad

- Se mantienen `flask --app app …` (`init-db`, `init-admin`, `scheduler`,
  `reconcile-batches`, `sync-known-hosts`) y `gunicorn app:app`.
- Sin cambios de comportamiento, esquema de datos ni dependencias nuevas.

## [Contraseña maestra del vault no persistente] — 2026-11-12

### Seguridad

- Los campos **«Contraseña Maestra del Vault»** de la ejecución de tareas, la
  confirmación de aprobaciones y la gestión del vault ya no se autocompletan ni
  se ofrecen a los gestores de contraseñas del navegador. Se usa
  `autocomplete="new-password"` y marcas para 1Password, LastPass, Bitwarden y
  Proton Pass. El botón del ojo sigue disponible para comprobar lo escrito.
- Un script global limpia cualquier valor que el navegador hubiera
  autocompletado y aplica la misma protección a campos que se añadan en el
  futuro.

## [Usuarios locales gestionables] — 2026-11-12

### Añadido

- **Alta de usuarios locales** desde `/usuarios` con contraseña propia, rol y
  estado inicial. La contraseña debe cumplir `ACC_ADMIN_PASSWORD_MIN_LENGTH`
  (12 por defecto) y el nombre no puede coincidir con una cuenta existente,
  incluida una sombra LDAPS.
- **Cambio de contraseña** de cuentas locales, que también limpia el bloqueo
  por intentos fallidos.
- **Eliminación de cuentas locales** con confirmación por nombre. Sus
  programaciones y grupos privados de inventario se transfieren al
  administrador que ejecuta el borrado.
- Auditoría de las tres acciones (`local_user_created`, `password_changed`,
  `local_user_deleted`).

### Corregido

- El diálogo **Nuevo usuario local** se abría detrás del backdrop: la pantalla
  se oscurecía y no dejaba escribir ni pulsar botones. Los modales se mueven a
  `<body>` al cargar la página para que queden fuera del contexto de
  apilamiento de `.app-shell`, igual que ya se hacía en el panel y en
  credenciales. Afecta también a los diálogos de contraseña y eliminación.

### Seguridad

- Las cuentas LDAPS no admiten contraseña local ni borrado desde la
  aplicación: se validan en el directorio y solo se pueden desactivar.
- Se mantiene la protección del último administrador local activo al
  eliminar, desactivar o retirar el rol admin.

## [Correcciones QA de paralelización] — 2026-11-12

### Corregido

- Las funciones de lote (`_run_preview_batch` y `_run_apply_batch`) declaran
  correctamente su retorno (`str`) y se eliminaron 90 `Optional` implícitos en
  modelos y servicios. mypy queda sin errores.
- Ruff y Black quedan limpios en todo el código Python (0 y 61 archivos sin
  cambios, respectivamente). Se corrigieron variables muertas, accesos a
  `dict.keys()`, aperturas sin contexto y retornos redundantes.
- Bandit sin hallazgos medios ni altos: los dos `B608` de contadores de lote se
  justificaron como falsos positivos. `pip-audit` no encuentra
  vulnerabilidades en 72 paquetes.
- `pytest` se actualiza a 9.0.3 y se valida la suite completa con esa versión.

### Añadido

- Pruebas de cancelación con un host en vuelo, deadline con workers activos,
  liberación del cupo global tras un fallo y migración v17→v18 con datos e
  idempotencia. Documento de hallazgos en
  `docs/QA_2026_11_12_HALLAZGOS.md`.

## [Paralelismo acotado y prueba de carga] — 2026-11-12

### Añadido

- **Paralelismo acotado por lote**: cada lote procesa hasta
  `ACC_BATCH_HOST_CONCURRENCY` hosts a la vez (4 por defecto) en lugar de uno a
  uno. Un semáforo compartido limita a `ACC_GLOBAL_HOST_CONCURRENCY` (8 por
  defecto) los playbooks simultáneos de todos los lotes. La reserva por host,
  la cancelación cooperativa, el presupuesto de tiempo y el registro
  individual se mantienen por host.
- **Planificador dedicado en contenedores**: el entrypoint acepta un comando y
  `docker compose --profile scheduler up -d` añade un servicio que reutiliza la
  imagen y ejecuta `flask --app app scheduler` con `ACC_ROLE=worker`. El
  servicio web debe usar `ACC_ROLE=web` para no duplicar el scheduler.
- **Prueba de carga sintética** (`tools/load_test_concurrency.py`): simula 4
  operadores y lotes concurrentes por la ruta real de cola y reservas, con
  latencia de Ansible simulada. Referencia: 80 hosts bajan de 10,0 s a 3,3 s
  (8,0 → 24,4 hosts/s) al pasar de 1 a 4 hosts por lote.

### Cambiado

- Consola, log y progreso del lote son seguros entre los hilos que procesan
  hosts; SQLite sigue tolerando las escrituras concurrentes con WAL.
- **Orden del detalle del lote**: `execution_hosts.position` (esquema v18)
  conserva el orden de entrada aunque los hosts terminen en otro orden. Los
  lotes antiguos se migran con `position = id`.
- Las vistas previas siguen siendo secuenciales: solo leen estado y no
  consumen el cupo de playbooks.

## [Cola y observabilidad de concurrencia] — 2026-11-12

### Añadido

- **Espera estimada en cola**: una tarea pendiente muestra «En cola (posición
  N, espera ~X)» usando la mediana de duración de los últimos lotes cerrados de
  la misma acción, repartida entre `ACC_JOB_WORKERS`. La estimación se cachea
  30 s para no consultar SQLite en cada tick del SSE.
- **Métricas de cola**: `/metricas` y `/api/metricas` exponen profundidad,
  tareas pendientes/en ejecución, antigüedad del trabajo más antiguo, espera
  media/p50/p95/máximo de los trabajos ya arrancados y hosts reservados.
- **Aviso de hosts ocupados**: el formulario de cada tarea lista los hosts con
  una reserva vigente y advierte de que quedarán omitidos si están en el
  objetivo.
- **Modo simulación por lote**: `apply_host` acepta el modo fijado al arrancar
  la ejecución, de modo que un cambio del interruptor no mezcla hosts
  simulados y reales a mitad de lote.

### Cambiado

- `ACC_JOB_QUEUE_SIZE` pasa de 50 a 10 trabajos en espera. Con lotes de hasta
  una hora, una cola de 50 acumulaba trabajo obsoleto; es preferible rechazar
  pronto con 503 y dejar que el operador reintente.

## [Concurrencia entre operadores] — 2026-11-12

### Añadido

- **Reserva por host (`host_locks`, esquema v17)**: antes de aplicar un
  cambio, el lote reserva la IP. Si otro lote está trabajando en ella, el host
  se registra como `skipped` («Otra operación en curso sobre el host») en vez
  de que dos playbooks compitan y ambos registren éxito. La reserva se libera
  al terminar el host, se renueva antes de cada intento de credencial y caduca
  con `ACC_HOST_LOCK_TTL` (30 min por defecto) si el proceso muere. Las vistas
  previas no reservan porque no modifican nada.
- **Estado real de cola**: una tarea encolada ya no aparece como «en curso».
  Se muestra «En cola» con su posición (1-based), que se actualiza al arrancar
  los trabajos anteriores y no se persiste en SQLite.

### Cambiado

- `ACC_GUNICORN_THREADS` pasa de 4 a 8 por defecto. Cada stream SSE ocupa un
  hilo hasta 90 s; con cuatro operadores mirando el progreso, cuatro hilos
  dejaban la web sin margen para cargar páginas o cancelar.

## [Doble aprobación con 24 h y ejecución desde la solicitud] — 2026-11-11

### Añadido

- **Estado «pendiente de aprobación» con plazo de 24 h**: al enviar una
  tarea destructiva sin aprobación vigente se registra la solicitud y se
  informa de su número, del plazo de decisión (`ACC_APPROVAL_REQUEST_TTL_HOURS`,
  24 h) y de la ventana posterior para ejecutarla. Las solicitudes que nadie
  decide caducan solas al listarlas (`expired`) y dejan de poder aprobarse.
- **Mis solicitudes** (`/mis-solicitudes`): cada operador ve el estado de sus
  propias solicitudes (pendiente, aprobada, rechazada, ejecutada o caducada),
  quién la aprobó, la nota y la fecha límite. Antes la bandeja era solo de
  administradores y el solicitante no tenía forma de saber nada.
- **Ejecución sin rellenar el formulario** (`/mis-solicitudes/<id>/ejecutar`):
  una solicitud aprobada se lanza desde su propio resumen; solo se piden los
  secretos que nunca se guardan (contraseña maestra del vault y, en el cambio
  de contraseña, la nueva). Reutiliza la validación y el hash de parámetros
  originales, así que la aprobación coincide y se consume una sola vez.
- `approvals.payload` guarda el formulario original **sin contraseñas**, el
  token CSRF ni el `operation_id`, para poder reproducir la ejecución.

### Cambiado

- `ACC_APPROVAL_TTL_MINUTES` pasa de 30 a 1440 minutos (24 h) por defecto, de
  modo que una aprobación no se pierde por esperar unas horas.
- Esquema de base de datos v16 (columna `approvals.payload`, migración no
  destructiva).

## [Corrección de LDAPS] — 2026-11-11

### Corregido

- **Activación de LDAPS devolvía 500**: cuando el certificado del directorio lo
  emite una CA que no está en el almacén del sistema, `ldap3` lanza
  `LDAPSocketOpenError` (`CERTIFICATE_VERIFY_FAILED`) al abrir la conexión.
  La excepción escapaba de `services/ldap_auth.py` y la vista `/usuarios/ldaps`
  respondía 500. Ahora `_bind_or_fail` y `test_search_bind` convierten los
  fallos de conexión (socket, TLS, timeout) en `LdapError`, y la vista muestra
  el aviso con la acción sugerida: instalar la CA que emite el certificado en
  `ACC_LDAP_TLS_CA_FILE` (o valorar `ACC_LDAP_TLS_VERIFY=0`).
- Las pruebas nuevas de `tests/test_ldap.py` cubren la conversión del error de
  socket y la activación con CA no confiada (200 con aviso, nunca 500).

### Notas

- Despliegue con CA corporativa: montar el PEM de la CA en el contenedor
  (p. ej. `./certs:/certs:ro`) y apuntar `ACC_LDAP_TLS_CA_FILE` a
  `/certs/ca-etecsa.pem`. El bundle debe incluir la CA intermedia y su raíz.
- El servicio `app` de `docker-compose.yml` ya monta `./certs` en `/certs:ro`,
  de modo que basta con dejar la CA en `./certs/` y fijar
  `ACC_LDAP_TLS_CA_FILE=/certs/ca-etecsa.pem` para que LDAPS valide en
  desarrollo y en producción sin retoques manuales del compose.

## [Documentación de Ansible para redes] — 2026-11-10

### Añadido

- **`docs/ANSIBLE_REDES.md`**: referencia de las operaciones que Ansible puede
  ejecutar sobre switches, routers, firewalls, controladoras Wi-Fi y
  balanceadores. Incluye conexiones (`network_cli`, `netconf`, `httpapi`,
  RESTCONF), requisitos e inventario de ejemplo, colecciones por
  fabricante, catálogo de operaciones clasificado por riesgo, módulos y
  ejemplos de playbook, backup y verificación, rollback por fabricante,
  límites de `check mode`, controles de seguridad y el diseño por fases que
  necesitaría Ansible Control Center para soportar red.
- Enlaces al documento desde `README.md` y `docs/README.md`.

### Notas

- No cambia el comportamiento de la aplicación: hoy ACC solo opera Linux/SSH y
  Windows/WinRM. El documento es la base de diseño para las futuras tarjetas de
  red, empezando por inventario y backup de configuración (solo lectura).

## [Tarjeta Firewall] — 2026-11-10

### Añadido

- **Tarjeta «Firewall»** (solo `admin`, Linux): activa o desactiva el
  firewall de la estación y permite añadir una IP o red de confianza (IPv4,
  IPv6 o CIDR). Detecta **ufw** (Debian/Ubuntu) o **firewalld**; al añadir una
  regla ejecuta `ufw reload` o `firewall-cmd --reload`, que aplica el cambio
  sin cortar la sesión SSH en curso. Se rechazan `0.0.0.0/0` y `::/0`.
- **Vista previa**: `firewall_estado.yml` publica gestor detectado, estado
  activo y reglas de origen actuales; la tarjeta resume si la operación
  cambiará algo.
- **Playbooks** `ansible/firewall.yml` y `ansible/firewall_estado.yml`, con
  comandos por `argv` (sin shell), verificación posterior y marcadores
  `FIREWALL_BEFORE_B64`, `FIREWALL_STATE_B64`, `FIREWALL_CHANGED`,
  `FIREWALL_VERIFIED` y `FIREWALL_ERRORS`.
- **Pruebas** en `tests/test_firewall.py` (25 casos): catálogo, validación de
  operaciones, rechazo de redes abiertas, `_would_change`, decodificación del
  runner, verificación fallida, seguridad de los playbooks y campos del
  formulario. Suite: **399 passed, 1 skipped** (400 recopiladas).

### Cambiado

- `config.py` añade las rutas de los playbooks de firewall.
- `services/task_catalog.py` incorpora `firewall` al catálogo y a la lista de
  tareas activas; las pruebas que fijaban esa lista se actualizan.
- `templates/index.html` añade la operación, el campo de IP y el resumen; el
  valor viaja al motor como `enable`, `disable` o `allow:<ip|red>`.
- `services/pdf_report.py`, `templates/batch.html` y `templates/history.html`
  muestran la etiqueta «Firewall».

### Notas

- «Recargar» es la forma segura de reiniciar el firewall: aplica las reglas
  nuevas sin cortar conexiones establecidas. Si se prefiere un reinicio del
  servicio, basta cambiar `ufw reload` por `systemctl restart ufw` en el
  playbook.
- La tarjeta no es programable: combina operación e IP y reutiliza el secreto
  del vault en la ejecución manual.

## [Despliegue Docker y paquete portátil] — 2026-11-10

### Cambiado

- Imagen `ansible-control-center:latest` reconstruida y contenedores `app` y
  `nginx` recreados desde el código de `010c747`. Verificados `/healthz` por
  HTTPS, `ACC_UI_CONFIG_PANEL=1` dentro del contenedor y las pestañas de
  Configuración en el HTML servido.
- `dist/hora-admin-despliegue/` regenerado con `docker/export-images.sh`:
  apunta a `010c7475ed04`, imágenes `linux/amd64`, tar de 93 MB y
  `sha256sums.txt` verificado. Sigue siendo un artefacto local ignorado por
  Git, por lo que no forma parte de este commit.

### Notas operativas

- `docker-compose.yml` no declara `env_file`: el stack debe arrancar con
  `docker compose --env-file .env.docker up -d`. Sin ese argumento toma los
  valores por defecto de producción (clave y allowlist vacías) y el
  contenedor no supera la validación de seguridad.
- Con el nuevo valor por defecto `ACC_SSH_HOST_KEYS_AUTO=0`, los hosts que no
  estén en `known_hosts` fallan hasta poblarlo (fail-closed esperado). Para
  laboratorio, `docker-compose.lab.yml` o `ACC_SSH_HOST_KEYS_AUTO=1`.

### Reversión

- Interfaz: `ACC_UI_CONFIG_PANEL=0`. Código: `git revert 010c747` o etiqueta
  `pre-modulos`.

## [Configuración con pestañas y panel de Módulos] — 2026-11-10

### Añadido

- **Menú «Configuración» con pestañas**: Inventario, Programaciones,
  Aprobaciones (admin), Credenciales, Usuarios (admin) y Módulos. Sustituye
  los enlaces sueltos que antes colgaban de «Operación»; `/configuracion`
  abre la primera pestaña disponible. Las pestañas se renderizan en servidor
  (cada una es su página) y respetan el rol del usuario.
- **Vista «Módulos»**: cada tarjeta del catálogo incorpora una **×** que la
  quita del panel y la mueve a Módulos; allí un **+** la devuelve. Incluye
  «Restaurar todas» y estados vacíos en ambas vistas.
- **Preferencia por usuario** en `services/modules_panel.py`, almacenada en
  `app_settings` con la clave `ui.modules.hidden.<user_id>`. No se crea tabla
  nueva ni se cambia el esquema (sigue en v15), así que una versión anterior
  del código puede arrancar sobre la misma base de datos ignorando esas filas.
- **Pruebas** en `tests/test_modules_panel.py`: ocultar/restaurar, aislamiento
  entre usuarios, acceso por URL, tarea inexistente, CSRF, «Restaurar todas»,
  pestañas por rol y bandera de reversión.
- Suite: **374 passed, 1 skipped** (375 recopiladas).

### Cambiado

- `templates/base.html`: grupo «Configuración» en el menú; «Seguridad» queda
  con Auditoría y «Sistema» con Rendimiento y Acerca de.
- `templates/tasks.html`: la tarjeta pasa de ser un enlace completo a un
  `article` con enlace interno y botón de ocultar, porque un `<button>` dentro
  de un `<a>` es HTML inválido. Misma apariencia, con la × en la esquina.
- `README.md`, `docs/REFERENCIA.md`, `.env.docker.example` y
  `docker-compose.yml` documentan la función y la variable.

### Reversión

- `ACC_UI_CONFIG_PANEL=0` devuelve el menú anterior, muestra todas las
  tarjetas y desactiva `/modulos` y `/configuracion`, sin tocar la base de
  datos. También se puede revertir el commit completo; los datos de
  preferencias quedan inertes.
- Punto de restauración etiquetado como `pre-modulos` (commit `de13015`).

## [Bloque 0 de seguridad: autorización, TOFU y SMTP] — 2026-11-08

### Seguridad

- **Autorización de tareas (S3).** `/api/task-status/<task_id>`,
  `/progress/<task_id>` y `/progress/<task_id>/events` solo devuelven la tarea
  a su propietario o a un administrador. La regla vive en `_can_view_task`; las
  tareas sin dueño (programaciones desatendidas) quedan reservadas a
  administradores, igual que su cancelación. Quien no tiene permiso recibe el
  mismo `404` que una tarea inexistente, para no confirmar que el identificador
  existe. Antes, cualquier usuario autenticado podía leer la consola y el log
  de una tarea ajena.
- **TOFU SSH desactivado por defecto en Docker (S1).**
  `docker-compose.yml` usa `ACC_SSH_HOST_KEYS_AUTO=0`, alineado con
  `config.py`. El modo automático queda en el nuevo perfil
  `docker-compose.lab.yml`, pensado solo para redes de laboratorio aisladas.
  Un despliegue nuevo exige `known_hosts` pre-poblado o
  `flask --app app sync-known-hosts`.
- **SMTP fail-closed (S4).** Con credenciales SMTP y sin STARTTLS ni TLS
  implícito, el notificador rechaza el envío y deja el motivo en la consola del
  lote, en lugar de transmitir la contraseña en claro. Nueva variable
  `ACC_SMTP_SSL` (activa por defecto en el puerto 465) para SMTPS.

### Añadido

- `docker-compose.lab.yml`: perfil de laboratorio que activa el
  aprovisionamiento automático de `known_hosts`.
- Pruebas de autorización por rol y propiedad (operador, viewer, admin y tarea
  sin dueño) en `tests/test_security.py`, y de SMTP con y sin cifrado en
  `tests/test_ops.py`. Una prueba adicional fija el default de Compose en `0`.

### Cambiado

- `README.md`, `DEPLOYMENT.md`, `docs/DOCKER.md`, `docs/REFERENCIA.md` y
  `.env.docker.example` describen el nuevo default de SSH, el perfil de
  laboratorio, la autorización de tareas y las variables SMTP.
- `docs/AUDITORIA_TECNICA_2026-11-08.md` marca S1, S3 y S4 como corregidos,
  corrige el alcance real de S3 (también afectaba al SSE) y actualiza la nota
  de seguridad a 8,5/10.
- Suite: **365 passed, 1 skipped** (366 recopiladas).

## [Auditoría técnica documentada] — 2026-11-08

### Añadido

- **`docs/AUDITORIA_TECNICA_2026-11-08.md`**: verificación de solo lectura del
  análisis técnico previo sobre `master` (`0a96da7`). Recoge el veredicto por
  área, la evidencia comprobada, las fortalezas, los hallazgos abiertos
  S1–S7 (seguridad), A1–A8 (arquitectura), T1–T3 (pruebas) y D1–D6
  (despliegue/CI), las correcciones al análisis original y un plan de
  corrección por bloques 0–4.
- **Correcciones al análisis original**: el hueco de autorización afectaba a
  `api_task_status`, a la página de progreso y al SSE (no solo al SSE);
  `execute_with_progress` tiene 26 argumentos, no 27; 9 de 24 archivos de
  prueba llevan fecha o nombre de sprint; la suite era 359 passed y 1 skipped.
- **Nota de seguridad ajustada a 8/10** (antes 8,5/10) por los defaults de
  `docker-compose.yml` y el endpoint de estado sin control de propiedad.

### Notas

- Este cambio es **solo documental**: no aplica ninguna de las correcciones
  propuestas. Los hallazgos quedan registrados como abiertos; el bloque 0 del
  plan es la siguiente acción recomendada.
- Índices actualizados en `docs/README.md` y `README.md`.
- **Actualización posterior el mismo día:** se aplicaron S1, S3 y S4; ver la
  entrada «Bloque 0 de seguridad: autorización, TOFU y SMTP».

## [Contraseña administrativa operativa] — 2026-11-07

### Añadido

- **Tarjeta `contrasena` activa** para estaciones Linux, solo para
  administradores y no programable: el secreto no se persiste.
- **Acción `PASSWORD`** en el motor: vista previa de solo lectura con
  `ansible/contrasena_estado.yml`, ejecución con `ansible/contrasena.yml` y
  verificación del estado activo de la contraseña.
- **Usuario configurable** en el formulario (por defecto `ladmin`, ajustable
  con `ACC_OS_PASSWORD_DEFAULT_USER`) y **contraseña repetida** para evitar
  errores de escritura. La longitud mínima se configura con
  `ACC_OS_PASSWORD_MIN_LENGTH` (8 por defecto).
- **Secreto no persistido**: la contraseña va al playbook por el fichero
  temporal de variables `0600`, se entrega a `chpasswd` por `stdin` con
  `no_log: true`, se redacta en la consola y queda excluida de SQLite, del
  historial, de los informes PDF, del vault y de los parámetros de
  aprobación.
- **Vista previa sin secreto**: solo comprueba que el usuario exista y su
  estado. La ejecución real exige contraseña válida y repetida; al ser una
  tarea destructiva, mantiene la doble aprobación de otro administrador.
- **Formulario y etiquetas**: campos de usuario, nueva contraseña y
  repetición; resumen, confirmación, validación en el navegador y etiquetas en
  historial, detalle de lote e informes.
- Pruebas en `tests/test_contrasena_2026_11_07.py` y actualización de las
  listas de tareas activas en `tests/test_catalog_apt_2026_11_07.py` y
  `tests/test_windows.py`; suite completa **359 passed, 1 skipped**.
  Documentación en `README.md` y `docs/OPERACION.md` (§2.9, §3.1, §3.2 y
  §8.6).

## [Actualización del sistema (APT) operativa] — 2026-11-07

### Añadido

- **Tarjeta `apt-upgrade` activa** para estaciones Linux con `apt`, solo para
  administradores y programable desde el formulario existente.
- **Acción `APT`** en el motor: vista previa de solo lectura con
  `ansible/apt_estado.yml`, ejecución con `ansible/apt_upgrade.yml` y hechos
  compartidos en `ansible/tasks/apt_facts.yml`. La actualización usa
  `apt-get upgrade` (`upgrade: safe`), `DEBIAN_FRONTEND=noninteractive`,
  `force-confdef`/`force-confold`, `lock_timeout=300`, sin `dist-upgrade`,
  sin eliminar paquetes y sin reiniciar el host.
- **Política de migración configurable** (`ACC_APT_BLOCKED_OS`): Ubuntu 20.04,
  Linux Mint 20, Linux Lite 5 y MX 19 (`ubuntu:20.04`, `linuxmint:20`,
  `linuxlite:5`, `mx:19`) no se actualizan; también se detecta el codename
  `focal` como respaldo. La app no ejecuta `do-release-upgrade`.
- **Umbral de espacio configurable** (`ACC_APT_MIN_FREE_GB`, 2 GB por
  defecto, editable por ejecución y programación). El umbral efectivo es
  `max(configurado, estimación de APT + margen)` con margen
  `max(20 %, 256 MB)`; si APT no estima, se exige 1 GB adicional. Se
  comprueba el espacio de `/` y de `/var/cache/apt/archives`.
- **Estado “Requiere atención”** (`attention`) con motivos `migration` y
  `space`, separado de “Omitido”. Un lote con éxitos y atenciones queda en
  `partial`.
- **Informes separados**: el informe general incluye las estaciones con
  espacio insuficiente (IP, nombre y motivo); las estaciones que requieren
  migración se descargan en un **PDF de migración** aparte con nombre, IP, SO,
  RAM, CPU, disco, acción recomendada y referencia de 25 GB de Ubuntu Server.
  Rutas `/tarea/<task_id>/migracion.pdf` y
  `/batches/<batch_id>/migracion.pdf`.
- **Formulario y programación**: la tarjeta muestra el umbral mínimo; la
  programación guarda `min_free_gb` en `schedules.params` y la acción `APT`
  con valor `safe`.
- **Notificaciones SMTP** incluyen el contador y las estaciones con atención.
- **Migración SQLite v14 → v15**: columnas `attention_count` en
  `execution_batches` y `min_free_gb` para el umbral del lote.
- Los paquetes pendientes tras la actualización (retenidos o por fases) se
  avisan en consola y en el estado, sin hacer fallar el lote.
- Pruebas en `tests/test_catalog_apt_2026_11_07.py`, actualización de
  `tests/test_safety_2026_11_07.py` (esquema v15) y `tests/test_windows.py`;
  suite completa **344 passed, 1 skipped**. Documentación en `README.md` y
  `docs/OPERACION.md` (§2.8, §3.1, §4.8 y §8.5).

## [Tarjeta Tapiz oficial] — 2026-11-07

### Añadido

- **Tarjeta `tapiz` activa** para estaciones Linux con GNOME: permite subir
  una imagen y aplicarla como fondo de escritorio persistente en una IP o en
  un grupo del inventario.
- **Validación real de imágenes** (`services/wallpaper.py`): firma binaria
  PNG/JPEG/WebP/GIF/BMP, rechazo de SVG y ejecutables, límite
  `ACC_MAX_UPLOAD_BYTES`, almacenamiento privado `0600` fuera de la raíz web y
  borrado al terminar el lote.
- **Vista previa local del tapiz**: al elegir una imagen, la tarjeta muestra
  una miniatura y el nombre del archivo junto al selector de acción. La
  lectura usa `FileReader` en el navegador, respeta la CSP (`img-src data:`) y
  no sube nada hasta confirmar el formulario.
- **Playbooks `ansible/tapiz.yml` y `ansible/estado_tapiz.yml`**: copian la
  imagen, publican el fondo como valor predeterminado del sistema en
  `/etc/dconf/db/local.d/00-acc-tapiz`, ejecutan `dconf update` y aplican el
  cambio a las sesiones GNOME activas con `gsettings`.
- **Marcadores `TAPIZ_*`** en `services/ansible_runner.py`, con inspección de
  solo lectura para la vista previa y verificación de la configuración
  persistente.
- **Informe PDF ampliado**: nueva columna de fecha y hora por estación;
  incluye nombre/IP, estado, causa del error y etiquetas específicas para
  tapiz.
- La tarjeta se marca como **no programable**: una programación no puede
  transportar la imagen subida. `/programaciones` solo lista tareas
  programables.
- Pruebas en `tests/test_tapiz_2026_11_07.py` y documentación en
  `README.md` y `docs/OPERACION.md` (§2.7).
- Regresión corregida: los formularios de una sola acción (tapiz) envían
  `action=WALLPAPER` y el backend mantiene la validación estricta de acciones
  no admitidas para el resto de tareas.

## [Paquete de despliegue actualizado] — 2026-11-07

### Añadido

- La guía portable documenta **Windows/WinRM** (5985/5986, transporte y
  validación de certificado), la **criticidad y ventanas de mantenimiento**,
  la **doble aprobación**, las vistas operativas y el procedimiento manual
  `apt-get` mientras la tarjeta `apt-upgrade` siga en preparación.
- `docker-compose.yml` propaga `ACC_WINRM_*`, `ACC_MAX_HOSTS`,
  `ACC_PLAYBOOK_TIMEOUT`, `ACC_APPROVAL_TTL_MINUTES`, los parámetros de
  verificación de hora/NTP y las métricas, para que definirlos en
  `.env.docker` tenga efecto dentro del contenedor.
- `.env.docker.example` incluye esas variables comentadas con sus valores
  seguros por defecto.
- El arranque rápido del paquete resume el catálogo, Windows, criticidad y
  las vistas principales.

---

## [Tarjeta de actualización del sistema (apt)] — 2026-11-07

### Añadido

- **Tarjeta `apt-upgrade`** en el catálogo, en estado “En preparación”:
  actualización segura de paquetes en hosts Linux, solo para administradores.
- **Playbook `ansible/apt_upgrade.yml`** con `ansible.builtin.apt`:
  `apt-get update` + `upgrade: safe`, `DEBIAN_FRONTEND=noninteractive`,
  `force-confdef`/`force-confold`, `lock_timeout`, sin `dist-upgrade` y sin
  reinicio automático; publica marcadores `APT_*` y avisa de
  `/var/run/reboot-required`.
- Pruebas en `tests/test_catalog_apt_2026_11_07.py` y sección 8.5 de
  `docs/OPERACION.md` con la recomendación `apt-get` frente a `apt`.

> La tarjeta no es ejecutable todavía: el motor de ejecución solo admite las
> acciones `TZ`/`TIME`. Activarla requiere añadir la acción `APT`, su vista
> previa y los marcadores de verificación.

---

## [Mapeo ISO/IEC 27001:2022] — 2026-11-07

### Añadido

- **`docs/ANALISIS_SEGURIDAD_ISO_27001.md`**: autoevaluación del SGSI con
  alcance, metodología, conformidad con las cláusulas 4–10, mapeo de los 93
  controles del Anexo A, borrador de declaración de aplicabilidad (SoA),
  registro de riesgos, plan de acción P0/P1/P2 y métricas propuestas.
- Evidencias reales del repositorio para cada control técnico y brechas
  organizativas identificadas (política, riesgos, incidentes, continuidad,
  proveedores, auditoría interna).
- Enlaces desde el README al nuevo análisis.

> El documento es una autoevaluación y **no** declara conformidad ni
> certificación ISO/IEC 27001.

---

## [Criticidad y ventanas de mantenimiento] — 2026-11-07

### Añadido

- **Criticidad por grupo y host** (`low`, `medium`, `high`, `critical`): el
  host puede heredar la del grupo o sobrescribirla. Se edita desde
  `/inventario` y se muestra en el formulario de ejecución y en las
  programaciones.
- **Ventana de mantenimiento por grupo** en UTC, con días ISO (1=lunes …
  7=domingo), hora de inicio/fin y soporte de ventanas nocturnas. Reglas puras
  en `services/safety.py`, sin dependencias externas.
- **Gate de seguridad en ejecución real**: los hosts `critical` fuera de
  ventana se bloquean antes de consumir idempotencia o aprobaciones; las
  vistas previas y el DRY RUN siguen permitidos. El bloqueo se audita como
  `safety_blocked`.
- **Excepción explícita de administrador** con motivo obligatorio (mínimo 10
  caracteres), auditada como `safety_override` con usuario, objetivo y motivo.
- **Programaciones seguras**: no admiten excepciones; si al vencer caen fuera
  de ventana se posponen con `retry_delay_seconds` hasta la próxima apertura,
  sin desactivarse.
- **Migración v14**: columnas `criticality`, `window_days`, `window_start`,
  `window_end` y `window_note` en `inventory_groups`; `criticality` en
  `inventory_hosts`. Los grupos existentes quedan en `medium` sin ventana.
- Pruebas nuevas en `tests/test_safety_2026_11_07.py` (17 casos).

### Documentación

- README, `docs/OPERACION.md` (§2.4) y este changelog describen la política,
  la excepción auditada y el comportamiento de las programaciones.

---

## [Lecturas compartidas, métricas y SLO] — 2026-11-07

### Añadido

- **Lecturas de tareas desde SQLite**: `_get_task(refresh=True)` adopta la
  instantánea persistida si otra instancia la actualizó; el SSE sondea SQLite
  cuando no hay evento local y evita reenviar el estado sin cambios. Esto
  permite que las lecturas y el progreso funcionen con varios workers web,
  aunque la ejecución y la cancelación sigan siendo por proceso.
- **Instrumentación de latencia por ruta** sin dependencias externas:
  `services/metrics.py`, panel `/metricas` y JSON `/api/metricas` (solo
  `admin`), con media, p50, p95, máximo y errores 5xx.
- **p50/p95 por host en el detalle del lote** a partir de
  `execution_hosts.duration_ms` (`ExecutionBatch.get_duration_stats`).
- **SLO documentados** en `docs/RENDIMIENTO.md`, junto con el procedimiento de
  medición y las limitaciones actuales.
- **Migración v13**: índice `idx_hosts_created_at` para retención y métricas.
- **Nginx**: compresión gzip para HTML/CSS/JS/JSON y caché de estáticos.
- Pruebas nuevas en `tests/test_rendimiento_2026_11_07.py`.

### Cambiado

- `gunicorn.conf.py` documenta el alcance real de `ACC_WORKERS`: seguro para
  lecturas y SSE, pero no para ejecución/cancelación distribuidas.
- README, DEPLOYMENT y `.env*.example` incluyen
  `ACC_REQUEST_METRICS`, `ACC_REQUEST_METRICS_WINDOW` y `ACC_SLOW_REQUEST_MS`.

---

## [Unificado de validación, ownership y mantenimiento] — 2026-11-06

### Añadido

- **Validador único** (`_validate_operation_core`): vista previa, ejecución y
  programaciones comparten tarea activa, acción admitida, valor fijo,
  plataforma del grupo, zona/hora, NTP y usuario. Las programaciones validan
  también la plataforma al crearse y al dispararse.
- **Ownership de cancelación**: `create_task(owner=...)`; un operador solo
  cancela sus tareas y un administrador cualquiera. La cancelación y la
  denegación se registran en `auth_events`; el botón se oculta a quien no
  puede cancelar.
- **Retención periódica** en el bucle del scheduler
  (`ACC_RETENTION_INTERVAL_HOURS`, 24 h) además de la purga al arrancar.
- **Persistencia agrupada**: las actualizaciones de consola/log se escriben en
  SQLite como máximo cada `ACC_TASK_PERSIST_INTERVAL` (2 s); los cambios de
  estado y la finalización se guardan siempre.
- **Gate de calidad** sin dependencias externas (`tools/quality_check.py`) y
  `requirements.lock` con pines exactos de dependencias directas.
- **Análisis de calidad ISO/IEC 25010:2023** en
  `docs/ANALISIS_CALIDAD_ISO_25010.md`, con madurez por característica,
  métricas propuestas y plan priorizado.
- Pruebas nuevas en `tests/test_mejoras_2026_11_06_parte2.py`.

### Cambiado

- El SSE espera un evento por tarea en lugar de `time.sleep(1)` y acota el
  stream a 90 s; el cliente sigue por polling.
- `session.clear()` antes de `login_user()` para evitar fijación de sesión.
- `/acerca-de` usa `datetime.now(timezone.utc)`.

### Corregido

- Eliminados los `assert` de rutas de producción en `app.py`, `models/*.py` y
  `services/*.py`; ahora se usan errores controlados.

## [Correcciones de alta prioridad del análisis 2026-11-06] — 2026-11-06

Análisis completo en
[`docs/ANALISIS_PROFUNDO_2026-11-06.md`](docs/ANALISIS_PROFUNDO_2026-11-06.md).

### Corregido

- **Arranque y scheduler multi-proceso (A1)**: `configure_app()` ejecutaba en
  cada worker la purga de retención, la recuperación de tareas, la
  reconciliación de lotes y el scheduler. Ahora:
  - `ACC_ROLE=all|web|worker|cli` separa web, programador y CLI; `cli` no
    arranca scheduler ni mantenimiento.
  - El scheduler usa un lock `flock` (`scheduler.lock` junto a la base de
    datos) para que solo un proceso programe.
  - `Schedule.claim()` reserva la fila de forma atómica y con caducidad, de
    modo que dos procesos no lanzan el mismo lote (esquema **v12**, columnas
    `claimed_at`/`claimed_by`).
  - La recuperación de tareas y la reconciliación de lotes solo cierran
    registros estancados (`ACC_RECOVERY_STALE_MINUTES`, 15 min por defecto).
  - Nuevo comando `flask --app app scheduler [--once]` para ejecutar el
    programador en un proceso dedicado (`ACC_ROLE=worker`).
- **Rutas de producción fail-closed (A2)**: en producción, si `ACC_DATA_DIR` o
  `ACC_SECRETS_DIR` no son escribibles, la aplicación no arranca. Ya no cae
  silenciosamente a `instance/` para la base, el vault, la clave de sesión ni
  el pepper. El fallback de desarrollo queda limitado por
  `ACC_ALLOW_DEV_FALLBACK`.
- **Aprobaciones ligadas a los hosts autorizados (A3)**: la aprobación de un
  grupo guarda una instantánea ordenada (`target_hosts`) y los metadatos del
  grupo (`group_os_flavor`, `group_connection`). La ejecución manual usa esa
  instantánea: si la membresía cambia después, el hash ya no coincide y se
  exige una nueva aprobación. Las programaciones mantienen la resolución en
  caliente por decisión de producto.
- **Aprobación consumida solo tras encolar (A4)**: el flujo pasa a
  `reserve_if_approved()` → encolar → `confirm_reserved()`. Si la cola está
  llena o el envío falla, `release_reserved()` devuelve la aprobación a
  `approved`. Las reservas abandonadas caducan automáticamente. La ejecución
  manual usa la instantánea aprobada de hosts.
- **LDAP sin texto claro (A5)**: `parse_ldap_url()` rechaza `ldap://` por
  defecto porque envía la contraseña sin cifrar. Solo se admite con
  `ACC_LDAP_ALLOW_INSECURE=1`, y `validate_security_config()` lo exige en
  producción.
- **Backup de `/etc/timezone` siempre actualizado (A6)**: el playbook
  `ansible/cambiar_hora.yml` sobrescribe `/etc/timezone.bak` (`force: true`)
  antes de cambiar la zona, para no entregar al operador una copia obsoleta.

### Añadido

- Variables `ACC_ENV`, `ACC_ROLE`, `ACC_SCHEDULER_ENABLED`,
  `ACC_RECOVERY_STALE_MINUTES`, `ACC_ALLOW_DEV_FALLBACK` y
  `ACC_LDAP_ALLOW_INSECURE` en `.env.example`, `.env.docker.example`,
  `docker-compose.yml` y `DEPLOYMENT.md`.
- Esquema de base de datos **v12** con migración automática desde versiones
  anteriores.
- `tests/test_alta_prioridad_2026_11_06.py` (12 pruebas entre reservas de
  aprobación, instantánea de grupos, claim del scheduler, recuperación de
  registros estancados, rutas fail-closed y LDAP) y actualización de
  `tests/test_ldap.py`.
- Documento [`docs/ANALISIS_PROFUNDO_2026-11-06.md`](docs/ANALISIS_PROFUNDO_2026-11-06.md)
  con la auditoría, el roadmap y el estado de cada corrección.

### Pruebas

- Suite completa: **277 passed, 1 skipped** (`pytest -q`).
- `conftest.py` fija `ACC_ROLE=cli` y `ACC_SCHEDULER_ENABLED=0` para que la
  suite no arranque hilos de fondo ni reclame programaciones.

## [Aprovisionamiento automático de known_hosts] — 2026-11-05

### Corregido

- **Primer SSH fallaba por host key**: con `ACC_HOST_KEY_CHECKING=1` y
  autenticación por contraseña, Ansible rechaza el host si su huella no está
  en `known_hosts`. El `docker-compose.yml` ahora activa
  `ACC_SSH_HOST_KEYS_AUTO=1` por defecto: antes de cada lote se escanean solo
  los hosts cuya huella falte, incluidas IPs nuevas, y se añaden al volumen
  `acc_ssh` de forma atómica y con bloqueo entre procesos.
- **Nuevo comando** `flask --app app sync-known-hosts`: precarga las huellas
  de todos los hosts SSH del inventario.
- Documentadas las variables `ACC_SSH_HOST_KEYS_AUTO` y
  `ACC_KNOWN_HOSTS_FILE` en `.env.example`, `.env.docker.example`,
  `DEPLOYMENT.md` y la guía portable.

## [Corrección de hallazgos de prioridad media] — 2026-11-05

### Corregido

- **Estadísticas de vista previa**: los lotes `preview` conservan ese estado
  al cerrarse y `ExecutionBatch.get_stats()` ya no suma sus fallos a los
  contadores de ejecuciones reales.
- **Programaciones ante errores transitorios**: `Schedule.mark_run()` deja de
  desactivar una agenda por el mero hecho de recibir un error. La cola llena y
  los fallos inesperados del lanzador se reintentan con espera (300 s) y la
  programación sigue activa; los errores permanentes siguen desactivándola.
- **Informe por tarea**: solo se usa el último lote global si es legacy (sin
  `task_id`), y el PDF se etiqueta como “última corrida general”. Nunca se
  presenta el lote de otra tarea como propio.
- **Estado de usuarios**: `usuarios_estado()` consulta la cuenta una sola vez y
  maneja el caso de que ya no exista.
- **WinRM**: la validación del certificado es configurable con
  `ACC_WINRM_SERVER_CERT_VALIDATION` y valor seguro por defecto `validate`.
- **`known_hosts` concurrente**: el ciclo leer-modificar-reemplazar se protege
  con `fcntl.flock()` sobre un fichero `.lock` hermano.
- **Salida de Ansible**: `_run_streaming()` conserva solo las últimas
  `ACC_MAX_OUTPUT_BUFFER_LINES` líneas (2000 por defecto); el callback de
  consola sigue recibiendo todas.
- **Idempotencia**: las reservas de operación se persisten en la nueva tabla
  `operation_ids` (esquema v11), con `INSERT OR IGNORE` atómico y limpieza por
  TTL. Sobreviven a reinicios y son compartidas por varios workers.

### Pruebas

- Nuevas pruebas en `tests/test_db.py`, `tests/test_ops.py`, `tests/test_p4.py`,
  `tests/test_report_about.py`, `tests/test_ssh_host_keys.py`,
  `tests/test_ansible_runner.py` y `tests/test_windows.py`.
  Suite completa: **264 passed, 1 skipped**.

## [Corrección de hallazgos de seguridad y programaciones] — 2026-11-05

### Corregido

- **Clave de cifrado de programaciones**: `services/scheduler.py` creaba la
  clave Fernet asignando `key_file.chmod = key_file.chmod` (no cambiaba los
  permisos) y escribía el fichero con el `umask` del proceso. Ahora se crea de
  forma atómica con `O_EXCL` y modo `0600`, se tolera la carrera entre
  workers y se normalizan los permisos de claves ya existentes. La suite
  verifica el modo `0600`.
- **`known_hosts` automático**: `services/ssh_host_keys.py` usaba una ruta
  incorrecta (`~/.ssh/known_hosts` construida a mano), invocaba `ssh-keyscan`
  con opciones no válidas y tenía código duplicado/inaccesible. Se reescribió
  con la sintaxis correcta (`-p`, `-T`, `-t`), escritura atómica `0600`,
  deduplicación y escaneo paralelo. El aprovisionamiento queda **desactivado
  por defecto** (`ACC_SSH_HOST_KEYS_AUTO=0`) para no debilitar TOFU; se puede
  fijar `ACC_KNOWN_HOSTS_FILE`.
- **Validación de programaciones**: crear o disparar una programación ahora
  aplica las mismas reglas que la ejecución manual (tarea activa, acción
  admitida, valor fijo de la tarea, usuario obligatorio, zona IANA existente,
  formato de hora y bloqueo de `TIME` + NTP `keep`). Una fila antigua o
  editada a mano se desactiva con el error en `last_error` en vez de
  ejecutarse.
- **Valor fijo del catálogo**: el servidor impone `fixed_value` para `TZ`
  (`America/Caracas`); ya no confía en el campo oculto del formulario.
- **Formulario de programaciones**: la operación (`create`/`toggle`/`delete`)
  usa el campo `op`, separado de la acción operativa (`action=TZ|TIME`). Antes
  el alta enviaba dos campos `action` y podía guardar `action="create"`.
- **`init-admin`**: `--role` se aplica también a cuentas existentes (acción
  explícita del operador) y se informa del cambio; `create_or_update` sigue
  sin degradar roles de forma implícita.
- **Dependencia `cryptography`**: se declara explícitamente en
  `requirements.txt` porque `services/scheduler.py` la importa directamente.
- **UI de clave SSH**: se retira `.ppk` del selector de subida; el validador
  solo acepta claves OpenSSH/PEM y el formato PuTTY no es compatible.
- **Import duplicado** de `atexit` en `app.py`.

### Pruebas

- Nuevas pruebas en `tests/test_ops.py`, `tests/test_ssh_host_keys.py` y
  `tests/test_cli_admin.py`. Suite completa: **250 passed, 1 skipped**.

## [Documentación del paquete numerada y sin duplicar] — 2026-11-05

### Cambiado

- El paquete de despliegue (`dist/hora-admin-despliegue/`) ahora lleva los
  documentos **numerados por orden de lectura**: `01-INICIO-RAPIDO.txt`
  (los 5 pasos mínimos, sin repetir las tablas de la guía),
  `02-GUIA-COMPLETA-DESPLIEGUE.md` (antes `DESPLIEGUE.md`, con referencias
  a los otros dos documentos) y `imagenes/03-INFORMACION-IMAGENES.txt`
  (antes `IMAGENES_INFO.txt`). `export-images.sh` elimina los nombres
  antiguos al regenerar sobre un paquete previo.

## [Login corporativo LDAPS y gestión de usuarios] — 2026-11-04

### Añadido

- **Autenticación por LDAPS** (`ACC_LDAP_ENABLED=1`): el login local sigue
  intacto; si la credencial no es local, la app se conecta al directorio
  con el servicio de solo lectura (`rouser`), busca el `uid`
  (`ou=etecsa.cu,ou=people,dc=etecsa,dc=cu`, `objectClass=person`) y valida
  la contraseña con un bind simple del DN del usuario. Construido sobre
  `ldap3` (pura Python, vendada en `vendor/wheels` para builds sin red);
  TLS con CA local vía `ACC_LDAP_TLS_CA_FILE`.
- **Cuentas sombra corporativas**: primer login LDAP crea la cuenta con
  rol `viewer` y sin contraseña local (columna nueva `users.auth_source`,
  migración v10). El admin local promueve el rol en **/usuarios** —
  página nueva solo-admin que lista todas las cuentas (origen, estado, rol
  y último acceso) y permite asignar rol (`viewer`/`operator`/`admin`) y
  activar/desactivar cuentas (protege el propio admin y registra eventos en
  la auditoría).
- **Política de colisión**: un uid del directorio no puede tomar el nombre
  de una cuenta local (p. ej. `admin`): la cuenta local tiene prioridad y
  el login LDAP con ese nombre se rechaza sin tocar el directorio.
- Eventos de auditoría: `ldap_first_login`, `ldap_unreachable`,
  `login_disabled`, `login_rejected_local_account`, `role_updated`,
  `account_state_changed`.
- **Interruptor de acceso en `/usuarios`**: el admin local activa o
  desactiva el login por LDAPS desde la web (el estado persiste en la
  tabla `app_settings`; antes del primer cambio decide
  `ACC_LDAP_ENABLED`). Un usuario LDAP promovido a admin administra
  cuentas y roles, pero no puede conmutar el acceso LDAPS.

### Pruebas

- 25 pruebas nuevas en `tests/test_ldap.py` (cliente con conexión falsa,
  sin red; flujos de primer login, colisión con cuenta local, contraseña
  inválida, unreachable, permisos de /usuarios y cambios de rol).
  Suite completa: 221 passed.

## [Tarjeta única "Zona horaria" (America/Caracas)] — 2026-11-04

### Cambiado

- **Un solo tarjeta activa.** Las dos tarjetas anteriores ("Hora y zona
  horaria" y "Zona horaria (Linux y Windows)") hacían lo mismo a ojos del
  operador; se fusionan en **"Zona horaria"** (`zona-todas`, Linux + Windows)
  con valor **fijo `America/Caracas` (UTC-4)**: el formulario muestra el
  campo de zona en solo lectura y sin opciones NTP/TIME. La tarjeta antigua
  "Hora y zona horaria" sale del catálogo (motor TIME/NTP intacto en
  `cambiar_hora.yml`, cubierto por tests con una tarea solo visible dentro
  de la suite).
- **Permanencia garantizada tras reiniciar**: `timedatectl set-timezone`
  escribe `/etc/timezone` y el symlink de `/etc/localtime`, y el playbook
  además **verifica** que `/etc/timezone` contenga la zona aplicada
  (`failed_when`): si la escritura se perdiera, el host queda marcado
  como fallido.
- **Backup de `/etc/timezone` en la PC del operador**: además del
  `/etc/timezone.bak` local en la estación (ya existente), el playbook hace
  `fetch` de la copia al servidor en
  `ACC_DATA_DIR/timezone_backups/<lote>/<estación>/etc/timezone.bak`
  (volumen Docker `acc_data`, que en este despliegue vive en tu propia
  máquina). Solo Linux: en Windows no existe ese archivo (el estado previo
  queda guardado en la base de datos). `DRY_RUN` no cambia estaciones, y la
  copia solo se trae cuando la zona realmente va a cambiar.

### Pruebas

- 196 pruebas: se actualizan los tests de la tarjeta nueva y retirada, se
  cubren el campo fijo del formulario, la propagación de `acc_backup_dir`
  (Linux sí / Windows no) y el `fetch` + verificación de persistencia del
  playbook.

## [Informe PDF, "Acerca de" y favicon] — 2026-11-04

### Añadido

- **Informe PDF de la última ejecución**: botón "Descargar informe" en cada
  vista de tarea. La ruta `GET /tarea/<task_id>/informe.pdf` genera un PDF A4
  con el resumen de la última corrida de esa tarea (tarea, acción, objetivo,
  operador, credenciales, tipo de corrida, inicio/fin, resultado global) y la
  tabla de estaciones con estado y **motivo breve** (estación apagada o sin
  conexión, credenciales rechazadas, verificación no confirmada, etc.),
  fallidas primero. Culpa por host a partir del texto técnico del error con
  un clasificador (`services/pdf_report.REASON_PATTERNS`); el error original
  sigue disponible en el historial.
- **Generador PDF sin dependencias**: se construye el PDF a mano con fuentes
  base Helvetica y WinAnsiEncoding (acentos y Ñ) — no se añaden librerías de
  pip, así que la imagen sigue construyéndose **sin acceso a red**. Los
  streams van sin comprimir para inspección y pruebas. Paginación, aprontado
  zebra, pies con el organismo y la fecha de generación (hora del servidor).
- **Vínculo lote↔tarea del catálogo**: columna nueva `task_id` en
  `execution_batches` (migración v9 no destructiva); la ruta del informe
  busca la última corrida de esa tarea y, si no existe ninguna (lotes
  anteriores a la migración), recurre a la última corrida global.
- **Página "Acerca de"** (`GET /acerca-de`): muestrea el texto institucional
  *Grupo de Migración a Código Abierto / DCTI - ETECSA* con la **fecha del
  host** (formateada en español, hora local del servidor). Enlace nuevo en
  la barra lateral (sección "Sistema"), visible para todos los roles.
- **Favicon de Ansible**: `static/img/ansible-{48,96}.png` (iconos de
  Icons8) enlazados en el `<head>` (firefox/chrome, apple-touch-icon).

### Cambiado

- `ExecutionBatch.create_batch()` acepta `task_id`; `handle_execution`,
  `_run_scheduler_tick` y `execute_with_progress` la propagan.
- **Motivo limpio en los informes**: el ping fallido guarda el error del
  host (`FAILED`/`UNREACHABLE` de stdout) por delante de los avisos de
  configuración de Ansible (deprecations de stderr), que antes tapaban la
  causa real; si el texto del error solo contiene avisos, el informe dice
  "Motivo desconocido (detalle técnico en el historial)" en vez de mostrar
  el ruido.

## [Multiplataforma Windows/Linux (bloque B)] — 2026-11-04

### Añadido

- **Tarea `zona-todas` (Zona horaria Linux y Windows):** aplica la zona IANA
  (por defecto `America/Caracas`) a estaciones Linux (`timedatectl`) y
  Windows (`ansible.windows.win_timezone`). Solo la acción TZ: no toca
  NTP, ni la hora exacta, ni w32tm. No destructiva, `min_role` operator.
  El mapa IANA→tzutil vive en el playbook (`America/Caracas` →
  `SA Pacific Standard Time`); zonas sin equivalencia se rechazan con
  mensaje claro en vez de aplicar algo incorrecto.
- **Grupos de inventario Windows:** al crear un grupo se elige la
  plataforma (`Linux (Ubuntu) · SSH` o `Windows · WinRM`); la conexión se
  deriva automáticamente (`ssh`/`winrm`) y no se puede configurar una
  contra la otra. La subida de clave SSH se rechaza para grupos Windows
  (autenticación winrm es usuario/contraseña del grupo) y la ficha del
  grupo lo indica en pantalla con el badge de plataforma.
- **Conexión WinRM en el runner:** las variables de conexión
  (`ansible_connection=winrm`, `ansible_port` de `ACC_WINRM_PORT`
  (5985 por defecto), `ansible_winrm_transport` de `ACC_WINRM_TRANSPORT`
  (`basic`/`ntlm`/`credssp`, `ntlm` por defecto) y
  `ansible_winrm_server_cert_validation=ignore`) van siempre por
  extra-vars en fichero `0600`, nunca por línea de comandos. El ping de
  verificación usa el módulo builtin `raw` (`echo PING_OK`), que funciona
  sobre WinRM con solo pywinrm y sin colecciones adicionales.
- **Playbooks Windows dedicados** (`ansible/win_cambiar_zona.yml`,
  `ansible/win_estado_zona.yml`): mismo contrato de marcadores `HORA_*`
  (HORA_BEFORE_B64/HORA_STATE_B64/HORA_CHANGED/HORA_VERIFIED/HORA_ERRORS)
  que el de Linux; `become: false`, sin NTP, solo módulos builtin. La
  inspección Windows publica solo la zona horaria (los demás relojes
  requieren WMI; fuera de fase).
- **Direccionado de playbook por conexión:** con `connection=winrm` el
  runner usa los playbooks Windows automáticamente, tanto en la vista
  previa como en la aplicación.

### Cambiado

- El catálogo declara `platforms` y `actions` por tarea; la validación del
  formulario bloquea la acción no admitida ("La tarea 'X' no admite la
  acción TIME.") y las combinaciones tarea↔plataforma ("La tarea 'Hora y
  zona horaria' no está disponible para el grupo 'Win' (Windows)").
- `templates/index.html` adapta el formulario a tareas de solo TZ: la
  política/servidores NTP, la semántica de hora local y las opciones
  avanzadas (RTC/forzar) solo se muestran en tareas con acción TIME; el
  resumen y los modales defienden elementos ausentes.

### Infraestructura

- `requirements.txt`: `pywinrm>=0.4.3`.
- Los playbooks Windows usan solo módulos builtin (`ansible.builtin.raw` con
  `tzutil`), así que **no** se necesita la colección `ansible.windows` y la
  imagen sigue construyéndose sin acceso a red (la instalación de la colección
  vía `ansible-galaxy` fallaba en redes aisladas; `raw` no exige Python en el
  destino y funciona sobre WinRM). La idempotencia la aporta el playbook:
  leer → comparar → `tzutil /s` solo si difiere → verificar con `tzutil /g`.
- Pruebas: 10 nuevas (`tests/test_windows.py`), total 174. No hay hosts
  Windows reales disponibles: la cobertura winrm es a nivel cmd/payload,
  catálogo y validación de app; la prueba contra una estación real queda
  pendiente de usuario con red.

## [Operación del bloque A] — 2026-11-04

### Añadido

- **Inventario persistente de grupos y hosts** (`GET/POST /inventario`, solo
  lectura para operadores, escritura para admins): grupos con descripción,
  hosts validados como IPv4 al añadirlos y clave SSH opcional por grupo. La
  clave privada se guarda en `SECRETS_DIR/inventory_keys/` con `0600` y nunca
  sale de ahí.
- **Objetivo por grupo en la vista de tarea:** el formulario permite elegir
  entre IP manual (como siempre) o un grupo del inventario. Los hosts se
  leen del inventario **en el momento de ejecutar**, así que el grupo es
  siempre el estado actual; el lote queda registrado con el nombre del grupo
  como objetivo.
- **Programaciones** (`GET/POST /programaciones`): una, diaria o semanal; el
  horario se interpreta en UTC. Un hilo de fondo (`services/scheduler.py`)
  revisa cada 15 s la tabla `schedules` y lanza los lotes por la misma cola
  que la operación manual, con el operador registrado como
  `agenda:<nombre>`. La contraseña maestra del vault se guarda **cifrada con
  Fernet**, con la clave en `SECRETS_DIR/scheduler_password.key` (0600); sin
  ella el disparo falla de forma segura. Un lote no lanza la tarea si su
  tarea dejó de estar activa: la programación se desactiva con error
  registrado.
- **Notificación de lotes por correo (SMTP opcional):** `ACC_SMTP_HOST`,
  `ACC_SMTP_PORT`, `ACC_SMTP_USER`, `ACC_SMTP_PASSWORD`, `ACC_SMTP_FROM`,
  `ACC_SMTP_STARTTLS`, `ACC_NOTIFY_TO` y `ACC_NOTIFY_LEVEL`
  (`off`/`failures`/`all`). Al cerrar cada lote se envía un resumen (con la
  lista de hosts con problema) y un fallo de correo no afecta el resultado
  persistido.
- **Doble aprobación (two-person rule) para tareas destructivas:** tabla
  `approvals` y página `GET/POST /aprobaciones` (solo admins). Una tarea
  marcada como destructiva en el catálogo exige una solicitud aprobada por
  un admin **distinto del ejecutor**; la aprobación caduca al cabo de
  `ACC_APPROVAL_TTL_MINUTES` (30 por defecto) y es de un solo uso. Los
  parámetros de la solicitud se guardan **sin secretos** (hash de
  parámetros) y la ejecución solo procede si el hash coincide.
- **Resultados por host con rol mínimo por tarea:** el catálogo incorpora
  `min_role` y `destructive`; “Hora” queda `operator` no destructiva y las
  tres tareas en preparación quedan `admin`/destructivas. Un `viewer`
  (solo lectura) sigue bloqueado para lanzar Ansible.
- **Re-ejecutar lote:** en la lista de lotes y en la tarjeta de un lote
  terminado (no de vista previa) hay un botón **“Re-ejecutar esta
  configuración”** que reabre el formulario de la tarea con los mismos
  parámetros prellenados.
- **Autenticación SSH por clave:** los playbooks y el ping Ansible aceptan
  `private_key`; la clave viaja por `--extra-vars @fichero 0600` (nunca en la
  línea de comandos) y con clave la contraseña queda solo para sudo.

### Esquema

- Migración v8 (`SCHEMA_VERSION = 8`): tablas `inventory_groups`,
  `inventory_hosts`, `schedules` y `approvals`, todas idempotentes.

### Interfaz

- Navegación nueva: Inventario y Programaciones (visibles a operadores) y
  Aprobaciones (solo admins).
- Plantillas nuevas `inventory.html`, `schedules.html`, `approvals.html` con
  el estilo del resto del sistema y tokens CSRF en todos los formularios.

### Pruebas

- 18 tests nuevos en `tests/test_ops.py`: CRUD de inventario y permisos,
  ejecución e2e por grupo (con hosts leídos del inventario y error de grupo
  vacío), disparo y recurrencia de programaciones, desactivación por tarea
  fuera del catálogo, notificador (silencioso sin SMTP, envío de fallos y
  nivel `all` para vistas previas), ciclo completo de doble aprobación
  (pendiente → decidida → consumida → un solo uso),
  re-ejecutar en lote terminado y ausencia en vista previa, y transmisión de
  la clave SSH a `ansible-playbook` y a los hooks de lote.

## [Catálogo de tareas en tarjetas] — 2026-11-04

### Añadido

- **Portada como catálogo de tareas** (inspirada en la propuesta 11 de
  `docs/propuestas-ui/11-task-hub.html`): la página “Tareas” muestra una
  tarjeta por tarea de Ansible con nombre, icono, chips de estado, playbook y
  acciones. Ninguna tarea se configura en la portada.
- **Vista de detalle por tarea `GET /tarea/<task_id>`:** cada tarjeta conduce
  a su propia página, con enlace **“Volver al catálogo”** en la cabecera y en
  el panel de tareas pendientes. La tarea “Hora y zona horaria” conserva ahí
  todo el flujo existente de TZ/TIME, vista previa, verificación e
  idempotencia; el formulario sigue enviando por `POST /` sin cambios.
- **Registro de tareas `services/task_catalog.py`:** cada tarea es una entrada
  con `id`, `name`, `icon`, `tone`, `summary`, `playbook`, `status`
  (`active`/`planned`), `chips` y `steps`. Añadir una tarea nueva = añadir una
  entrada y su playbook.
- **Cuatro tarjetas en el catálogo:**
  - *Hora y zona horaria* (activa).
  - *Kaspersky Antivirus*, *Contraseña administrativa* y *Tapiz oficial*
    (en preparación): su vista de detalle muestra el plan de lotes previsto y
    un aviso de playbook pendiente; no exponen formulario ni ejecución hasta
    integrar su playbook.
- **Nuevos tests:** catálogo sin formulario, detalle de tarea activa y
  esperada, fallback de id desconocido y acceso sin sesión.

### Añadido (extra catálogo)

- **Botón “Solicitar nueva tarea”** en las acciones de la portada: abre el
  cliente de correo del sistema (p. ej. Thunderbird) vía `mailto:` a
  `luis.rignack@etecsa.cu` con asunto `solicitud de nueva tarea Ansible`.
  Configurable con `ACC_TASK_REQUEST_EMAIL` y `ACC_TASK_REQUEST_SUBJECT`.
- **Hover con color por tarjeta:** al pasar el puntero (o con foco de
  teclado) la tarjeta se tiñe con un degradado de su tono, coloreando
  nombre, icono y chips, con un anillo sutil del mismo tono.

### Cambiado

- La navegación lateral renombra “Panel” a “Tareas” (activa en la portada y
  en la vista de detalle).
- Un id de tarea desconocido redirige al catálogo con un aviso.
- Los scripts de la página de detalle solo se cargan cuando la tarea está
  activa.

---

## [Copia de seguridad de /etc/timezone] — 2026-11-04

### Añadido

- **Backup antes de cambiar la zona horaria:** el playbook copia
  `/etc/timezone` a `/etc/timezone.bak` antes de ejecutar
  `timedatectl set-timezone`. Si el backup ya existe se conserva, para no
  perder la versión original.

---

## [Origen manual automático] — 2026-11-04

### Cambiado

- **Sin selector de origen en el modal:** al cifrar desde “Cifrar y guardar
  contraseñas” el origen se asigna automáticamente como `Manual`. La
  importación de archivos sigue registrándose como `Archivo`.
- El servidor mantiene la validación de orígenes para llamadas directas a la
  API y conserva las etiquetas legibles en la tabla.

---

## [Orígenes de credenciales y visibilidad de contraseñas] — 2026-11-04

### Añadido

- **Origen configurable:** el modal “Cifrar y guardar contraseñas” ofrece
  `Manual`, `Archivo`, `Generada`, `Compartida` y `Otra`. El servidor valida el
  valor contra `PASSWORD_ORIGINS` y lo persiste en SQLite; la tabla muestra la
  etiqueta legible.
- **Botón de ojo:** todos los campos de contraseña (login, contraseña maestra
  del panel, modal de credenciales e importación) permiten mostrar u ocultar el
  texto sin scripts inline y respetando la CSP con nonce.

### Cambiado

- La tabla de credenciales traduce el código de origen a una etiqueta legible.

---

## [Endurecimiento y correcciones] — 2026-11-04

### Seguridad

- **IP del cliente:** `_client_ip()` usa `request.remote_addr` (ya reescrito por
  `ProxyFix`) en lugar de leer el primer valor de `X-Forwarded-For`. Evita
  suplantar la IP y eludir los límites de login, ejecución y vault.
- **Rate limiter acotado:** purga por antigüedad y límite de claves
  (`MAX_KEYS`) para impedir crecimiento de memoria con claves cambiantes.
- **Permisos SQLite:** la base y sus ficheros `-wal`/`-shm` se fuerzan a `0600`.
- **Producción:** se rechaza el arranque si `ACC_COOKIE_SECURE=0`.

### Corregido

- **Modal “Cifrar y guardar contraseñas”:** se mueve al `<body>` para sacarlo
  del stacking context de `.app-shell`; el backdrop de Bootstrap ya no tapa el
  modal ni deja la página aparentemente congelada.
- **Feedback del vault:** el guardado usa un aviso inline en vez de `alert()`
  bloqueante, y muestra los errores del servidor.
- **Vista previa por lotes:** el enlace de repetición usa `batch.time_zone` en
  lugar de la marca de tiempo.
- **NTP idempotente:** la vista previa considera correcta la configuración si
  están todos los servidores deseados (aunque existan otros del sistema) y el
  playbook no marca `ntp_on` como cambio si NTP ya estaba activo.
- **Usuario por defecto:** el formulario usa `ACC_USERNAME` en vez de `ldamin`.

### Cambiado

- **Zonas horarias sugeridas:** solo se listan zonas de América; se mantiene
  `America/Caracas`.
- **Semántica `local` documentada:** se interpreta en la zona seleccionada y se
  aplica el mismo instante a todos los hosts.
- **DRY RUN:** el banner aclara que la simulación no valida conectividad ni
  credenciales y remite a la vista previa real.
- **CI:** `pytest` con cobertura (`pytest-cov`) y umbral mínimo.

### Documentación

- `README`, `docs/ARQUITECTURA.md` y `.env.example` alineados con el
  comportamiento real (hora local y allowlist en producción).

---

## [Rango IPv4 y máscara de objetivo] — 2026-11-04

### Añadido

- **Rango inclusivo `inicio-fin`:** el campo de objetivo acepta, además de IP,
  hostname y CIDR, un rango como `172.17.128.118-172.17.128.235`.
- **Máscara de entrada:** el formulario limita los octetos a 0–255, impide
  caracteres no válidos y valida en vivo el CIDR, el orden del rango y el
  máximo de hosts.
- **Validación de servidor:** `pin_target` y `resolve_target` normalizan y
  expanden el rango, aplicando allowlist, rangos prohibidos y `MAX_HOSTS`.

### Corregido

- El resumen y el modal de confirmación distinguen CIDR y rango inclusivo.

---

## [Interruptor de simulación] — 2026-11-04

### Añadido

- **Interruptor DRY RUN en la interfaz:** un switch en la barra superior
  permite a los administradores activar o desactivar la simulación sin tocar
  variables de entorno ni reiniciar.
- **Persistencia en SQLite:** el estado se guarda en la nueva tabla
  `app_settings` (esquema v7) y se aplica al arrancar; `ACC_DRY_RUN` queda como
  valor inicial si todavía no hay ninguno guardado.
- **Confirmación explícita** al pasar a ejecución real y aviso si hay
  operaciones en curso.
- **Auditoría:** cada cambio se registra como evento `dry_run_on` /
  `dry_run_off`.
- **Permisos:** solo `admin` puede cambiar el modo; el resto de roles ve un
  indicador de solo lectura.

### Corregido

- **Fallback sin JavaScript:** el formulario del interruptor envía también el
  estado desmarcado, de modo que desactivar la simulación funciona aunque el
  navegador no ejecute el script de la interfaz.

---

## [Sprint 0/1] — 2026-11-03

Aplicación de las recomendaciones de la revisión técnica del 3 de noviembre:
contención de red, ciclo de vida de trabajos, corrección DST/NTP, RBAC y
endurecimiento del empaquetado.

### Seguridad de red

- **Allowlist obligatoria en producción:** `ACC_ALLOWED_NETWORKS` vacía
  aborta el arranque con `ACC_ENV=production`.
- **Bloqueo por defecto** de loopback, link-local (incluidos metadatos cloud
  `169.254.169.254`), multicast, reservadas y no especificadas, aunque la
  allowlist las incluya.
- **Fijación de IP:** los hostnames se resuelven una sola vez, se comprueban
  **todas** sus direcciones y se guarda una IP literal para que Ansible no
  vuelva a consultar DNS (anti-rebinding).
- **`TIME` + NTP `keep`:** se rechaza en ejecución con
  `ACC_TIME_REQUIRE_NTP_OFF=1`; la vista previa solo avisa.
- **Tolerancia de hora:** valor por defecto reducido de 120 s a **2 s**.
- **Lock del vault:** escritura serializada con `flock` entre procesos.
- **Entorno mínimo de Ansible:** solo se heredan variables necesarias
  (`PATH`, `HOME`, `LANG`, `TMPDIR`, `ANSIBLE_*`, etc.); no se filtran secretos
  de la aplicación.

### Ciclo de vida y datos

- **Cola acotada de trabajos:** concurrencia y cola máximas, rechazo con error
  claro al llenarse, cancelación cooperativa y apagado ordenado con gracia.
- **Nuevos estados de lote:** `incomplete` (presupuesto agotado) y `cancelled`,
  distintos de `failure`.
- **Retención y límites:** purga de lotes, instantáneas y eventos de acceso;
  recorte de `task_state` y de tareas en memoria.
- **Esquema v6:** roles, bloqueo de cuenta, `auth_events` y columnas de
  prefill del lote (`admin_user`, `password_origin`, `ntp_servers`,
  `sync_rtc`, `force`, `local_fold`, `time_zone`). Una base con versión futura
  aborta el arranque.
- **RBAC y auditoría:** roles `viewer`, `operator` y `admin`; bloqueo
  progresivo tras fallos de login; registro de accesos correctos, fallidos y
  bloqueados en `/audit`. `init-admin` acepta `--role`.

### Hora, DST y NTP

- **Validación real de zona horaria** con `zoneinfo` (rechaza zonas inventadas).
- **Huecos y solapamientos DST:** se rechazan horas inexistentes y horas
  ambiguas sin `fold` explícito; `local_fold=0/1` selecciona la ocurrencia.
- **Instante único:** la app calcula `target_epoch` y lo comparte con el
  playbook, de modo que vista previa y ejecución coinciden.
- **Verificación en dos fases** antes y después de reactivar NTP, con espera
  de asentamiento (`ACC_NTP_SETTLE_SECONDS`).
- **Inspección de servidores NTP** en la configuración estándar de chrony y
  systemd-timesyncd; corregida la ruta de chrony a
  `/etc/chrony/conf.d/90-ansible-control-center.conf`.

### Interfaz, assets y empaquetado

- **Assets locales:** Bootstrap 5.3.2 e iconos servidos desde
  `static/vendor/`; sin CDN ni Google Fonts.
- **CSP estricta:** `default-src 'self'`, nonce para scripts, sin
  `unsafe-inline`; eliminados los `style=` inline y traducidos los estados.
- **Accesibilidad y UX:** `<progress>` nativo, botón de cancelación, enlace de
  prefill del lote ampliado y vistas `403.html` y `audit.html`.
- **Rediseño visual:** sistema de diseño inspirado en `docs/prototipo-ui.html`
  con shell de barra lateral, cabecera, tarjetas elevadas, tablas, formularios,
  banners y páginas de error modernizadas; tema claro/oscuro persistente y
  resumen dinámico de la operación. Todo el estilo vive en `static/css/app.css`
  (sin `style=` inline) y se mantienen las restricciones de CSP.
- **Docker:** `.dockerignore` excluye `dist/`, `*.tar`, `*.tgz` y `*.tar.gz`;
  `docker/export-images.sh` reconstruye desde HEAD por defecto y registra
  commit y estado del árbol en `IMAGENES_INFO.txt`.

### Pruebas

- Nueva cobertura en `tests/test_sprint01.py`: allowlist/loopback/metadatos,
  DNS pinning, DST, formulario, NTP, cola/cancelación, roles/bloqueo/auditoría,
  CSP/assets, lock del vault, entorno de Ansible, estados de lote y esquema
  futuro.
- `tests/test_ssh_container.py`: integración SSH opcional con Docker
  (`ACC_RUN_SSH_TESTS=1`), omitida por defecto.

---


Correcciones de coherencia detectadas en la revisión del proyecto: simulación
honesta, ejecución acotada y contrato playbook→app más estricto.

### Añadido

- **Vista previa real en DRY RUN:** `inspect_host` ejecuta el playbook de solo
  lectura aunque la simulación esté activa (`force_real=True` desde la vista
  previa). Así se detectan hosts caídos y credenciales inválidas en lugar de
  marcar todos como inspeccionados.
- **Presupuesto de tiempo por lote:** `ACC_BATCH_TIME_BUDGET` (3600 s
  por defecto). Al agotarse, los hosts pendientes se registran como `skipped`
  y el lote cierra.
- **Tope de intentos por host:** `ACC_MAX_PASSWORD_ATTEMPTS` (3 por
  defecto), aplicado también a la vista previa.
- **Hostnames en el formulario:** `validate_target` acepta un hostname
  resoluble y comprueba la allowlist contra la IP resuelta.
- **Métricas separadas:** `ExecutionBatch.get_stats` excluye los lotes
  simulados de los contadores reales y los agrega como `simulated`.
- **Tests:** vista previa real en DRY RUN, tope de intentos, presupuesto de
  tiempo, hostname resoluble, verificación obligatoria en la ruta legacy y
  separación de estadísticas simuladas.

### Cambiado

- **Ruta legacy `run_ansible_playbook`:** ya no considera éxito un
  `returncode == 0` sin `HORA_VERIFIED`; alinea su criterio con `apply_host`.
- **`would_change` para NTP `configure`:** conservador si el estado no incluye
  la lista de servidores; no promete “sin cambios” cuando el playbook reescribe
  la configuración.
- **Normalización de booleanos:** `_state_bool` interpreta `"True"`/`"False"`
  serializados por versiones de Ansible con Jinja no nativa.
- **Historial:** los éxitos reales y los hosts simulados se muestran por
  separado; el resumen de un lote simulado empieza por “SIMULACIÓN”.

### Documentación

- `README`, `DEPLOYMENT`, `docs/OPERACION`, `ANALISIS` y
  `docs/ANALISIS_Y_RECOMENDACIONES` actualizados al estado real tras P4.1/P4.2.

---

## [Docker] — 2026-11-03

Empaquetado del proyecto para distribuirlo como imagen y desplegarlo con
Docker Compose y HTTPS.

### Añadido

- **Imagen de la aplicación** (`Dockerfile`): `python:3.12-slim`, usuario sin
  privilegios `hora` (UID/GID 10001), `sshpass`/`openssh-client`, Tini como
  PID 1, Gunicorn `gthread` en el puerto interno 8000 y `HEALTHCHECK` contra
  `/healthz`.
- **Entrypoint** (`docker/entrypoint.sh`): prepara directorios, aplica
  migraciones, crea el administrador inicial si se definió
  `ACC_ADMIN_PASSWORD` y arranca Gunicorn.
- **Nginx con TLS** (`docker/nginx/`): `nginx:1.27-alpine`, generación de
  certificado autofirmado en el primer arranque, redirección HTTP→HTTPS,
  proxy compatible con SSE (`proxy_buffering off`, timeouts de 360 s) y
  `HEALTHCHECK`.
- **`docker-compose.yml`**: app y Nginx, red interna `backend`, volúmenes
  `acc_data`, `acc_secrets`, `acc_logs` y `acc_ssh`; solo Nginx publica
  puertos.
- **Configuración de ejemplo** (`.env.docker.example`) y `.dockerignore`.
- **Empaquetado portable** (`docker/export-images.sh`): construye o reutiliza
  las imágenes y genera la carpeta `dist/ansible-control-center-despliegue/` con las dos
  imágenes en `imagenes/ansible-control-center-images.tar`, su ficha de arquitectura y
  digests, `docker-compose.yml`, `Dockerfile`, `docker/`,
  `.env.docker.example`, un `certs/` vacío, `LEEME.txt`, la guía
  autocontenida `DESPLIEGUE.md` y `sha256sums.txt`. En la PC de destino basta
  `docker load` + `up --no-build`: no hace falta el código fuente ni acceso a
  Docker Hub.
- **Guía portable** (`docker/despliegue-portable.md`): requisitos, instalación
  en 5 pasos, tabla de configuración, certificados, SSH, copias de seguridad,
  actualización, diagnóstico y notas de seguridad, sin depender del repositorio.
- **`GET /healthz`**: comprobación sin autenticación que verifica el proceso y
  el acceso a SQLite, con `Cache-Control: no-store`.
- **Documentación** (`docs/DOCKER.md`): puesta en marcha, certificados,
  primer administrador, `known_hosts`, copias de seguridad, actualización,
  traslado a otra PC sin registro, diagnóstico y notas de seguridad.

### Cambiado

- `README.md` incluye arranque rápido con Docker, endpoint `/healthz` y enlace
  a la guía de despliegue.
- `.gitignore` ignora `.env.docker`, `certs/*.pem`, `dist/` y `*.tar`.

---

## [P4.1] — 2026-11-03

Primera tanda de hardening del roadmap: visibilidad de simulación, semántica
fiel de `restore` y avisos de riesgo.

### Añadido

- **DRY RUN visible y persistido:** banner en el panel, badge en progreso,
  detalle del lote e historial; campo `dry_run` en `execution_batches`
  (esquema v4) y en el estado de la tarea.
- **Aviso `TIME` + `keep`:** si NTP está activo, el playbook añade una
  advertencia de que el reloj puede volver a sincronizarse.
- **Cabecera `Cache-Control: no-store`** en `/api/task-status/<task_id>`.
- **Sesiones acotadas:** `session.permanent` en el login, cookie de sesión de
  8 h por defecto, cookie “recordarme” limitada a 7 días y configuración
  `REMEMBER_COOKIE_SECURE`/`DURATION`.
- **Pepper de hashes:** los hashes de contraseñas candidatas pasan a
  HMAC-SHA256 con pepper persistido en `DATA_DIR` (`ACC_PASSWORD_PEPPER`
  opcional). Se mantiene compatibilidad de lectura y borrado con hashes
  SHA-256 heredados.
- **Reconciliación de lotes huérfanos:** los lotes `running` se marcan como
  `error` al arrancar y con el comando `reconcile-batches`.
- **Allowlist de redes:** `ACC_ALLOWED_NETWORKS` restringe IPs y CIDR
  antes de enumerar o conectar; una entrada inválida impide arrancar.
- **Gunicorn `gthread`:** 4 hilos por worker y `timeout` de 330 s para que el
  SSE no bloquee el resto de peticiones ni muera a los 300 s.
- **Confirmación e idempotencia:** modal de confirmación con objetivo, acción,
  valor y política NTP; UUID oculto por formulario y memoria acotada para que
  un doble envío redirija al progreso existente en vez de crear otro lote.
- **Estado de tareas persistido:** esquema v5 con `task_state`; cada tarea
  guarda una instantánea JSON en SQLite y se recupera si la memoria se pierde.
  Al arrancar se purgan las antiguas (`ACC_JOB_RETENTION_HOURS`) y se
  cierran como error las que quedaron incompletas.
- **CI:** workflow de GitHub Actions con Python 3.11–3.13, compilación,
  validación YAML de Ansible y `pytest`.
- **Tests nuevos:** migración v3→v4, visibilidad/persistencia de `dry_run`,
  ejecución real sin marca, `no-store`, aviso `TIME`+`keep` en vista previa y
  semántica de `restore`/`off`/`configure` en la vista previa, cookies de
  sesión, pepper, allowlist y reconciliación de huérfanos.

### Cambiado

- **`restore` restaura el estado NTP previo:** solo reactiva NTP si estaba
  activo antes; si estaba desactivado, lo deja desactivado. La verificación
  posterior comprueba ambos casos.
- **`_would_change`:** `restore` ya no se considera un cambio neto por sí
  mismo, porque devuelve NTP a su estado inicial.
- El texto de la política NTP y el runbook de reversión reflejan la nueva
  semántica.

### Limitaciones restantes de P4.1

- El SSE y la consola se sirven desde memoria (con snapshots SQLite); varios
  workers seguirían necesitando un almacén compartido.
- La idempotencia de envío es por proceso; al escalar a varios workers hará
  falta un almacén compartido.
- Confirmación de envío e idempotencia de formularios.
- CI con linters, `mypy`, `ansible-lint` y cobertura.

---

## [P4] — 2026-11-03

### Añadido

- **Ejecución en grupo real:** el lote recorre todos los hosts resueltos, no
  solo el primero.
- **Best-effort:** un host inaccesible o un playbook fallido no detiene el
  resto; el estado global agrega éxitos, fallos y errores.
- **Reintento de contraseñas:** si una candidata autentica pero el playbook
  falla o la verificación no coincide, se prueban las siguientes para ese host.
- **Modelo de lote** (`models/batch.py`):
  - `execution_batches`: `batch_id`, operador, objetivo, acción, valor,
    `time_mode`, `ntp_policy`, estado, contadores y fechas.
  - `execution_hosts`: resultado, error, duración, estado previo/posterior,
    hash corto y origen de la contraseña.
- **Vista previa** (`mode=preview`): inspección de solo lectura con
  `inspect_host`, plan `would_change` y lote en estado `preview`. Nunca llama a
  `apply_host`.
- **Verificación posterior:** `timedatectl show`, `date` y `hwclock`; el host
  solo cuenta como éxito si `HORA_VERIFIED` es correcto.
- **Idempotencia:** no se cambia zona horaria ni hora si ya coinciden, salvo
  `force`.
- **Semántica explícita UTC/local** (`time_mode`) para la hora exacta.
- **Política NTP explícita:** `keep`, `off`, `restore` y `configure`, con
  validación de servidores solo para `configure`.
- **Sincronización RTC opcional** (`sync_rtc`).
- **Playbook de inspección** `ansible/estado_hora.yml` y tarea compartida
  `ansible/tasks/leer_estado.yml`.
- **Marcadores de verificación:** `HORA_BEFORE_B64`, `HORA_STATE_B64`,
  `HORA_CHANGED`, `HORA_VERIFIED`, `HORA_ERRORS_B64`, `HORA_WARNINGS_B64` y
  `HORA_DEVIATION`.
- **Rutas nuevas:** `POST /preview`, `POST /execute`, `GET /batches/<batch_id>`
  y `GET /preview/<batch_id>`.
- **Historial por lotes** con contadores, operador, duración y detalle por host.
- **Esquema SQLite v3** con migración no destructiva, índices de lotes y
  `ON DELETE CASCADE` de hosts a lotes.
- **Configuración P4:** `ACC_TIME_TOLERANCE`,
  `ACC_DEFAULT_NTP_SERVERS` y `ACC_MAX_NTP_SERVERS`.
- **Consola de Ansible en vivo:** `run_ansible_playbook`, `inspect_host` y
  `apply_host` aceptan un `line_callback` opcional; `_invoke_playbook` usa
  `Popen` con un hilo lector y entrega la salida línea a línea. Sin callback se
  conserva la ruta `subprocess.run`.
- **Redacción y acotado de la consola:** se ocultan las contraseñas candidatas,
  se compactan los marcadores `HORA_*_B64` y se conservan las últimas 300
  líneas de hasta 500 caracteres.
- **Página de progreso renovada:** consola en vivo, resumen de hitos, metadatos
  del lote, estado global, auto-scroll, limpieza y descarga del log.
- **SSE con fallback a polling:** si `EventSource` falla tres veces, la página
  consulta `/api/task-status/<task_id>` cada 2 s.
- **Tests P4** (`tests/test_p4.py`, `tests/test_ansible_runner.py`): ejecución
  en todos los hosts, best-effort, reintento de contraseñas, vista previa,
  propagación de `time_mode`, política NTP, `sync_rtc`, `force`, streaming de
  salida, timeout del proceso y redacción de la consola.
- **Documentación:** README reescrito, suite `docs/` (índice, arquitectura,
  referencia, operación), análisis profundo y este changelog.

### Cambiado

- El resultado de un host ya no se considera éxito solo por
  `returncode == 0`; `apply_host` exige verificación.
- El historial principal pasa a ser el lote; `executions` se conserva como
  registro heredado por compatibilidad.
- `time_mode` se normaliza a `utc` para la acción `TZ`.
- Los servidores NTP solo se validan cuando la política es `configure`.
- La política NTP por defecto sigue siendo `keep`.

### Corregido

- El lote ya no termina tras el primer host correcto.
- El lote ya no se detiene ante el primer fallo.
- Ya no se pierden credenciales válidas cuando el primer intento de playbook
  falla.
- `TIME` deja de depender implícitamente de la zona local del controlador:
  `utc` fija el mismo instante y `local` es una elección explícita.
- Se registra el estado previo y posterior por host para auditoría y reversión
  manual.

### Limitaciones conocidas de P4

- `DRY_RUN` no se muestra en la interfaz ni se guarda en el lote.
- `TIME` + `keep` puede ser revertido por NTP.
- `restore` reactiva NTP aunque estuviera desactivado.
- Ejecución secuencial, sin cancelación ni reintento selectivo.
- Estado SSE en memoria; sin reconciliación automática de lotes huérfanos.
- Sin retención automática, RBAC, MFA ni allowlist de redes.

---

## [P3] — 2026-11-02

### Añadido

- **CSRF** global para `POST/PUT/PATCH/DELETE`, token de sesión con caducidad y
  comparación en tiempo constante.
- **Rate limiting** en memoria para login, ejecuciones y operaciones de vault.
- **Límites de red:** validación con `ipaddress`, prefijo CIDR mínimo y máximo
  de hosts antes de enumerar.
- **Cabeceras de seguridad:** CSP con nonce, `X-Frame-Options: DENY`,
  `X-Content-Type-Options: nosniff`, `Referrer-Policy`,
  `Permissions-Policy`, HSTS opcional y `Cache-Control: no-store`.
- **Soporte de proxy inverso** con `ProxyFix` opcional.
- **Configuración:** `ACC_CSRF_*`, `ACC_*_RATE_*`,
  `ACC_MIN_CIDR_PREFIX`, `ACC_MAX_HOSTS`,
  `ACC_TRUST_PROXY`, `ACC_CSP_ENABLED`,
  `ACC_SECURITY_HEADERS`, `ACC_HSTS*`.
- Tests de seguridad (`tests/test_security.py`) y de cabeceras.

### Cambiado

- Los errores `400`/`429` devuelven JSON a peticiones AJAX y HTML al resto.
- El login rota el token CSRF.

---

## [P2] — 2026-11-01

### Añadido

- **Vault real** con `ansible-vault`: cifrado, descifrado, importación y
  borrado; escritura atómica y sin persistir la contraseña maestra.
- **Ejecución Ansible real** con `ansible -m ping` y `ansible-playbook`.
- **Inyección segura de credenciales:** ficheros temporales `0600` y
  `--extra-vars @fichero`; nunca en `argv`.
- **Modo temporal `.txt`** procesado en memoria.
- **Historial por host** en SQLite (`executions`) con acción, valor, host,
  resultado y hash corto.
- **Gestión de contraseñas candidatas** con hashes corto y completo.
- **Vista de contraseñas** con alta manual, importación `.txt`/`.yml` y
  borrado.
- **Logging** configurable con rotación.
- Tests de vault, runner de Ansible y servicios.

### Cambiado

- La contraseña de conexión deja de viajar en la línea de comandos.
- El historial muestra el hash corto, no la contraseña.

---

## [P1] — 2026-10-31

### Añadido

- **SQLite centralizado** con conexiones por petición.
- **Migraciones versionadas** mediante `PRAGMA user_version`, no destructivas.
- **WAL** y `busy_timeout` para tolerar concurrencia.
- **Esquema inicial:** `users`, `passwords`, `executions`,
  `execution_summaries`.
- **Índices** de historial y contraseñas.
- Tests de migración, idempotencia y concurrencia.

### Cambiado

- El historial y los usuarios dejan de depender de almacenamiento ad hoc.

---

## [P0] — 2026-10-30

### Añadido

- **Estructura unificada** de la aplicación Flask.
- **Login** con Flask-Login, hash Werkzeug y sesión.
- **Comandos CLI** `init-db` e `init-admin`.
- **Panel de configuración** con objetivo, credenciales, acción y valor.
- **Páginas de error** `400`, `404`, `429` y `500`.
- **Progreso SSE** en `/progress/<task_id>` y estado JSON.
- **Arranque en desarrollo** con `python app.py`.
- Configuración central con rutas de producción y fallback a `instance/`.
- Tests iniciales de login, rutas y cabeceras.

---

## Pendiente (no implementado)

- MFA, aprobaciones y rollback asistido.
- Exportación de historial e inventarios/CSV/grupos/exclusiones.
- API/CLI de ejecución, webhooks y exportación.
- Multiplataforma (RHEL/Rocky, Windows, red).
- Refactor de `app.py` en blueprints y secretos Docker montados como archivo
  (`*_FILE`) en lugar de variables de entorno.
- Linters (`ruff`, `mypy`, `bandit`, `ansible-lint`, `shellcheck`) y pruebas de
  integración SSH/Docker en CI.

Consulta el detalle y la priorización en
[docs/ANALISIS_Y_RECOMENDACIONES.md](docs/ANALISIS_Y_RECOMENDACIONES.md).
