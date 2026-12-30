# Operación y runbook — Plataforma de automatización de tareas

Guía práctica para operar, diagnosticar y mantener Plataforma de automatización de tareas en producción.
Complementa [ARQUITECTURA](ARQUITECTURA.md) y [REFERENCIA](REFERENCIA.md).

> **Antes de operar sobre equipos reales:** confirma que el **Modo simulación**
> está desactivado en **Sistema → Ajustes** (o `ACC_DRY_RUN=0` si aún no hay
> valor guardado), que el host está en `known_hosts` y que tienes
> autorización explícita. La interfaz muestra un banner de simulación, el lote
> guarda `dry_run` y el historial separa hosts reales de simulados. La vista
> previa ejecuta una inspección real de solo lectura incluso en DRY RUN.

---

## 1. Ciclo de vida de un lote

```
Formulario
   │
   ├── mode=preview ──► lote status=preview
   │                      ├── host result=preview (inspección OK)
   │                      └── host result=error   (sin acceso)
   │
   └── mode=execute ──► lote status=running
                          ├── por host: ping + playbook + verificación
                          ├── host result=success | failure
                          └── finish_batch → success | partial | failure | error
```

### 1.1. Creación

`execute_with_progress` resuelve el objetivo, descifra el vault (o usa las
contraseñas temporales), deduplica candidatas y crea el lote con un `batch_id`
UUID antes de tocar ningún host.

Si falla la resolución, el vault o la lista de contraseñas, **no se crea lote**:
la tarea SSE termina en `error`.

### 1.2. Procesamiento por host

Para cada host, en orden secuencial:

1. Se prueba `ansible -m ping` con todas las contraseñas candidatas.
2. La primera que autentica ejecuta `cambiar_hora.yml` mediante `apply_host`.
3. Si el playbook falla o la verificación no coincide, se prueba la siguiente
   candidata para ese mismo host, hasta agotar la lista.
4. Se guarda **un único resultado final** por host en `execution_hosts`, con
   duración, estado previo, estado posterior y error.
5. Se conserva además un registro en `executions` (tabla heredada).

Un fallo de host **no detiene** el lote (best-effort). El lote tiene un
presupuesto total de `ACC_BATCH_TIME_BUDGET` segundos (3600 por
defecto); al agotarse, los hosts pendientes se registran como `skipped` y el
lote cierra en vez de quedar abierto durante horas.

Cada lote procesa hasta `ACC_BATCH_HOST_CONCURRENCY` hosts a la vez (4 por
defecto) y todos los lotes comparten un cupo global de
`ACC_GLOBAL_HOST_CONCURRENCY` playbooks (8 por defecto). La cola de trabajos
sigue limitando cuántos lotes están activos (`ACC_JOB_WORKERS`). Si un host
está reservado por otro lote, se omite sin ocupar un puesto de playbook. Las
vistas previas se ejecutan en serie porque solo leen el estado.

Antes de tocar un host, el lote toma una reserva en `host_locks`
(`ACC_HOST_LOCK_TTL`, 30 min por defecto). Si otro lote ya está trabajando en
la misma IP, este host se registra como `skipped` con el motivo «Otra
operación en curso sobre el host» y el lote continúa con el siguiente. La
reserva se libera al terminar el host, se renueva antes de cada intento de
credencial y caduca sola si el proceso muere. Las vistas previas no reservan
porque no modifican el equipo.

Un lote encolado muestra `En cola` con su posición y una espera estimada
(mediana de los últimos lotes de la misma acción, repartida entre los puestos
de trabajo). La portada del formulario avisa de los hosts reservados en ese
momento. El panel `/sistema?tab=rendimiento` y `/api/metricas` exponen profundidad de cola,
tareas pendientes/en ejecución, espera p50/p95 y hosts reservados.

### 1.3. Cierre

`finish_batch` recalcula contadores desde `execution_hosts`, fija `finished_at`
y deriva el estado global:

| Estado | Significado |
|---|---|
| `preview` | Lote de vista previa (no se aplicó nada) |
| `success` | Todos los hosts procesados terminaron con éxito |
| `partial` | Hay al menos un éxito y algún fallo/error o estación con atención |
| `failure` | Ningún host tuvo éxito |
| `error` | Error global del lote o todos los hosts con resultado `error` |
| `running` | Lote aún abierto (o huérfano; ver §4) |

---

## 2. Operación normal

### 2.1. Antes de ejecutar

- [ ] **Modo simulación** desactivado en **Sistema → Ajustes** si el cambio debe ser real.
- [ ] Hosts accesibles por SSH y presentes en `known_hosts`.
- [ ] Usuario con `sudo`/`become` y contraseña correcta en el vault o `.txt`.
- [ ] Objetivo dentro del rango permitido (`MAX_HOSTS`, `MIN_CIDR_PREFIX`) y,
      si aplica, de `ACC_ALLOWED_NETWORKS`.
- [ ] Acción y valor revisados:
  - `TZ` → zona IANA existente (`America/Caracas`). Antes del cambio, el
    playbook guarda `/etc/timezone` en `/etc/timezone.bak`.
  - `TIME` → `AAAA-MM-DDTHH:MM`; decide `utc` o `local`.
  - `APT` → revisa el umbral de espacio libre y el estado de la estación en
    la vista previa (migración o espacio insuficiente se informan, no se
    ejecutan).
- [ ] Política NTP elegida conscientemente (ver §2.3).
- [ ] Ventana de mantenimiento si el salto de hora puede afectar servicios.
- [ ] Copia reciente de SQLite y del vault.

### 2.2. Vista previa recomendada

Ejecuta primero `mode=preview`. Crea un lote `preview`, inspecciona cada host
con `estado_hora.yml` (solo lectura) y guarda. La inspección se ejecuta de
verdad aunque `DRY_RUN` esté activo: es de solo lectura y así se detectan
hosts caídos o credenciales inválidas:

- estado actual (`before_state`);
- plan calculado (`after_state`): `planned`, `would_change`, acción, valor,
  `time_mode` y `ntp_policy`.

La vista previa **nunca** llama a `apply_host`. Si un host falla en la
inspección, queda como `error` y el resto continúa.

### 2.3. Políticas NTP

| Política | Efecto | Cuándo usarla |
|---|---|---|
| `keep` | No toca NTP | Solo `TZ`; con `TIME` NTP puede revertir el cambio |
| `off` | Desactiva NTP y lo deja off | Equipos que no deben sincronizar |
| `restore` | Desactiva, fija hora y restaura el estado NTP previo | Ajuste puntual sin cambiar el estado final de NTP |
| `configure` | Escribe servidores y activa NTP | Estado final deseado con sincronización |

> **Riesgo `TIME` + `keep`:** si NTP sigue activo, puede corregir
> inmediatamente la hora fijada con `date -s`. La verificación puede pasar por
> tolerancia y el reloj cambiar después. Para `TIME`, usa `off`, `restore` o
> `configure`.
>
> **`restore`:** conserva el estado previo de NTP. Si estaba activo, se
> reactiva tras fijar la hora; si estaba desactivado, sigue desactivado.

### 2.4. Criticidad y ventanas de mantenimiento

> **Interfaz simplificada.** Desde la versión 0.9.21 el formulario de
> `/inventario` solo pide **nombre**, **descripción** y una lista de **IPs o
> rangos**. Ya no expone plataforma, criticidad ni ventana de mantenimiento.
> Los grupos nuevos se crean como Linux/SSH, con criticidad `medium` y sin
> ventana. Las columnas siguen en el modelo y la base de datos para no romper
> instalaciones que ya tuvieran grupos clasificados; si existen, la política se
> sigue evaluando al ejecutar.

