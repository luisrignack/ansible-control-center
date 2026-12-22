# Informe de revisión de seguridad — Ansible Control Center

**Fecha:** 7 de diciembre de 2026
**Objetivo:** repositorio `Ansible Control Center` (versión `0.9.14`, HEAD `a478155`)
**Skill aplicada:** `cloudflare-security-audit` (reconocimiento → caza → validación → reporte)
**Modo:** solo lectura. No se modificó código durante la auditoría.

---

## 1. Resumen ejecutivo

No se encontraron vulnerabilidades **críticas** ni **altas** explotables de forma directa. El proyecto tiene un modelo de seguridad por encima de la media para una herramienta interna: RBAC, doble aprobación, allowlist de destinos con DNS pinning, CSRF, CSP con nonce, rate limit de login, bloqueo de cuentas, vault cifrado con `ansible-vault`, ejecución de Ansible sin `shell=True` y validación de configuración insegura al arrancar en producción.

Se identificaron **4 hallazgos de severidad media** y **4 de severidad baja**, todos relacionados con defensa en profundidad, gestión de secretos y cadena de suministro, más un conjunto de **falsos positivos** de los escáneres.

| Severidad | Nº | Estado |
|---|---:|---|
| Crítica | 0 | — |
| Alta | 0 | — |
| Media | 4 | 4 corregidos (M1–M4) |
| Baja | 4 | 4 corregidos (L1–L4) |
| Informativo / falso positivo | 5 | Triageados |

**Riesgo residual principal:** ausencia de MFA (ya documentada por el propio proyecto) y la posibilidad de que una cuenta `admin` comprometida con la contraseña maestra programe cambios destructivos sin una segunda aprobación.

**Estado de remediación (v0.9.19, 2026-12-07):** **M1** y **M2** están
corregidos. Las programaciones destructivas se rechazan por defecto
(`ACC_ALLOW_DESTRUCTIVE_SCHEDULES=0`) y el cambio de contraseña invalida las
sesiones y cookies «remember» anteriores (`session_version`, esquema v22).

**Estado de remediación (v0.9.24, 2026-12-22):** **M3**, **M4**, **L1**,
**L2**, **L3** y **L4** están corregidos. La clave Fernet del planificador vive
en un volumen propio y se puede rotar (M3); el compose base usa secretos por
fichero en `/run/secrets` (M4); el mensaje de login es genérico (L1); las
imágenes están fijadas por digest y el lock instala con hashes (L2); los
contenedores se ejecutan sin privilegios y con raíz de solo lectura (L3); y
los checkpoints de auditoría usan una clave derivada con dominio propio y
`ACC_AUDIT_KEY` opcional (L4). El escaneo de vulnerabilidades de imagen se
añadió en la v0.9.25: el CI construye las dos imágenes y las analiza con
Trivy (falla con `CRITICAL`/`HIGH` que tengan corrección disponible).

---

## 2. Alcance y activos

**En alcance:**
- Backend Flask: autenticación local y LDAPS, sesiones, CSRF, RBAC, rutas web y API.
- Ejecución Ansible: construcción de comandos, entorno de procesos hijos, playbooks, vault, planificador.
- Persistencia SQLite: usuarios, inventario, lotes, aprobaciones, auditoría.
- Ficheros y secretos: vault, claves SSH, claves de sesión, Fernet del planificador, permisos.
- Despliegue: `Dockerfile`, `docker/nginx/Dockerfile`, `docker-compose.yml`, `docker/entrypoint.sh`, Nginx.
- Frontend: plantillas Jinja y JavaScript propio (sin `package.json`).

**Fuera de alcance:**
- Infraestructura del host, red corporativa y directorio LDAPS real.
- Pruebas de penetración autenticadas o dinámicas (DAST).
- Revisión de dependencias del sistema operativo en la imagen (bloqueada, ver §5).

---

## 3. Metodología y herramientas

1. **Reconocimiento:** inventario de superficies de entrada, modelo de confianza y flujos de autenticación/autorización.
2. **Análisis estático:** `gitleaks` (worktree e historial completo), `semgrep` con reglas locales, revisión manual dirigida.
3. **Revisión manual:** inyección, ejecución de comandos, XSS, CSRF, autorización, manejo de secretos, criptografía, configuración de contenedores y Nginx.
4. **Dependencias:** `pip-audit --local` sobre el entorno virtual.
5. **Validación:** cada hallazgo se contrastó con el código real y se descartó lo que no era explotable.

---

## 4. Hallazgos

