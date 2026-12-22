"""Programador de ejecuciones (ventanas de mantenimiento).

Un hilo de fondo consulta cada pocos segundos la tabla ``schedules`` y, para
las programaciones vencidas, invoca un callback que el propio ``app.py``
instala: ese callback envía el lote a la misma cola de trabajos que la
ejecución manual (con su presupuesto de tiempo, best-effort y persistencia).

Las credenciales: la contraseña maestra del vault necesaria para operar
desatendidamente se recibe **cifrada** con Fernet. La clave vive en un
directorio/volumen propio (``ACC_SCHEDULER_KEY_FILE``, por defecto fuera de
``SECRETS_DIR``) con permisos ``0600``, o se inyecta con
``ACC_SCHEDULER_KEY``. Nunca se guarda en claro en la base de datos y sin la
clave el disparo falla de forma segura.
"""

from __future__ import annotations

import json
import logging
import os
import threading
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

try:  # POSIX (Linux/macOS); en otros sistemas el scheduler sigue sin lock.
    import fcntl
except ImportError:  # pragma: no cover - plataformas sin fcntl
    fcntl = None  # type: ignore[assignment]

logger = logging.getLogger("acc")

SCAN_INTERVAL = 15.0
# Espera antes de reintentar una programación tras un error transitorio
# (cola llena, fallo inesperado del lanzador). No se desactiva la agenda.
SCHEDULE_RETRY_DELAY_SECONDS = 300
# Tiempo que una fila queda reservada por un proceso antes de que otro pueda
# reclamarla si este muere.
SCHEDULE_CLAIM_LEASE_SECONDS = 300

_thread: threading.Thread | None = None
_no_stop = threading.Event()
_lock_fd: int | None = None
_lock_path: Path | None = None


def password_key_file() -> Path:
    """Ruta de la clave Fernet del planificador.

    Se resuelve desde ``config.SCHEDULER_KEY_FILE`` (por defecto un directorio
    ``scheduler-keys`` hermano de ``SECRETS_DIR``, nunca dentro del volumen
    compartido de secretos). En Docker apunta a un volumen dedicado
    ``acc_scheduler_keys``; también puede apuntar a una credencial montada por
    systemd/KMS.
    """
    import config

    return Path(config.SCHEDULER_KEY_FILE)


def _legacy_key_file() -> Path:
    """Ubicación histórica dentro de ``SECRETS_DIR`` (solo compatibilidad)."""
    import config

    return Path(config.SECRETS_DIR) / "scheduler_password.key"


def _backup_key_file() -> Path:
    key_file = password_key_file()
    return key_file.with_name(key_file.name + ".old")


def _read_key(path: Path) -> bytes | None:
    try:
        data = path.read_bytes().strip()
    except OSError:
        return None
    return data or None


def _store_key(path: Path, data: bytes, *, overwrite: bool = False) -> bool:
    """Escribe una clave 0600 de forma atómica o con ``O_EXCL``.

    Devuelve ``True`` si escribió y ``False`` si otro proceso creó el fichero
    primero (solo cuando ``overwrite`` es falso).
    """
    try:
        path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    except OSError as exc:
        raise RuntimeError(
            f"No se pudo crear el directorio de la clave del planificador "
            f"({path.parent}): {exc}"
        ) from exc
    if overwrite:
        tmp = path.with_name(f".{path.name}.tmp-{os.getpid()}")
        fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        try:
            with os.fdopen(fd, "wb") as handle:
                handle.write(data)
            os.chmod(tmp, 0o600)
            os.replace(tmp, path)
        except Exception:
            try:
                tmp.unlink(missing_ok=True)
            except OSError:  # pragma: no cover - limpieza best-effort
                pass
            raise
        return True

    try:
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    except FileExistsError:
        return False
    with os.fdopen(fd, "wb") as handle:
        handle.write(data)
    return True