El modelo conserva la criticidad (`low`, `medium`, `high` o `critical`) y,
opcionalmente, una ventana en **UTC**. Los hosts pueden sobrescribir la
criticidad del grupo; si el campo queda vacío, heredan.

- **Ventana**: días ISO (`1`=lunes … `7`=domingo), hora de inicio y hora de
  fin. Si `inicio > fin` la ventana cruza medianoche (p. ej. `22:00–06:00`).
- **Bloqueo**: solo los hosts `critical` bloquean una ejecución real fuera de
  la ventana. Los hosts `high` generan aviso; `low`/`medium` no bloquean.
- **Sin ventana**: un grupo `critical` sin ventana avisa pero no bloquea, para
  no romper despliegues existentes.
- **Vista previa y DRY RUN**: nunca se bloquean; permiten comprobar el estado
  sin modificar nada.
- **Excepción**: solo un administrador puede autorizarla, con un motivo de al
  menos 10 caracteres. Queda registrada en `/sistema?tab=auditoria` como `safety_override` con
  el usuario, el objetivo y el motivo. El bloqueo se registra como
  `safety_blocked`.
- **Programaciones**: no admiten excepción. Si al vencer caen fuera de la
  ventana, se posponen hasta la próxima apertura conservando la programación
  activa y dejando el motivo en `last_error`.

El formulario de ejecución sigue mostrando la criticidad y la ventana del
grupo seleccionado antes de enviar, si el grupo las tuviera configuradas.

Cada tarjeta del inventario incluye **Programaciones**, que abre el listado
filtrado por ese grupo. La vista `/programaciones` muestra únicamente las
ejecuciones pendientes y permite editar fecha, repetición y parámetros de cada
una. Para crear una programación nueva, abre la tarea desde el catálogo y usa
**Programar** en «¿Cuándo ejecutar?» o el recuadro **Programación** del panel
lateral; ambos caminos reutilizan la misma validación y la misma ventana de
mantenimiento.

Todas las tareas activas son programables con sus propios parámetros:

- **Zona horaria** y **Actualización del sistema**: valor fijo o umbral de
  espacio, según la tarjeta.
- **Contraseña administrativa**: usuario y nueva contraseña. El secreto se
  guarda cifrado en la programación y solo se descifra al disparar el lote; la
  edición permite conservarlo sin volver a escribirlo. Al ser una tarea
  destructiva, la programación requiere rol admin y se somete a la ventana de
  mantenimiento, sin aprobación manual interactiva.
- **Tapiz oficial**: la imagen se conserva en el directorio privado
  `data/wallpapers/schedules/`. En cada ejecución se copia a un temporal que se
  borra al terminar, de modo que las ejecuciones repetidas siguen teniendo
  imagen. Al editar se puede reemplazar; al eliminar la programación se borra
  la copia persistente.
- **Firewall**: la operación (`enable`, `disable` o `allow:<ip|red>`) se guarda
  y se revalida al disparar, incluida la prohibición de abrir a `0.0.0.0/0`.

**Propiedad por usuario (esquema v19).** Cada programación y cada grupo del
inventario guarda el `owner_user_id` de quien lo creó. Por defecto, cada
usuario ve únicamente sus filas y las marcadas como **compartidas**
(`owner_user_id = 0`), que son las que existían antes de la migración. Un
administrador puede abrir la vista global con `?all=1` en `/programaciones` o
`/inventario`; el listado muestra un aviso y un botón para volver a su vista
personal. Las programaciones siguen reservadas al rol `admin`.

Los **operadores** pueden crear y gestionar sus propios grupos de inventario;
los `viewer` solo consultan. Los grupos compartidos solo los modifica un
administrador. El formulario de tarea ofrece al usuario sus grupos y los
compartidos; un grupo privado de otro usuario se rechaza aunque se envíe su
identificador a mano. Los nombres de grupo y de programación siguen siendo
únicos en toda la instalación; dos usuarios no pueden reutilizar el mismo
nombre aunque sus filas sean privadas.

El **vault de contraseñas sigue siendo compartido**: cualquier usuario
autenticado puede usarlo al ejecutar, pero solo un administrador puede añadir,
importar o eliminar contraseñas desde `/credenciales`.

### 2.5. Durante la ejecución

- La página `/progress/<task_id>` muestra progreso, resumen de hitos y la
  salida de `ansible-playbook` en vivo por SSE.
- La consola permite auto-scroll, limpieza y descarga del log. Los secretos
  conocidos se redactan, los marcadores de estado se compactan y solo se
  conservan las últimas 300 líneas.
- Si el SSE no está disponible, la página reintenta por polling cada 2 s. El
  stream se acota a 90 s y se cierra solo al terminar el lote; si sigue en
  curso, la página continúa por polling.
- Un operador solo puede cancelar las operaciones que lanzó; un administrador
  puede cancelar cualquiera. La cancelación y la denegación quedan auditadas.
- El detalle final está en `/batches/<batch_id>`.
- No cierres el proceso ni reinicies el servicio durante un lote: el estado de
  las tareas vive en memoria y el lote puede quedar `running`.

### 2.6. Después de ejecutar

1. Revisa el estado global y los contadores del lote.
2. Revisa la tabla por host: resultado, duración, error y estados.
3. Si hay `failure`, consulta §4 y §5.
4. Si el cambio era `TIME`, comprueba que el reloj sigue estable (NTP, VM,
   hipervisor).

### 2.7. Tapiz oficial (fondo de escritorio)

La tarjeta **Tapiz oficial** aplica una imagen de fondo en estaciones Linux
con GNOME. Solo se ejecuta manualmente: una programación no puede transportar
la imagen subida.

1. Abre `/tarea/tapiz` y selecciona la imagen (PNG, JPEG, WebP, GIF o BMP;
   máximo `ACC_MAX_UPLOAD_BYTES`, 2 MB por defecto). Al elegirla, la tarjeta
   muestra una **miniatura de vista previa** junto al selector de acción; es
   una lectura local del navegador y la imagen solo se envía al confirmar.
2. El servidor valida la **firma real** del archivo (no el nombre ni el
   `Content-Type`), lo guarda en `ACC_DATA_DIR/wallpapers` con permisos
   `0600` y lo borra al terminar el lote. SVG y ejecutables se rechazan.
3. Elige una IP o un grupo del inventario Linux y pulsa **Vista previa** para
   comprobar la URI actual, o **Ejecutar** para aplicar el cambio.
4. El playbook copia la imagen a `/usr/local/share/backgrounds/acc-tapiz.<ext>`,
   escribe `/etc/dconf/db/acc.d/00-acc-tapiz` (base propia de ACC), ejecuta
   `dconf update` y aplica el fondo a las sesiones GNOME activas con
   `gsettings`. Además reescribe `/etc/dconf/profile/user` para que
   `user-db:user` sea la primera línea y retira el keyfile antiguo de
   `local.d`, de modo que no se desactiven los ajustes del usuario ni se
   activen bloqueos de otras imágenes.
5. La verificación exige que la imagen exista, que la configuración
   persistente contenga la URI y que no haya fallos en las sesiones activas.

La configuración se publica como **valor predeterminado del sistema**, por lo
que el tapiz se conserva tras reiniciar y se aplica a cualquier usuario que
inicie sesión. El botón **Descargar informe** genera el PDF con estación,
fecha/hora, estado y causa del error. No hay soporte para Windows ni para
escritorios distintos de GNOME; en esos casos la estación se reporta como
fallida con la causa correspondiente.