### 4.1 Severidad media

#### M1 — Una tarea destructiva programada se ejecuta sin doble aprobación

**Evidencia:**
- `services/task_catalog.py:93-100`: la tarea `contrasena` está `status: active`, `destructive: True` y es `schedulable` por defecto.
- `acc/scheduling.py:202-207`: el propio código avisa de que la tarea destructiva «se ejecutará desatendida sin aprobación manual».
- `acc/scheduling.py:607-640`: `launch_scheduled` envía el trabajo directamente a la cola (`runtime.get_job_queue().submit(...)`).
- `acc/execution.py:201-217`: la reserva de aprobación (`ApprovalRequest.reserve_if_approved`) solo se aplica en la ruta de ejecución manual desde formulario.

**Impacto:** la doble aprobación se exige para la ejecución manual, pero puede eludirse creando una programación. Un `admin` comprometido que conozca la contraseña maestra puede programar un cambio de contraseña del sistema operativo y ejecutarlo de forma desatendida, sin un segundo aprobador, y de forma recurrente.

**Remediación:**
- Marcar `schedulable: False` en tareas `destructive`, o exigir aprobación explícita también en `launch_scheduled`.
- Registrar en la programación el aprobador secundario y validar su vigencia en cada disparo.
- Como mínimo, exigir confirmación adicional al crear una programación destructiva y notificar al segundo aprobador.

---

#### M2 — El cambio de contraseña no invalida sesiones ni cookies «remember» existentes

**Evidencia:**
- `models/user.py:394-399`: `set_password` solo actualiza `password_hash`, `failed_attempts` y `locked_until`.
- `acc/web/auth.py:46-56`: `load_user` solo comprueba que la cuenta exista y esté activa; no compara la sesión con la versión de credencial.
- `config.py:327-333`: la cookie `remember` tiene duración propia y sigue siendo válida.
- `acc/web/admin.py:439-469`: el cambio de contraseña lo realiza un administrador sobre otra cuenta.

**Impacto:** si una cuenta está comprometida, rotar su contraseña no expulsa al atacante. La sesión o la cookie `remember` existente sigue autenticando hasta que caduque o se desactive la cuenta. Esto debilita la respuesta a incidentes.

**Remediación:**
- Añadir `password_changed_at` (o un `session_version`) al usuario y rechazar en `user_loader` las sesiones emitidas antes de ese instante.
- Invalidar los tokens `remember` al cambiar la contraseña.
- Activar `login_manager.session_protection = "strong"` y rotar el identificador de sesión tras cambios sensibles.

---

#### M3 — La clave Fernet del planificador se guarda junto a los secretos cifrados

**Evidencia:**
- `services/scheduler.py:46-82`: la clave se guarda en `SECRETS_DIR/scheduler_password.key` con permisos `0600`.
- `acc/scheduling.py:310,313,488-503`: la contraseña maestra y la nueva contraseña programada se cifran con esa clave y se almacenan en la misma base de datos/volumen de secretos.

**Impacto:** la clave y el texto cifrado comparten el mismo perímetro (`/secrets`). Quien exfiltre ese volumen (copia de seguridad, compromiso del host, montaje indebido) obtiene ambos y puede descifrar la contraseña maestra almacenada, permitiendo movimiento lateral y ejecuciones no autorizadas.

**Remediación:**
- Sacar la clave Fernet del volumen de secretos (KMS, `systemd` credentials, secret manager o volumen separado con permisos distintos).
- Rotar la clave y volver a cifrar los secretos existentes.
- Restringir el acceso al volumen de secretos al usuario del contenedor y auditar montajes.

**Estado: Corregido en v0.9.24.** La clave vive en un directorio/volumen
propio (`ACC_SCHEDULER_KEY_FILE`, por defecto
`SECRETS_DIR/../scheduler-keys/scheduler_password.key`, en Docker
`/scheduler-keys` en el volumen `hora-admin_acc_scheduler_keys`). La clave
heredada en `SECRETS_DIR` se migra automáticamente y se retira; se puede
inyectar una clave externa con `ACC_SCHEDULER_KEY` y rotar con
`flask --app app scheduler-rotate-key`, que descifra todo antes de recifrar y
deja la clave anterior como respaldo temporal durante la operación.


---

#### M4 — Secretos sensibles por variables de entorno en el despliegue por defecto