def _ensure_key_file() -> Path:
    """Garantiza la clave en ``password_key_file`` y migra la antigua.

    Si existe la clave heredada en ``SECRETS_DIR/scheduler_password.key``, se
    copia al directorio dedicado y se retira del volumen compartido para que
    las credenciales cifradas sigan descifrándose sin perder datos.
    """
    key_file = password_key_file()
    if _read_key(key_file) is not None:
        try:
            key_file.chmod(0o600)
        except OSError:  # pragma: no cover - sistemas sin permisos POSIX
            pass
        return key_file

    legacy = _legacy_key_file()
    legacy_data = _read_key(legacy) if legacy != key_file else None
    if legacy_data is not None:
        stored = _store_key(key_file, legacy_data)
        current = _read_key(key_file)
        if stored or current == legacy_data:
            try:
                legacy.unlink(missing_ok=True)
            except OSError:  # pragma: no cover - best-effort
                logger.warning(
                    "No se pudo retirar la clave heredada del planificador en %s",
                    legacy,
                )
            logger.warning(
                "Clave del planificador migrada de %s a %s; rota la clave con "
                "'flask --app app scheduler-rotate-key' para completar M3.",
                legacy,
                key_file,
            )
            try:
                key_file.chmod(0o600)
            except OSError:  # pragma: no cover
                pass
            return key_file

    from cryptography.fernet import Fernet

    _store_key(key_file, Fernet.generate_key())
    try:
        key_file.chmod(0o600)
    except OSError:  # pragma: no cover
        pass
    return key_file


def _fernet_candidates() -> list:
    """Devuelve los cifradores disponibles: primario, respaldo y legado.

    El orden importa para cifrar (siempre el primario); para descifrar se
    prueban todos, lo que permite una rotación segura sin perder tokens si el
    proceso se interrumpe a mitad.
    """
    from cryptography.fernet import Fernet

    import config

    explicit = str(getattr(config, "SCHEDULER_KEY", "") or "").strip()
    if explicit:
        return [Fernet(explicit.encode("utf-8"))]

    key_file = _ensure_key_file()
    seen: set[bytes] = set()
    candidates: list = []
    for path in (key_file, _backup_key_file(), _legacy_key_file()):
        data = _read_key(path)
        if not data or data in seen:
            continue
        seen.add(data)
        try:
            candidates.append(Fernet(data))
        except (ValueError, TypeError):
            logger.warning("Clave Fernet inválida en %s; se ignora", path)
    if not candidates:
        raise ValueError(
            f"No hay una clave Fernet válida para el planificador en {key_file}."
        )
    return candidates


def _fernet():
    """Devuelve el cifrador Fernet primario, creando la clave con 0600."""
    return _fernet_candidates()[0]


def encrypt_secret(secret: str) -> str:
    """Cifra una cadena para guardarla en ``schedules.params``."""
    if not secret:
        return ""
    return _fernet().encrypt(secret.encode("utf-8")).decode("utf-8")


def decrypt_secret(token: str) -> str:
    """Descifra lo generado por ``encrypt_secret``; cadena vacía si falla."""
    if not token:
        return ""
    from cryptography.fernet import InvalidToken

    try:
        candidates = _fernet_candidates()
    except (OSError, ValueError, RuntimeError) as exc:
        logger.warning("No se pudo cargar la clave del planificador: %s", exc)
        return ""
    for fernet in candidates:
        try:
            return fernet.decrypt(token.encode("utf-8")).decode("utf-8")
        except (InvalidToken, ValueError, TypeError):
            continue
    # Token corrupto, clave rotada o base64 inválido: el llamador decide
    # desactivar el disparo sin propagar el fallo.
    logger.warning("No se pudo descifrar la credencial programada")
    return ""