Si tras aplicar el tapiz una estación aparece con el Dock, los iconos o el modo
oscuro bloqueados, sigue la guía
[RECUPERACION_TAPIZ_DCONF](RECUPERACION_TAPIZ_DCONF.md).

### 2.8. Actualización segura del sistema (APT)

La tarjeta **Actualización del sistema** (`apt-upgrade`) aplica
`apt-get upgrade` en estaciones Linux con `apt`. Solo la puede lanzar un
administrador y también admite programación reutilizando el formulario
existente.

1. Abre `/tarea/apt-upgrade`, elige la acción **Actualización segura del
   sistema (APT)** y ajusta el **umbral mínimo de espacio libre (GB)**. El
   valor por defecto es `ACC_APT_MIN_FREE_GB` (2 GB); el rango del formulario
   está acotado por `ACC_APT_MIN_FREE_GB_FLOOR`/`_CEILING`.
2. **Vista previa** inspecciona sin modificar: sistema operativo, nombre,
   RAM, CPU, disco, paquetes pendientes, estimación de descarga/instalación y
   si la estación está bloqueada por política o por espacio.
3. **Ejecutar** actualiza el índice y aplica `upgrade: safe` con
   `DEBIAN_FRONTEND=noninteractive`, `force-confdef`/`force-confold` y
   `lock_timeout=300`. No usa `dist-upgrade`/`full-upgrade`, no elimina
   paquetes y no reinicia.
4. Al terminar, la consola avisa si quedan paquetes pendientes (retenidos o
   por fases) y si existe `/var/run/reboot-required`.

**Política de migración.** Las distribuciones `ubuntu:20.04`,
`linuxmint:20`, `linuxlite:5` y `mx:19` (configurables con
`ACC_APT_BLOCKED_OS`) no se actualizan. Tampoco las versiones cuyo codename
sea `focal`. La estación queda en estado **Requiere atención**, motivo
`migration`, y se incluye en el **informe de migración** con su nombre, IP,
SO, RAM, CPU, disco, acción recomendada y referencia de 25 GB de disco de
Ubuntu Server. La migración se planifica fuera de la plataforma: no se
ejecuta `do-release-upgrade`.

**Política de espacio.** El umbral efectivo es
`max(umbral_configurado, estimación_APT + margen)`, con margen
`max(20 %, 256 MB)`; si APT no estima, se exige 1 GB adicional. Se compara el
espacio libre de `/` y de `/var/cache/apt/archives`. Si no alcanza, la
estación queda en **Requiere atención**, motivo `space`, y aparece con IP,
nombre y motivo en el **informe general** del lote.

Los resultados se ven en `/batches/<batch_id>` y `/ejecuciones?tab=historial`; el botón
**Informe de migración** del detalle (y de la tarjeta) genera el PDF aparte.
Un lote con estaciones correctas y estaciones con atención queda en estado
`partial`.

### 2.9. Contraseña administrativa (Linux)

La tarjeta **Contraseña administrativa** (`contrasena`) cambia la contraseña
de un usuario local en estaciones Linux. Solo la puede lanzar un
administrador. **No se puede programar por defecto**: es destructiva y la
doble aprobación manual no existe en un disparo desatendido. Si se habilita
`ACC_ALLOW_DESTRUCTIVE_SCHEDULES=1` (solo con un control humano externo que
revise cada disparo), la contraseña nueva se guarda cifrada con la
programación y solo se descifra al disparar el lote; el alta en el vault no
está disponible al programar.

1. Abre `/tarea/contrasena`, elige la acción **Cambiar contraseña de usuario
   (PASSWORD)**.
2. Elige el **usuario del sistema**: `ladmin` (por defecto), `root` u
   **otro**. Con «otro» se escribe un nombre local válido
   (`^[a-z_][a-z0-9_.-]{0,31}$`).
3. Escribe la **nueva contraseña** y **repítela**. El servidor exige que
   coincidan y que tengan al menos `ACC_OS_PASSWORD_MIN_LENGTH` caracteres
   (8 por defecto). La contraseña no se recorta ni se muestra en errores.
4. **Vista previa** no pide contraseña: solo comprueba que el usuario exista
   y muestra su estado. Si el usuario no existe, la estación se reporta como
   fallo.
5. Si el usuario efectivo es `ladmin`, un administrador puede marcar
   **Añadir la nueva contraseña al vault**. La casilla muestra el contador
   actual (`5 → 6`).
   - Con origen «Contraseñas guardadas en el sistema» se reutiliza la
     contraseña maestra que ya se escribe en el formulario.
   - Con archivo temporal se pide la contraseña maestra al marcar la casilla.
   - El alta se ejecuta **después** del cambio y solo si al menos una estación
     terminó correctamente. Si la contraseña ya estaba, no se duplica. Un
     fallo al escribir el vault se muestra como aviso y no invalida el cambio.
   - No está disponible en vista previa, en DRY RUN ni en programaciones.
6. **Ejecutar** exige la contraseña. La tarea es destructiva, así que otro
   administrador debe aprobarla antes de que se aplique. La solicitud queda
   **pendiente de aprobación** durante `ACC_APPROVAL_REQUEST_TTL_HOURS` (24 h).
   Cuando se apruebe, entra en **Mis solicitudes**, donde el solicitante la
   ejecuta durante `ACC_APPROVAL_TTL_MINUTES` (24 h por defecto; 30 min en el
   compose incluido) sin repetir el formulario: solo vuelve a escribir la
   contraseña nueva, porque el secreto no se guarda ni en los parámetros ni en
   el payload de la aprobación. Si la solicitud aprobada incluye el alta en el
   vault, también se pide la contraseña maestra.

**Seguridad del secreto.** La contraseña se envía al playbook dentro del
fichero temporal de variables (`0600`) y se entrega a `chpasswd` por `stdin`
con `no_log: true`. No se guarda en SQLite, en el historial, en la consola, en
los marcadores de estado ni en los informes PDF. Solo se guarda en el vault si
marcas explícitamente **Añadir la nueva contraseña al vault** y el cambio
termina bien en al menos una estación. Los parámetros de aprobación solo
contienen el usuario objetivo, el flag de vault y los datos de la operación;
nunca la contraseña nueva ni la maestra.

**Resultado.** El playbook publica `PASSWORD_BEFORE_B64` y
`PASSWORD_STATE_B64` (usuario, existencia, UID, shell y estado de
`passwd -S`) y verifica que la cuenta quede con contraseña activa (`P`) en
`PASSWORD_VERIFIED`. El valor visible del lote es el nombre del usuario.

---

### 2.10. Verificación en dos pasos (TOTP)

**Qué hace.** Añade un segundo factor al inicio de sesión de los
administradores: además de la contraseña, se pide un código de 6 dígitos de una
app de autenticación. Es una **opción configurable**: el administrador local la
enciende o apaga en **Usuarios → Activar/Desactivar verificación en dos pasos**.
La decisión se guarda en SQLite y no requiere reiniciar el servicio.

**Alta de una cuenta.**

1. Entra en **Mi cuenta → Verificación en dos pasos → Activar**.
2. Aparecen la **clave** y el **enlace `otpauth://`**. Añade la cuenta a la app
   (escanea el enlace o escribe la clave a mano).
3. Escribe el código de 6 dígitos para confirmar.
4. Guarda los **códigos de recuperación**: se muestran una sola vez y cada uno
   sirve para un único inicio de sesión.