**Evidencia:**
- `docker-compose.yml` (bloque `environment`): `ACC_SECRET_KEY: "${ACC_SECRET_KEY:-}"` y `ACC_ADMIN_PASSWORD: "${ACC_ADMIN_PASSWORD:-}"`.
- `docker/entrypoint.sh:30-33`: existe soporte para `ACC_ADMIN_PASSWORD_FILE`, pero el valor por defecto sigue siendo la variable de entorno.
- `config.py:314,339-340`: existen `SECRET_KEY_FILE` y `PASSWORD_PEPPER_FILE`, lo que confirma que el diseño ya contempla ficheros.

**Impacto:** las variables de entorno son visibles con `docker inspect`, en `/proc/<pid>/environ` para procesos del mismo usuario y en volcados de CI. Un operador con acceso de lectura al host puede recuperar la clave de sesión y la contraseña inicial del administrador.

**Remediación:**
- Usar Docker secrets o los ficheros `_FILE` por defecto en la documentación y en Compose.
- Evitar `ACC_SECRET_KEY` y `ACC_ADMIN_PASSWORD` en el entorno del contenedor.
- Rotar cualquier secreto que haya estado expuesto en entornos reales.

**Estado: Corregido en v0.9.24.** `docker-compose.yml` monta por defecto
`secrets.d/acc_secret_key`, `acc_admin_password` y `acc_ldap_bind_password` en
`/run/secrets` y deja vacías las variables directas. La aplicación y el
entrypoint leen los secretos con `*_FILE` sin exportarlos al entorno; el
override `docker-compose.secrets.yml` se conserva compatible y los scripts de
generación, verificación, actualización, respaldo y restauración trabajan con
ficheros (`secrets.d/` en `0700`, ficheros `0600` propiedad de uid `10001`).


---

### 4.2 Severidad baja

#### L1 — Enumeración de usuarios mediante el mensaje de bloqueo

**Evidencia:**
- `acc/web/auth.py:285-300`: si la cuenta existe y está bloqueada, se muestra «La cuenta está bloqueada temporalmente…».
- `acc/web/auth.py:139-146`: para el resto se muestra «Usuario o contraseña incorrectos».

**Impacto:** un atacante puede confirmar qué nombres de usuario son válidos provocando el bloqueo. El rate limit (`config.py:360-361`, 10 intentos/300 s) y el bloqueo a los 5 fallos reducen la viabilidad, pero el canal de enumeración existe.

**Remediación:** devolver siempre el mismo mensaje genérico, incluido el caso de cuenta bloqueada, y registrar el motivo solo en auditoría.

**Estado: Corregido en v0.9.24.** Las cuentas bloqueadas, desactivadas y los
fallos LDAPS devuelven el mismo mensaje genérico («Usuario o contraseña
incorrectos.») que el resto de fallos de autenticación; el motivo detallado
queda solo en los logs y la auditoría.


---

#### L2 — Cadena de suministro: imágenes sin digest y lock sin hashes

**Evidencia:**
- `Dockerfile:1`: `FROM python:3.12-slim`.
- `docker/nginx/Dockerfile:1`: `FROM nginx:1.27-alpine`.
- `requirements.lock`: solo 9 dependencias directas, sin hashes; las transitivas las resuelve `pip` en cada build.

**Impacto:** las etiquetas de imagen son mutables y las dependencias transitivas no son reproducibles ni verificables. Un compromiso del registro o del índice de paquetes podría introducir código malicioso sin que el build falle.

**Remediación:**
- Fijar imágenes por digest (`python:3.12-slim@sha256:…`, `nginx:1.27-alpine@sha256:…`).
- Generar el lock con hashes (`pip-compile --generate-hashes` o `uv lock`) e instalar con `--require-hashes`.
- Añadir SBOM y escaneo de imagen en CI cuando el mirror de vulnerabilidades esté disponible.

**Estado: Corregido en v0.9.24.** Los Dockerfile y `docker-compose.yml`
fijan `python:3.12-slim` y `nginx:1.27-alpine` por digest; `requirements.lock`
incluye las dependencias transitivas con hashes y las imágenes instalan con
`pip install --require-hashes`. El escaneo de imagen se añadió en la v0.9.25
con Trivy en el CI. La generación de SBOM sigue pendiente.


---

#### L3 — Endurecimiento de contenedores incompleto

**Evidencia:**
- `Dockerfile:93`: la app corre como `USER acc` (correcto).
- `docker-compose.yml`: la app tiene `cap_drop: [ALL]` y `no-new-privileges:true` (correcto), pero no `read_only: true`.
- `docker/nginx/Dockerfile:1`: imagen base `nginx` que arranca el proceso maestro como `root`; no hay `USER` ni imagen *unprivileged*.