def rotate_key(db_path: str | None = None) -> dict[str, int]:
    """Genera una nueva clave Fernet y recifra las credenciales guardadas.

    Antes de tocar la base descifra **todos** los campos ``*_enc`` de
    ``schedules`` con las claves vigentes; si alguno falla no rota nada. La
    clave anterior se conserva temporalmente como ``<clave>.old`` durante la
    operación para que un corte a mitad no inutilice los tokens antiguos, y se
    elimina al completar la actualización.
    """
    from cryptography.fernet import Fernet, InvalidToken

    import config
    from models.db import get_connection

    if str(getattr(config, "SCHEDULER_KEY", "") or "").strip():
        raise RuntimeError(
            "La clave del planificador está inyectada por ACC_SCHEDULER_KEY. "
            "Rótala en el gestor de secretos y vuelve a cifrar las "
            "credenciales con la nueva clave."
        )
    if db_path is None:
        from config import resolve_db_path

        db_path = str(resolve_db_path())

    key_file = _ensure_key_file()
    old_primary = _read_key(key_file)
    if old_primary is None:  # pragma: no cover - _ensure_key_file lo garantiza
        raise RuntimeError(f"No se encontró la clave del planificador en {key_file}")
    old_fernets = _fernet_candidates()

    new_key = Fernet.generate_key()
    new_fernet = Fernet(new_key)

    with get_connection(db_path) as conn:
        rows = conn.execute("SELECT id, params FROM schedules").fetchall()

    updates: list[tuple[str, int]] = []
    secrets_rotated = 0
    for row in rows:
        try:
            params = json.loads(row["params"] or "{}")
        except (ValueError, TypeError):
            continue
        if not isinstance(params, dict):
            continue
        changed = False
        for field, value in list(params.items()):
            if not field.endswith("_enc") or not isinstance(value, str) or not value:
                continue
            plaintext: str | None = None
            for fernet in old_fernets:
                try:
                    plaintext = fernet.decrypt(value.encode("utf-8")).decode("utf-8")
                    break
                except (InvalidToken, ValueError, TypeError):
                    continue
            if plaintext is None:
                raise RuntimeError(
                    f"No se pudo descifrar '{field}' de la programación "
                    f"{row['id']}; no se rota la clave para no perder datos."
                )
            params[field] = new_fernet.encrypt(plaintext.encode("utf-8")).decode(
                "utf-8"
            )
            secrets_rotated += 1
            changed = True
        if changed:
            updates.append((json.dumps(params, ensure_ascii=False), int(row["id"])))

    backup = _backup_key_file()
    try:
        _store_key(backup, old_primary, overwrite=True)
        _store_key(key_file, new_key, overwrite=True)
    except OSError as exc:
        raise RuntimeError(
            f"No se pudo escribir la nueva clave del planificador en {key_file}: "
            f"{exc}. ¿Está montada como solo lectura?"
        ) from exc

    try:
        with get_connection(db_path) as conn:
            for payload, schedule_id in updates:
                conn.execute(
                    "UPDATE schedules SET params = ? WHERE id = ?",
                    (payload, schedule_id),
                )
    except Exception:
        # Restaurar la clave primaria anterior: los tokens de la base siguen
        # cifrados con ella porque la transacción se revirtió.
        _store_key(key_file, old_primary, overwrite=True)
        try:
            backup.unlink(missing_ok=True)
        except OSError:  # pragma: no cover
            pass
        raise

    try:
        backup.unlink(missing_ok=True)
    except OSError:  # pragma: no cover
        logger.warning("No se pudo eliminar la clave de respaldo %s", backup)
    return {"schedules": len(updates), "secrets": secrets_rotated}


def scan_once(
    db_path: str,
    launch: Callable[[Any, dict[str, Any]], bool],
    max_launch: int = 10,
) -> int:
    """Revisa programaciones vencidas y dispara las que correspondan.

    ``launch(schedule, params)`` decide si realmente arranca el lote (ya se
    encarga de llamar a ``Schedule.mark_run``). Devuelve cuántas se lanzaron.

    Una programación cuya tarea no está activa en el catálogo se desactiva con
    un error registrado en lugar de quedarse reintentando para siempre.
    """
    from models.ops import Schedule
    from services.task_catalog import get_task

    launched = 0
    for schedule in Schedule.due_rows(db_path):
        if launched >= max_launch:
            break
        # Solo un proceso puede reclamar la fila. El claim caduca, así que un
        # proceso caído no bloquea la programación para siempre.
        if not Schedule.claim(
            schedule["id"],
            owner=str(os.getpid()),
            lease_seconds=SCHEDULE_CLAIM_LEASE_SECONDS,
            db_path=db_path,
        ):
            continue
        try:
            params = dict(json.loads(schedule["params"] or "{}"))
        except (ValueError, TypeError):  # JSON corrupto o params no es un objeto
            params = {}

        task = get_task(schedule["task_id"])
        if task is None or task.get("status") != "active":
            Schedule.mark_run(
                schedule["id"],
                error="La tarea ya no está activa en el catálogo.",
                disable=True,
                db_path=db_path,
            )
            continue

        try:
            if launch(schedule, params):
                launched += 1
        except Exception as exc:  # pragma: no cover - salvaguarda
            logger.exception("Programación %s falló al lanzar", schedule["id"])
            # Un fallo del lanzador puede ser transitorio (por ejemplo, la
            # cola de trabajos). Se registra y se reintenta con espera en
            # lugar de apagar la programación de forma permanente.
            Schedule.mark_run(
                schedule["id"],
                error=str(exc),
                retry_delay_seconds=SCHEDULE_RETRY_DELAY_SECONDS,
                db_path=db_path,
            )
    return launched