La baja exige un código vigente o un código de recuperación. Al desactivarla se
cierran todas las sesiones de la cuenta.

**Qué pasa con la política encendida.**

- Un administrador **con alta** debe escribir el código al iniciar sesión.
- Un administrador **sin alta** entra con un aviso persistente. No se bloquea
  el acceso del único administrador; el aviso pide activarla.
- Los roles `operator` y `viewer` no cambian (salvo
  `ACC_TOTP_REQUIRE_ADMIN=0`, que aplica la política a todas las cuentas).

**Buenas prácticas.**

- Sincroniza la hora de los equipos y de los teléfonos: el código depende de
  ella. `ACC_TOTP_WINDOW` (1 por defecto) tolera un paso de 30 s.
- Un código ya usado se rechaza: no se puede reutilizar uno observado.
- El secreto se guarda cifrado con Fernet y una clave local `0600`
  (`ACC_TOTP_KEY_FILE`, por defecto `ACC_DATA_DIR/totp.key`). Incluye esa clave
  en las copias de seguridad; sin ella, los secretos no se pueden descifrar y
  hay que dar de alta de nuevo cada cuenta.
- La auditoría registra `totp_access_changed`, `totp_enabled`, `totp_disabled`,
  `totp_success` y `totp_failure`.

**Si el usuario pierde el dispositivo y los códigos.**

```bash
flask --app app totp-status --username USUARIO   # consulta sin mostrar secretos
flask --app app totp-disable USUARIO --yes       # quita el segundo factor
```

El comando invalida las sesiones de la cuenta y deja el cambio en la auditoría.
Después, el usuario puede volver a darse de alta en **Mi cuenta**.

---

## 3. Interpretación de resultados

### 3.1. Resultado por host

| Resultado | Origen | Interpretación |
|---|---|---|
| `success` | `apply_host` | Playbook ejecutado y verificado (`HORA_VERIFIED`, `TAPIZ_VERIFIED`, `APT_VERIFIED` o `PASSWORD_VERIFIED`) |
| `failure` | `apply_host` | Sin acceso, playbook fallido o verificación incorrecta |
| `error` | Vista previa | No se pudo inspeccionar/autenticar |
| `preview` | Vista previa | Inspección correcta; incluye plan |
| `attention` | `apply_host` | APT no se ejecutó por política: `migration` (distribución bloqueada) o `space` (espacio insuficiente) |
| `skipped` | Reservado | No se usa actualmente en el flujo |

`error` de un host contiene el último error relevante: autenticación,
playbook o verificación. No contiene contraseñas.

### 3.2. Estados antes/después

`before_state` y `after_state` son JSON. En ejecución contienen el estado leído
por el playbook (`timezone`, `ntp`, `ntp_synchronized`, `local_rtc`, `utc`,
`local`, `epoch`, `rtc`). Para `WALLPAPER` contienen `wallpaper_uri`,
`image`, `applied_users` y `session_failures`. Para `APT` contienen
`os_id`, `os_version`, `os_pretty`, `hostname`, `ram_mb`, `cpu_cores`,
`disk_total_gb`, `disk_free_gb`, `pending`, `blocked`, `space_ok`,
`attention_kind`, `attention_reason` y `reboot_required`. En vista previa,
`after_state` es el plan. Para `PASSWORD` contienen `user`, `exists`, `uid`,
`shell`, `status` y, en ejecución, `changed`, `verified` y
`reboot_required`. Para `FIREWALL` contienen `manager` (`ufw`, `firewalld` o
`none`), `active` y `allowed_sources` (IP/redes de origen permitidas). El
secreto nunca aparece en estos estados.

### 3.3. Dónde mirar

```bash
# Log de la aplicación (si LOG_TO_FILE=1)
sudo tail -f /var/log/ansible-control-center/ansible-control-center.log

# Servicio systemd
sudo journalctl -u ansible-control-center -f

# Últimos lotes
sqlite3 /var/lib/ansible-control-center/acc.db \
  "SELECT batch_id, created_at, status, operator, action, value,
          success_count, failure_count, error_count
     FROM execution_batches ORDER BY created_at DESC LIMIT 10;"

# Detalle de un lote
sqlite3 -header -column /var/lib/ansible-control-center/acc.db \
  "SELECT host, result, duration_ms, substr(error,1,120) AS error
     FROM execution_hosts WHERE batch_id='<BATCH_ID>' ORDER BY id;"
```

---

## 4. Diagnóstico de fallos

### 4.1. El lote se queda en `running`

Causas habituales:

- el proceso murió o fue reiniciado durante el lote;
- el worker de Gunicorn alcanzó su `timeout` (330 s por defecto) mientras el
  lote seguía en curso;
- excepción no capturada antes de `finish_batch` (poco probable: hay
  salvaguarda).

Comprobación:

```bash
sqlite3 /var/lib/ansible-control-center/acc.db \
  "SELECT batch_id, created_at, total_hosts,
          success_count + failure_count + error_count + preview_count AS procesados
     FROM execution_batches
    WHERE status='running' AND finished_at IS NULL
    ORDER BY created_at;"
```

No existe reconciliación automática. Procedimiento manual:

1. Confirma que no hay ningún proceso trabajando en ese lote.
2. Revisa `execution_hosts` para saber qué hosts llegaron a procesarse.
3. Si el lote ya no puede continuar, ciérralo de forma explícita:

```sql
UPDATE execution_batches
   SET status='error', finished_at=datetime('now')
 WHERE batch_id='<BATCH_ID>' AND status='running';
```

4. Si el lote ya está terminado, usa **Reintentar hosts fallidos o con
   atención** en su detalle: crea un lote nuevo solo con los hosts
   `failure`/`error`/`attention`, conserva los parámetros estables y vuelve a
   pedir secretos/tapiz. Si el lote quedó atascado en `running`, ciérralo antes
   como se indica arriba y lanza una operación manual con los hosts
   pendientes.

### 4.2. `failure` por autenticación

Síntomas: error de ping, `Permission denied`, `sshpass` ausente, timeout.

- Verifica `sshpass` en el servidor: `command -v sshpass`.
- Comprueba conectividad y puerto 22 desde el servidor.
- Revisa `known_hosts` si `HOST_KEY_CHECKING=1` (primer acceso falla).
- Confirma que la contraseña está en el vault y que la maestra es correcta.
- Si el host aparece como `INACCESIBLE` en la consola, el problema es de red
  (estación apagada, fuera de rango o puerto cerrado), no de credenciales.
- Recuerda que el usuario debe poder usar `sudo`. Se prueba primero la misma
  contraseña que autenticó SSH y, si Ansible responde `Incorrect sudo password`
  o `Missing sudo password`, se reintenta con el resto de candidatas del vault
  hasta que una funcione.

### 4.3. `failure` por playbook o verificación

El aviso «/etc/timezone no coincidía con la zona activa» indica que el cambio
se omitió (la zona ya era la pedida) pero el fichero estaba desincronizado. El
playbook escribe `/etc/timezone` con la zona pedida y continúa; no requiere
intervención. No sirve reaplicar `timedatectl set-timezone`: si la zona activa
ya coincide, systemd devuelve 0 sin tocar el fichero.

- `HORA_VERIFIED=false`: el estado final no coincide con el objetivo.
- Comprueba `before_state`/`after_state` y el campo `error`.
- Causas típicas:
  - NTP activo revirtió la hora (`TIME` + `keep`);
  - VM/hipervisor resincronizó el reloj;
  - `hwclock` no disponible en contenedor;
  - zona horaria inexistente o `tzdata` desactualizado;
  - permisos insuficientes para `timedatectl`/`date`.