**Impacto:** un compromiso del proceso de Nginx se ejecuta como `root` dentro del contenedor, y la app puede escribir en todo su sistema de archivos, ampliando el impacto de una explotación.

**Remediación:**
- Usar `nginxinc/nginx-unprivileged` o configurar `user` y puertos no privilegiados.
- Añadir `read_only: true` a la app y `tmpfs` para `/tmp` y rutas de escritura necesarias.
- Mantener `cap_drop: ALL` también en Nginx.

**Estado: Corregido en v0.9.24.** La app y Nginx usan `read_only: true`,
`tmpfs` para `/tmp` y `cap_drop: [ALL]` con `no-new-privileges`; Nginx corre
como usuario `nginx` (uid 101) y escucha en 8080/8443, que el host publica en
80/443. La app usa `/tmp` para `ANSIBLE_HOME` y temporales de Ansible. El
directorio `./certs` del host debe pertenecer a uid 101 para el certificado
TLS.


---

#### L4 — La firma HMAC de los checkpoints de auditoría reutiliza la clave de sesión

**Evidencia:**
- `acc/cli.py:114-139`: `verify_chain` y `create_checkpoint` usan `current_app.secret_key`.
- `services/audit_chain.py:91-113`: la firma HMAC-SHA256 usa ese mismo secreto.

**Impacto:** la misma clave firma sesiones y anclas de auditoría. Su compromiso afecta a ambos controles, y la rotación de una obliga a reconsiderar la otra. La cadena de auditoría es evidencia de manipulación, no prueba criptográfica frente a quien posee la clave.

**Remediación:** derivar una clave dedicada para la auditoría (`HKDF` o variable `ACC_AUDIT_KEY`) y documentar que la cadena no protege frente a un administrador con acceso al secreto.

**Estado: Corregido en v0.9.24.** La firma del checkpoint deriva una clave
con dominio propio (`HMAC-SHA256(clave_base, "acc-audit-checkpoint-key-v1")`) y
admite `ACC_AUDIT_KEY` / `ACC_AUDIT_KEY_FILE` como material dedicado. La
verificación acepta también las firmas heredadas (HMAC directo con la clave de
sesión) para no invalidar los checkpoints existentes. La cadena sigue sin ser
inmutable frente a quien controle la clave y el propio SQLite.


---

## 5. Cobertura y limitaciones

| Comprobación | Resultado |
|---|---|
| `gitleaks` worktree + historial | 9 hallazgos, todos placeholders de `.env.example` y contraseñas de pruebas. **Falsos positivos.** |
| `semgrep` (reglas locales) | 22 resultados. Los `subprocess` son llamadas con lista de argumentos y sin `shell=True`. **Falsos positivos.** 2 errores de escaneo. |
| `pip-audit --local` | 30 CVEs en `filelock 4.2.9`, dependencia **solo de desarrollo/pruebas** (`ansible-lint`), no incluida en `requirements.lock` ni importada por la app. **No aplica a producción.** |
| `trivy` imagen/SO | **No concluyente.** La descarga de la base de vulnerabilidades falló con `403 Forbidden` desde `mirror.gcr.io`. |
| OSV / auditoría de `requirements.lock` | **Parcial.** Errores de DNS/red; no se pudo auditar el árbol transitivo completo. |
| DAST / pentest autenticado | No realizado. |
| MFA | No implementado (limitación conocida y documentada en `README.md:970`). |

---

## 6. Controles verificados correctamente