def _acquire_instance_lock() -> bool:
    """Toma un lock exclusivo de proceso para el scheduler.

    Con varios workers de Gunicorn todos importan ``app.py`` y podrían
    arrancar su propio hilo. Solo el primero en tomar el lock programa
    ejecuciones; los demás lo dejan en manos del líder. El lock se libera al
    terminar el proceso.
    """
    global _lock_fd, _lock_path
    if _lock_fd is not None:
        return True
    from config import resolve_db_path

    if fcntl is None:
        logger.warning(
            "fcntl no está disponible; no se puede garantizar un único "
            "programador. Ejecuta el scheduler en un proceso dedicado."
        )
        return True

    # El lock vive junto a la base de datos: es la misma ruta para todos los
    # workers, exista o no el directorio de secretos de producción.
    try:
        path = Path(resolve_db_path()).parent / "scheduler.lock"
    except RuntimeError as exc:
        logger.warning("No se puede resolver la ruta del lock: %s", exc)
        return False
    try:
        path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        fd = os.open(path, os.O_CREAT | os.O_RDWR, 0o600)
    except OSError as exc:
        logger.warning(
            "No se pudo abrir el lock del scheduler (%s): %s. No se inicia.",
            path,
            exc,
        )
        return False
    try:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        os.close(fd)
        logger.info("Otro proceso ya ejecuta el scheduler; este proceso no lo inicia.")
        return False
    try:
        os.ftruncate(fd, 0)
        os.write(fd, str(os.getpid()).encode("ascii", "ignore"))
    except OSError:  # pragma: no cover - metadato best-effort
        pass
    _lock_fd = fd
    _lock_path = path
    return True


def release_instance_lock() -> None:
    """Libera el lock del scheduler (útil en apagados ordenados y pruebas)."""
    global _lock_fd, _lock_path
    if _lock_fd is None:
        return
    try:
        if fcntl is not None:
            fcntl.flock(_lock_fd, fcntl.LOCK_UN)
    except OSError:  # pragma: no cover
        pass
    try:
        os.close(_lock_fd)
    except OSError:  # pragma: no cover
        pass
    _lock_fd = None
    _lock_path = None


def start(
    launch: Callable[[Any, dict[str, Any]], bool],
    db_path_provider: Callable[[], str],
    interval: float = SCAN_INTERVAL,
    maintenance: Callable[[], None] | None = None,
    maintenance_interval: float = 24 * 3600,
) -> threading.Thread | None:
    """Arranca el hilo de revisión si corresponde y no está ya corriendo.

    ``maintenance`` se ejecuta de forma periódica (cada
    ``maintenance_interval`` segundos) dentro del mismo hilo: la retención de
    historial no depende de que el proceso se reinicie. Respeta
    ``ACC_SCHEDULER_ENABLED``, ``ACC_ROLE`` y el lock de instancia.
    Devuelve el hilo, o ``None`` si este proceso no debe programar.
    """
    from config import PROCESS_ROLE, SCHEDULER_ENABLED

    if not SCHEDULER_ENABLED:
        logger.info("Scheduler desactivado por ACC_SCHEDULER_ENABLED=0.")
        return None
    if PROCESS_ROLE in {"web", "cli"}:
        logger.info(
            "Scheduler no iniciado en este proceso (ACC_ROLE=%s).",
            PROCESS_ROLE,
        )
        return None
    global _thread
    if _thread is not None and _thread.is_alive():
        return _thread
    if not _acquire_instance_lock():
        return None
    _no_stop.clear()

    def _loop() -> None:
        # El arranque ya aplica la retención una vez; no se repite de
        # inmediato al entrar en el bucle.
        last_maintenance = time.monotonic()
        while not _no_stop.is_set():
            try:
                scan_once(db_path_provider(), launch)
            except Exception:  # pragma: no cover - salvaguarda
                logger.exception("El programador falló una revisión")
            if maintenance is not None and (
                time.monotonic() - last_maintenance >= maintenance_interval
            ):
                try:
                    maintenance()
                except Exception:  # pragma: no cover - salvaguarda
                    logger.exception("Fallo el mantenimiento periódico")
                last_maintenance = time.monotonic()
            _no_stop.wait(interval)

    _thread = threading.Thread(target=_loop, name="acc-schedules", daemon=True)
    _thread.start()
    return _thread


def stop(timeout: float = 5.0) -> None:
    """Detiene el hilo del scheduler y libera el lock de instancia."""
    global _thread
    _no_stop.set()
    thread = _thread
    if thread is not None and thread.is_alive():
        thread.join(timeout=timeout)
    _thread = None
    release_instance_lock()