- La tolerancia se controla con `ACC_TIME_TOLERANCE` (2 s por defecto).

### 4.4. `partial`

Es el resultado esperado cuando algunos hosts funcionan y otros no. No es un
error del motor: revisa host por host y decide si relanzar el subconjunto.

### 4.5. El progreso SSE no avanza o devuelve 404

- Con `workers=1` y `worker_class=gthread`, el SSE no bloquea otros hilos.
  Como alternativa, consulta `/api/task-status/<task_id>`.
- Si el proceso se reinició, `_tasks` se perdió: el SSE devolverá 404 aunque el
  lote siga en la base de datos.
- Si el lote terminó, abre `/batches/<batch_id>` directamente.

### 4.6. Lote atascado en `running`

Al arrancar, solo se marcan como `error` los lotes `running` **sin actividad
reciente** (ni resultados de host dentro de `ACC_RECOVERY_STALE_MINUTES`, 15
min por defecto); así un worker no cierra un lote que otro está ejecutando.
También puedes forzar la reconciliación manualmente:

```bash
sudo -u ansible-control-center .venv/bin/flask --app app reconcile-batches
```

### 4.7. “Éxito” en modo simulación

Con `ACC_DRY_RUN=1` el resultado del cambio se simula: no se toca el
host. El panel y el detalle muestran el badge `DRY RUN`, el lote guarda
`dry_run` y el historial separa los hosts simulados de los reales. El modo se
captura al arrancar el lote, así que un cambio del modo no mezcla hosts
simulados y reales dentro de la misma ejecución; además, el cambio se
rechaza con 409 mientras haya tareas en cola o en ejecución. Aun así,
**comprueba el modo antes de dar un cambio por real**: el estado `success` de
un lote simulado no significa que la hora se haya aplicado.

La vista previa es la excepción: su playbook de inspección es de solo lectura y
se ejecuta de verdad incluso en `DRY_RUN`, para detectar hosts caídos o
credenciales inválidas.

### 4.8. `attention` en la tarjeta APT

Una estación pasa a **Requiere atención** cuando la política decide no
actualizarla. No es un fallo del motor ni cuenta como error:

- `migration`: Ubuntu 20.04, Linux Mint 20, Linux Lite 5, MX 19 o codename
  `focal`. Revisa el **informe de migración**; el espacio también aparece en
  el informe general.
- `space`: el espacio libre de `/` o de la caché de APT no alcanza
  `max(umbral, estimación + margen)`. Libera espacio o reduce la caché y
  relanza; el motivo incluye los GB libres, los requeridos y el umbral.

El detalle del lote muestra IP, nombre y motivo, y el historial incluye el
contador de atenciones. Si el lote mezcla éxitos y atenciones, el estado es
`partial`.

---

## 5. Rollback

No hay botón de rollback ni reversión automática. El estado previo sí queda
guardado en `execution_hosts.before_state`.

### 5.1. Revertir zona horaria

1. Lee `before_state.timezone` del host.
2. Lanza una nueva operación `TZ` con ese valor.
3. Usa `ntp_policy=keep` (cambiar `TZ` no requiere tocar NTP).

### 5.2. Revertir hora

1. Lee `before_state.utc` o `before_state.epoch`.
2. Lanza `TIME` en modo `utc` con la hora previa.
3. Elige la política NTP según `before_state.ntp`:
   - si NTP estaba activo: `restore` o `configure`;
   - si NTP estaba desactivado: `off` o `restore` (ambos lo dejan
     desactivado).
4. Si el salto es grande, coordina ventana de mantenimiento.

### 5.3. Revertir un lote completo

No existe operación “revertir lote”. Repite el procedimiento por host o prepara
un objetivo agregado con los valores previos. Documenta el nuevo `batch_id`
como operación de reversión.

---

## 6. Copias de seguridad y restauración

### 6.1. Qué guardar

| Elemento | Ruta habitual | Contenido |
|---|---|---|
| SQLite | `/var/lib/ansible-control-center/acc.db` | Usuarios, hashes, lotes, resultados |
| WAL/SHM | `acc.db-wal`, `acc.db-shm` | Cambios aún no consolidados |
| Vault | `/etc/ansible-control-center/secrets/passwords_vault.yml` | Contraseñas cifradas |
| `.env` | `/opt/ansible-control-center/.env` | `SECRET_KEY` y configuración |
| Logs | `/var/log/ansible-control-center/` | Diagnóstico |

### 6.2. Copia consistente

Con el servicio parado:

```bash
sudo systemctl stop ansible-control-center
sudo install -d -m 0700 /var/backups/ansible-control-center
sudo cp -a /var/lib/ansible-control-center/acc.db* /var/backups/ansible-control-center/
sudo cp -a /etc/ansible-control-center/secrets/passwords_vault.yml /var/backups/ansible-control-center/
sudo cp -a /opt/ansible-control-center/.env /var/backups/ansible-control-center/
sudo systemctl start ansible-control-center
```

En caliente, usa la API de backup de SQLite (incluye WAL):

```bash
sudo sqlite3 /var/lib/ansible-control-center/acc.db \
  ".backup '/var/backups/ansible-control-center/acc-$(date +%F).db'"
```

### 6.3. Restauración

```bash
sudo systemctl stop ansible-control-center
sudo cp /var/backups/ansible-control-center/acc-AAAA-MM-DD.db \
      /var/lib/ansible-control-center/acc.db
sudo rm -f /var/lib/ansible-control-center/acc.db-wal \
           /var/lib/ansible-control-center/acc.db-shm
sudo cp /var/backups/ansible-control-center/passwords_vault.yml \
      /etc/ansible-control-center/secrets/passwords_vault.yml
sudo chown ansible-control-center:ansible-control-center \
      /var/lib/ansible-control-center/acc.db \
      /etc/ansible-control-center/secrets/passwords_vault.yml
sudo chmod 600 /etc/ansible-control-center/secrets/passwords_vault.yml
sudo systemctl start ansible-control-center
```

Después, verifica login, `/ejecuciones?tab=historial` y que el vault se descifra con la
contraseña maestra esperada.

---

## 7. Retención y limpieza

`ACC_JOB_RETENTION_HOURS` (24), `ACC_HISTORY_DAYS` (180) y
`ACC_AUTH_EVENT_DAYS` (365) se aplican al arrancar (solo en procesos con rol
`all`/`worker`, no en `web`/`cli`): se borran las instantáneas de tareas, los
lotes y los eventos de acceso más antiguos. `task_state` también se recorta a
`ACC_MAX_TASK_STATE_ROWS`. El scheduler reaplica esta limpieza cada
`ACC_RETENTION_INTERVAL_HOURS` (24 h por defecto), así que no hace falta
reiniciar. Para forzar la limpieza de inmediato, usa el procedimiento manual
de §7.1.

### 7.1. Borrar lotes antiguos manualmente

La purga automática ya se ejecuta al arrancar; este procedimiento sirve para
forzarla sin reiniciar el servicio.

`execution_hosts` tiene `ON DELETE CASCADE`, así que basta borrar el lote:

```sql
-- Revisa primero qué se va a borrar
SELECT batch_id, created_at, status FROM execution_batches
 WHERE created_at < datetime('now', '-180 days');

-- Borrado (haz copia antes)
DELETE FROM execution_batches
 WHERE created_at < datetime('now', '-180 days');
```