- **Ejecución de comandos:** no hay `shell=True`, `os.system`, `eval`, `exec`, `pickle` ni `yaml.load` inseguro.
- **SQL:** consultas parametrizadas; los únicos f-strings son `PRAGMA` internos con valores constantes.
- **CSRF:** protección en métodos mutables mediante campo o cabecera (`services/csrf.py`, `acc/web/hooks.py:78-81`).
- **Cabeceras:** CSP con nonce, `X-Content-Type-Options`, `X-Frame-Options: DENY`, `Referrer-Policy`, `Permissions-Policy`, HSTS opcional (`acc/web/hooks.py:133-162`).
- **Sesión:** cookies `HttpOnly`, `SameSite=Lax`, `Secure` en producción; `session.clear()` y rotación de CSRF al iniciar sesión; redirección segura contra *open redirect*.
- **Login:** rate limit por IP y bloqueo por cuenta (`config.py:360-361,595-599`).
- **Autorización:** RBAC y comprobación de propiedad; rutas sensibles restringidas a `admin`.
- **Destinos:** allowlist de redes y *DNS pinning* (`services/host_resolver.py:425+`, `config.py:742-782`).
- **Secretos en procesos hijos:** el entorno de Ansible se filtra (`services/ansible_runner.py:91-110`).
- **Vault:** operaciones con `ansible-vault`, escritura atómica y permisos `0600/0700`.
- **Ficheros temporales y claves:** `secure_temp`, permisos `0600`, directorios `0700`, SQLite `0600`.
- **Exportación CSV:** neutralización de fórmulas en `acc/web/inventory.py:57-67`.
- **XSS:** la consola usa `textContent`; las plantillas no usan `|safe`.
- **Aprobaciones:** doble aprobación con TTL y reserva atómica en la ruta manual.
- **Producción:** validación de arranque que exige allowlist, `ACC_SECRET_KEY`, verificación de host keys, cookies seguras, LDAPS y WinRM HTTPS (`config.py:742-800`).
- **Nginx:** TLS 1.2/1.3, `server_tokens off`, límite de cuerpo 3 MB, redirección HTTP→HTTPS y cabeceras de seguridad.

---

## 7. Riesgo residual

1. **Sin MFA:** una contraseña comprometida, especialmente de `admin`, es suficiente para operar. La doble aprobación mitiga tareas destructivas manuales y, desde v0.9.19, las programaciones destructivas están deshabilitadas por defecto (M1).
2. **Contraseña maestra del vault en memoria/proceso:** es necesaria para operar; su exposición depende de la higiene del host y de los volúmenes de secretos y de la clave del planificador, que ya están separados (M3/M4).
3. **Auditoría no inmutable:** la cadena detecta manipulación ordinaria y usa una clave derivada con dominio propio (y `ACC_AUDIT_KEY` opcional), pero no resiste a un atacante que controle la clave de firma y el propio SQLite sin copias externas (L4).
4. **Dependencias del SO no verificadas:** la imagen puede contener CVEs no auditadas por el bloqueo de Trivy.
5. **Despliegue por defecto:** el `docker-compose.yml` ya usa secretos por fichero, raíz de solo lectura y Nginx sin privilegios; siguen siendo obligatorias la allowlist, una clave de sesión real y TLS confiable en producción.

---

## 8. Plan de remediación priorizado

| Prioridad | Acción | Hallazgo |
|---|---|---|
| 1 | Exigir doble aprobación (o deshabilitar) en programaciones destructivas | M1 ✅ v0.9.19 |
| 2 | Invalidar sesiones y cookies `remember` al cambiar contraseña | M2 ✅ v0.9.19 |
| 3 | Sacar la clave Fernet del volumen de secretos y rotarla | M3 ✅ v0.9.24 |
| 4 | Migrar secretos a `_FILE`/Docker secrets por defecto | M4 ✅ v0.9.24 |
| 5 | Fijar imágenes por digest y lock con hashes; SBOM en CI | L2 ✅ v0.9.24 (escaneo ✅ v0.9.25; SBOM pendiente) |
| 6 | Unificar mensajes de login para evitar enumeración | L1 ✅ v0.9.24 |
| 7 | Endurecer contenedores (Nginx no-root, `read_only`) | L3 ✅ v0.9.24 |
| 8 | Clave dedicada para HMAC de auditoría | L4 ✅ v0.9.24 |
| 9 | Ejecutar Trivy/OSV en un entorno con acceso a la base de vulnerabilidades | ✅ v0.9.25 (Trivy en GitHub Actions) |

---

## 9. Conclusión

El proyecto está en un estado de seguridad **razonablemente maduro** para una herramienta de administración interna. Los controles fundamentales (autenticación, autorización, CSRF, aislamiento de secretos, validación de configuración y ejecución sin shell) están bien implementados y documentados. Los hallazgos encontrados no permiten una explotación remota no autenticada ni una escalada directa; se concentran en el gobierno de tareas destructivas programadas, la respuesta a incidentes y rotación de credenciales, la gestión y separación de secretos y la cadena de suministro.

M3, M4 y L1–L4 se corrigieron en la v0.9.24 sin cambios arquitectónicos
profundos. La v0.9.25 añade verificación en dos pasos (TOTP) configurable para
administradores y el escaneo de imágenes con Trivy en el CI. La generación de
SBOM sigue pendiente y la ausencia de MFA deja de ser una brecha cuando el
interruptor de TOTP está activo y los administradores se dan de alta.