La tabla heredada `executions` no se borra en cascada. Si también quieres
limitarla:

```sql
DELETE FROM executions WHERE timestamp < datetime('now', '-180 days');
```

### 7.2. Compactar

```bash
sudo sqlite3 /var/lib/ansible-control-center/acc.db "PRAGMA wal_checkpoint(TRUNCATE);"
sudo sqlite3 /var/lib/ansible-control-center/acc.db "VACUUM;"
```

Ejecuta `VACUUM` con el servicio parado o en ventana de baja actividad.

### 7.3. Borrar el historial desde la interfaz

En **Ejecuciones → Historial**, un usuario con rol `admin` dispone del botón
**Borrar historial**. La acción:

- elimina **todos** los lotes terminados y su detalle por host, también los
  que no caben en la página (el historial se muestra limitado a 100 lotes);
- **conserva** los lotes en estado `running`, para no dejar una ejecución en
  marcha sin registro;
- exige escribir `BORRAR` en el cuadro de confirmación (se acepta cualquier
  combinación de mayúsculas y minúsculas);
- **guarda antes una copia JSON** en `data/backups/historial-<fecha>.json`
  (permisos `0600`); si la copia falla, no se borra nada;
- registra un evento `history_cleared` en **Sistema → Auditoría** con el
  nombre del administrador, el número de lotes eliminados y el nombre del
  fichero de copia.

Además, cualquier usuario autenticado puede descargar el historial completo
en JSON con **Ejecuciones → Historial → Exportar historial**
(`GET /ejecuciones/exportar`), sin borrar nada. Para borrados selectivos por
antigüedad usa la purga automática o el SQL de §7.1.

### 7.4. Datos ficticios para previsualizar producción

El comando `seed-demo` puebla la base con un conjunto realista de datos de
demostración: grupos, hosts, lotes con resultados por host, programaciones,
solicitudes de aprobación y eventos de auditoría.

```bash
# Instalación nativa
sudo -u ansible-control-center .venv/bin/flask --app app seed-demo --yes

# Contenedor
docker compose --env-file .env.docker exec app flask --app app seed-demo --yes
```

Todo lo creado lleva un identificador que la purga enumera de forma exacta:

| Elemento | Marca |
|---|---|
| Grupos y programaciones | nombres concretos (`Demo · Sucursal Vedado`, …) |
| Lotes | `batch_id` con prefijo `demo-` |
| Solicitudes | solicitante en la lista `demo.maria`, `demo.luis`, `demo.carla` |
| Eventos de auditoría | usuario de la lista anterior **y** detalle `[demo] …` |

La purga no usa patrones amplios: un operador real llamado `demo.fulano`, un
grupo real llamado `Demo · Producción` o un evento real que mencione «[demo]»
se conservan.

Las **programaciones demo quedan inactivas**: el planificador nunca las
ejecutará contra las direcciones ficticias `10.99.0.0/16`. Si las activas a
mano, apuntarán a hosts que no existen.

Opciones:

- `--reset`: elimina los datos demo existentes y los vuelve a crear.
- `--purge`: elimina **solo** los datos demo y termina; no toca grupos,
  lotes ni eventos reales.
- `--no-running`: no crea el lote de demostración en curso (útil si no
  quieres que aparezca actividad ficticia en el panel).
- `--force`: permite sembrar aunque `ACC_ENV=production`. Sin esta opción el
  comando se niega a ejecutarse en producción; la purga no la necesita.

El lote demo `running` puede pasar a `error` tras un reinicio si supera el
umbral de reconciliación (`ACC_RECOVERY_STALE_MINUTES`, 15 min). Usa
`--no-running` para evitarlo en instalaciones de larga duración.

> Con `ACC_ENV=production` el sembrado exige `--force`. Aun así, no ejecutes
> `seed-demo` sobre una instalación con datos reales si no vas a poder
> distinguirlos después: aunque la purga es selectiva, los datos demo
> comparten base con los reales. Siémbralos solo en una instancia de revisión
> o tras una copia de seguridad.

---

## 8. Mantenimiento

### 8.1. Actualizar la aplicación

```bash
# 1. Copia de seguridad (§6)
sudo systemctl stop ansible-control-center
cd /opt/ansible-control-center
sudo -u ansible-control-center git pull            # o copia el nuevo código
sudo -u ansible-control-center .venv/bin/pip install -r requirements.txt
sudo -u ansible-control-center .venv/bin/flask --app app init-db
sudo systemctl start ansible-control-center
```

`init-db` es idempotente y aplica migraciones no destructivas. El esquema
actual es `PRAGMA user_version = 25`. La migración v22 añade
`users.session_version`: las sesiones y cookies «remember» emitidas antes de
actualizar dejan de autenticar y piden volver a iniciar sesión una vez.
La migración v25 añade `users.access_pending`: las cuentas LDAPS nuevas
quedan pendientes hasta que un administrador les asigne un rol; las cuentas
existentes conservan su acceso (`access_pending = 0`).

> Si el despliegue es Docker Compose con el paquete offline, sigue
> [ACTUALIZACION_PRODUCCION](ACTUALIZACION_PRODUCCION.md): cubre la
> transferencia por un salto SSH, la verificación del paquete y el rollback.

### 8.2. Cuentas locales

En `/usuarios` (solo `admin`) puedes crear cuentas **locales** con usuario,
contraseña y rol, además de las cuentas corporativas LDAPS:

- **Crear**: «Nuevo usuario local». El nombre admite letras, números, punto,
  guion, guion bajo o `@`, sin espacios. La contraseña debe tener al menos
  `ACC_ADMIN_PASSWORD_MIN_LENGTH` caracteres (12 por defecto).
- **Cambiar contraseña**: botón «Contraseña» de la fila. Sustituye el hash,
  limpia el bloqueo por intentos fallidos e incrementa `session_version`, por
  lo que las sesiones y cookies «remember» emitidas antes dejan de autenticar
  y hay que volver a entrar con la contraseña nueva.
- **Eliminar**: botón «Eliminar», escribiendo el nombre exacto para confirmar.
  Sus programaciones y grupos privados de inventario pasan a la cuenta del
  administrador que ejecuta el borrado; no se comparten con todos.
- **LDAPS**: no tienen contraseña local ni se eliminan desde aquí. Su
  contraseña se cambia en el directorio y, si quieres bloquear el acceso, usa
  «Desactivar». El sistema nunca permite quedarse sin un administrador local
  activo. Un usuario LDAPS nuevo puede autenticarse, pero aterriza en
  `/acceso-pendiente` (solo puede cerrar sesión) mientras los administradores
  ven un **cintillo naranja** en la parte superior del sistema con el enlace a
  `/usuarios`; al asignarle un rol con «Asignar y habilitar» el cintillo
  desaparece y la cuenta obtiene acceso.

Los cambios quedan en `/sistema?tab=auditoria` como `local_user_created`,
`password_changed` y `local_user_deleted`.

### 8.3. Rotar la contraseña del administrador

```bash
sudo -u ansible-control-center .venv/bin/flask --app app init-admin
```

Vuelve a pedir la contraseña y actualiza el hash Werkzeug. También puedes
cambiarla desde `/usuarios` con el botón «Contraseña» de tu propia cuenta.

### 8.4. Rotar `SECRET_KEY`

1. Genera una nueva: `openssl rand -hex 32`.
2. Actualiza `ACC_SECRET_KEY` en `.env`, o el fichero apuntado por
   `ACC_SECRET_KEY_FILE` (`secrets.d/acc_secret_key` en Docker).
3. Reinicia el servicio. **Todas las sesiones activas se invalidan.**
4. Si no defines `ACC_AUDIT_KEY`, los checkpoints de auditoría firmados con la
   clave anterior dejan de verificar; conserva la clave anterior mientras
   custodias el histórico o define una clave dedicada para la auditoría.

### 8.4.1. Rotar la clave Fernet del planificador (M3)

La clave que cifra las credenciales de las programaciones vive en un
directorio/volumen propio (`ACC_SCHEDULER_KEY_FILE`, por defecto
`/etc/ansible-control-center/scheduler-keys/scheduler_password.key`; en Docker
`/scheduler-keys/scheduler_password.key` en el volumen
`hora-admin_acc_scheduler_keys`), fuera de `ACC_SECRETS_DIR`. Si existe una
clave heredada en `SECRETS_DIR/scheduler_password.key`, se migra automáticamente
al arrancar y se retira del volumen de secretos.

```bash
# Instalación con systemd/venv
sudo -u ansible-control-center .venv/bin/flask --app app scheduler-rotate-key

# Docker
docker compose --env-file .env.docker exec app flask --app app scheduler-rotate-key
```

La rotación descifra primero todas las credenciales con las claves vigentes y
solo entonces escribe la clave nueva y recifra las programaciones; si alguna
credencial no se puede descifrar, no modifica nada. Si la clave se inyecta con
`ACC_SCHEDULER_KEY`, el comando se niega: rótala en el gestor de secretos y
recifra las credenciales con la nueva clave. Incluye el directorio o volumen de
la clave del planificador en las copias de seguridad.

### 8.5. Rotar la contraseña maestra del vault

`ansible-vault rekey` no está integrado en la interfaz. Procedimiento manual:

```bash
sudo -u ansible-control-center ansible-vault rekey \
  /etc/ansible-control-center/secrets/passwords_vault.yml
```

Guarda la nueva contraseña en el gestor de secretos correspondiente. No se
persiste en la aplicación.

### 8.6. Actualización de paquetes del sistema (tarjeta APT)

La tarjeta **Actualización del sistema** (`apt-upgrade`) está operativa. El
flujo completo está en §2.8. Recomendación para automatización: usar
**`apt-get`**, no `apt`. `apt` está pensado para uso interactivo y advierte
de que su interfaz CLI no es estable para scripts. En Ansible se usa el
módulo `ansible.builtin.apt`, que invoca `apt-get` internamente.

Equivalente manual de la política del playbook:

```bash
sudo apt-get update
sudo DEBIAN_FRONTEND=noninteractive apt-get -y \
  -o Dpkg::Options::=--force-confdef \
  -o Dpkg::Options::=--force-confold \
  -o DPkg::Lock::Timeout=300 \
  upgrade
```

Decisiones:

- `upgrade` (seguro) no elimina paquetes ni instala dependencias nuevas;
  `full-upgrade`/`dist-upgrade` puede desinstalar paquetes y no se usa.
- `force-confdef`/`force-confold` conservan la configuración local y evitan
  preguntas interactivas.
- Las distribuciones de `ACC_APT_BLOCKED_OS` (Ubuntu 20.04 y derivados basados
  en focal) quedan como `attention`/`migration`; la app no ejecuta
  `do-release-upgrade`.
- El espacio se valida antes de ejecutar con el umbral configurado o la
  estimación de APT, lo que sea mayor. Una estación sin espacio queda como
  `attention`/`space`.
- No se reinicia automáticamente: se comprueba `/var/run/reboot-required` y
  se avisa para programar el reinicio en ventana.
- Debe ejecutarse dentro de la ventana de mantenimiento del grupo; los hosts
  críticos fuera de ventana quedan bloqueados por S1.

### 8.7. Cambio de contraseña de usuario (tarjeta Contraseña administrativa)

La tarjeta **Contraseña administrativa** (`contrasena`) está operativa. El
flujo completo está en §2.9. Equivalente manual del playbook:

```bash
# El nombre de usuario lo elige el operador; ladmin es el valor por defecto.
printf '%s:%s\n' "$USER" "$NEW_PASSWORD" | sudo chpasswd
sudo passwd -S "$USER"   # debe mostrar estado P
```

Decisiones:

- La contraseña se pasa por `stdin`, nunca como argumento de `chpasswd` ni en
  la línea de comandos del playbook, para que no aparezca en `ps`.
- Las tareas de Ansible que manipulan el secreto usan `no_log: true`; la app
  además redacta la contraseña de la consola en vivo.
- El playbook solo admite un usuario existente y un nombre válido; no crea
  usuarios.
- La verificación exige que `passwd -S` devuelva `P` (contraseña activa). Si
  no se puede verificar, el host se reporta como fallo.
- La contraseña no se guarda por defecto. Con usuario `ladmin` se puede marcar
  el alta en el vault; el resto de usuarios no se persisten. Las
  programaciones guardan la contraseña nueva cifrada para poder ejecutarse
  desatendidas, pero no ofrecen el alta en el vault.
- Al ser destructiva, requiere la aprobación de un administrador distinto del
  ejecutor. El aprobador autoriza el usuario objetivo y el alta opcional en el
  vault, no el valor del secreto; el ejecutor debe reescribir la contraseña
  después de la aprobación.

### 8.8. Logs

- `ACC_LOG_TO_FILE=1` escribe en `LOG_DIR/ansible-control-center.log` con rotación
  (`LOG_MAX_BYTES`, `LOG_BACKUPS`).
- Gunicorn escribe a stdout/stderr; en systemd va a journald.
- Revisa crecimiento y errores periódicamente.

### 8.9. `known_hosts`

Con `HOST_KEY_CHECKING=1`, provisiona las claves antes del primer uso:

```bash
ssh-keyscan -H 192.0.2.10 | sudo -u ansible-control-center tee -a ~/.ssh/known_hosts
```

Verifica las huellas por un canal de confianza antes de aceptarlas. No
desactives la verificación salvo decisión consciente y documentada.

Para una flota grande, `ACC_SSH_HOST_KEY_POLICY=accept-new` evita registrar
cada huella a mano: OpenSSH acepta y guarda la clave en el primer contacto,
pero sigue rechazando un host cuya clave haya cambiado. Es el equivalente no
interactivo de responder «yes» una sola vez. Sigue siendo TOFU, así que úsalo
solo en redes de gestión de confianza. La alternativa con verificación plena
es una CA de host SSH y una línea `@cert-authority` en `known_hosts`.

### 8.10. Programador de tareas

- `ACC_ROLE=all` (por defecto) ejecuta web, scheduler y mantenimiento en el
  mismo proceso. `ACC_ROLE=web` deja el scheduler fuera de Gunicorn y
  `ACC_ROLE=worker` lo ejecuta en un proceso dedicado.
- Con `ACC_SCHEDULER_ENABLED=0` no se programa nada en ese proceso.
- El lock `flock` (`scheduler.lock` junto a la base de datos) garantiza un solo
  programador activo. Si otro proceso tiene el lock, el comando
  `flask --app app scheduler` no arranca y lo indica.
- Cada fila de `schedules` se reclama con un `UPDATE` atómico
  (`claimed_at`/`claimed_by`, esquema v12). La reserva caduca a los 5 minutos,
  así que un proceso caído no bloquea la programación para siempre.
- Para diagnosticar sin esperar al intervalo de 15 s:

```bash
# Una sola revisión, sin dejar el proceso en primer plano.
sudo -u ansible-control-center env ACC_ROLE=worker \
  .venv/bin/flask --app app scheduler --once

# Ver reservas, propietario y próximas ejecuciones.
sqlite3 /var/lib/ansible-control-center/acc.db \
  "SELECT id, name, owner_user_id, run_at, enabled, claimed_at, claimed_by
     FROM schedules;"
```

### 8.11. Servidor de producción (Docker)

El despliegue de producción es el stack Docker de la aplicación + Nginx:

| Dato | Valor |
|---|---|
| Host | `srv-ansible` (`172.29.65.40`) |
| Usuario SSH | `rootmca` |
| Docker | requiere `sudo` (el usuario no está en el grupo `docker`) |
| Contenedores | `hora-admin-app-1`, `hora-admin-nginx-1` |
| Datos | volúmenes `hora-admin_acc_data`, `_logs`, `_secrets`, `_scheduler_keys`, `_ssh` |

La contraseña **no se guarda en el repositorio** (regla del proyecto): se
entrega por el canal habitual del área de operaciones y se usa en el momento
(`ssh`, `sudo` y `docker login`).

Comprobar la versión en marcha:

```bash
ssh rootmca@172.29.65.40
sudo docker ps                                   # imagen :0.9.x de cada contenedor
sudo docker exec hora-admin-app-1 cat /app/VERSION
curl -sk https://127.0.0.1/healthz               # {"database":"ok","status":"ok"}
```

Actualizar a una versión nueva (imágenes ya construidas y etiquetadas):

```bash
# Copiar el paquete o cargar las imágenes en el servidor
docker load -i ansible-control-center-images.tar
# Fijar la versión exacta en .env.docker junto al docker-compose.yml
sed -i 's/^ACC_IMAGE_TAG=.*/ACC_IMAGE_TAG=0.9.15/' .env.docker
docker compose --env-file .env.docker up -d --no-build
```

Es el mismo esquema que genera `docker/export-images.sh` en
`dist/hora-admin-despliegue/imagenes/`: la carpeta de despliegue debe
regenerarse con la versión nueva antes de copiarla al servidor. Si el
servidor está dentro de la red corporativa, las imágenes base del espejo
interno se documentan en `DOCKER.md` §2.1. Desde la 0.9.24 los secretos se
leen de `secrets.d/` (`10001:10001`, `0600`) y `./certs` pertenece a uid 101;
el procedimiento completo de migración está en
[ACTUALIZACION_PRODUCCION](ACTUALIZACION_PRODUCCION.md).

Antes de cambiar de versión conviene dejar una etiqueta de rollback y copia
de la configuración (despliegue del 2026-12-07 a 0.9.15):

```bash
TS=$(date +%Y%m%d-%H%M%S)
sudo cp .env.docker .env.docker.bak-$TS
sudo docker tag ansible-control-center:0.9.14 ansible-control-center:rollback-$TS
sudo docker tag ansible-control-center-nginx:0.9.14 ansible-control-center-nginx:rollback-$TS
# ... actualizar ...
# Volver atrás: fijar ACC_IMAGE_TAG con la versión anterior y recrear
sed -i 's/^ACC_IMAGE_TAG=.*/ACC_IMAGE_TAG=0.9.14/' .env.docker
docker compose --env-file .env.docker up -d --no-build
```

---

## 9. Seguridad operativa

- No ejecutes la app como `root`; usa un usuario de servicio sin privilegios.
- `install.sh` crea directorios para el usuario que lo invoca, pero el unit de
  systemd documentado usa `User=ansible-control-center`. Alinea ambos (ver
  [DEPLOYMENT](../DEPLOYMENT.md#servicio-systemd)).
- Mantén `.env` en `0600` y el vault en `0600`.
- En Docker, `secrets.d/` en `0700`, sus ficheros `0600` propiedad de
  `10001:10001`; `./certs` propiedad de `101:101` y `privkey.pem` en `0600`.
- No compartas la contraseña maestra por chat/correo; usa un gestor de secretos.
- Los campos de contraseña maestra del vault no se autocompletan ni se guardan
  en el navegador; escríbela cada vez que se solicite.
- Revisa `/ejecuciones?tab=historial` tras cada operación sensible.
- El rate limiting es en memoria y por proceso; con varios workers no es
  global.
- Hay roles `viewer`/`operator`/`admin` y auditoría de acceso, pero no MFA.
  El inventario y las programaciones se aíslan por propietario; el vault de
  contraseñas es compartido y solo lo modifican administradores. Cualquier
  usuario autenticado puede apuntar a una IP/CIDR permitida por
  `ACC_ALLOWED_NETWORKS` dentro de los límites globales.

---

## 10. Checklist de incidente

1. **Identifica el lote** en `/ejecuciones?tab=historial` o por `batch_id`.
2. **Comprueba el estado global** y los contadores.
3. **Abre el detalle** y localiza hosts `failure`/`error` (o con
   `attention`); puedes buscar por IP en la misma vista.
4. **Lee `error`, `before_state` y `after_state`.**
5. **Decide** entre reintentar (botón de reintento selectivo para lotes
   terminados), revertir o escalar. El historial en
   `/ejecuciones?tab=historial` permite filtrar por acción, resultado,
   operador, fechas y buscar por IP.
6. **Documenta** la acción correctiva y el nuevo `batch_id`.
7. **Verifica** el estado final con la vista previa o manualmente en el host.
8. Si el lote quedó `running`, ciérralo manualmente (§4.1).
9. Si hubo exposición de credenciales, rota la contraseña maestra y las
   candidatas afectadas.
10. Si el incidente afectó a la hora de servicios críticos, revisa sus logs y
    dependencias (TLS, Kerberos, bases de datos, colas).

---

## 11. Limitaciones operativas conocidas

- Concurrencia acotada por cola y cancelación cooperativa, con paralelismo
  limitado dentro del lote (`ACC_BATCH_HOST_CONCURRENCY` y cupo global). El
  reintento selectivo cubre hosts `failure`, `error` y `attention` en un lote
  nuevo; los intentos por host y el presupuesto de tiempo están acotados.
- Sin rollback automático.
- Retención automática al arrancar de lotes, instantáneas y eventos de acceso;
  `task_state` se recorta por número de filas.
- Estado de tareas en memoria; SSE depende del proceso. `ACC_ROLE` y el lock
  del scheduler evitan duplicar programaciones, pero no comparten el progreso
  SSE entre workers.
- `TIME` + `keep` se rechaza en ejecución (la vista previa avisa) porque NTP
  puede revertir el cambio.
- Roles `viewer`/`operator`/`admin`, bloqueo de cuenta y auditoría de acceso;
  segundo factor TOTP opcional para administradores desde `/usuarios` (alta en
  `/cuenta`, baja de emergencia con `flask --app app totp-disable USUARIO`).
- El tapiz solo aplica a Linux con GNOME (`dconf`/`gsettings`). Windows y
  otros escritorios se reportan como fallo con su causa; no hay rollback
  automático del fondo anterior.
- La tarjeta APT actualiza paquetes, no la distribución. Ubuntu 20.04 y sus
  derivados quedan como “Requieren atención” para migración manual; tampoco
  hay reinicio automático ni rollback de paquetes. Los hosts que dejan
  `/var/run/reboot-required` se listan en `/reinicios` y se marcan en
  inventario y detalle del lote para programar el reinicio.
- Solo Ubuntu/systemd; IPv6 no probado en el flujo de Ansible.

El análisis detallado y el roadmap están en
[ANALISIS_Y_RECOMENDACIONES](ANALISIS_Y_RECOMENDACIONES.md).
