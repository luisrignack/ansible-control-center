# services/ansible_runner.py
# Wrapper para ejecutar playbooks de Ansible de forma segura.
#
# La contraseña candidata nunca se pasa por la línea de comandos (visible en
# ``ps``): se escribe en un fichero temporal 0600 y se pasa con
# ``--extra-vars @fichero``. El fichero se borra siempre al terminar.
#
# La fase P4 añade dos operaciones:
#   * ``inspect_host``: lee hora, zona horaria, NTP y RTC sin cambiar nada.
#   * ``apply_host``: aplica el cambio, verifica el resultado y devuelve el
#     estado previo y posterior.
from __future__ import annotations

import base64
import json
import logging
import os
import re
import subprocess
import threading
import time
from collections import deque
from collections.abc import Callable
from datetime import UTC, datetime
from typing import Any

from config import (
    ANSIBLE_CFG,
    APT_BLOCKED_OS,
    APT_INSPECT_PLAYBOOK_FILE,
    APT_MIN_FREE_GB,
    APT_UPGRADE_PLAYBOOK_FILE,
    BIN_ANSIBLE_PLAYBOOK,
    CONNECT_TIMEOUT,
    DRY_RUN,
    FIREWALL_APPLY_PLAYBOOK_FILE,
    FIREWALL_INSPECT_PLAYBOOK_FILE,
    HOST_KEY_CHECKING,
    INSPECT_PLAYBOOK_FILE,
    MAX_OUTPUT_BUFFER_LINES,
    PASSWORD_APPLY_PLAYBOOK_FILE,
    PASSWORD_INSPECT_PLAYBOOK_FILE,
    PLAYBOOK_FILE,
    PLAYBOOK_TIMEOUT,
    SSH_HOST_KEY_POLICY,
    TIME_VERIFY_TOLERANCE,
    WALLPAPER_APPLY_PLAYBOOK_FILE,
    WALLPAPER_INSPECT_PLAYBOOK_FILE,
    WINDOWS_APPLY_PLAYBOOK_FILE,
    WINDOWS_INSPECT_PLAYBOOK_FILE,
    WINRM_PORT,
    WINRM_SERVER_CERT_VALIDATION,
    WINRM_TRANSPORT,
)
from services.job_queue import JobCancelled
from services.secure_temp import secure_temp_file

logger = logging.getLogger(__name__)

_STATE_B64_RE = re.compile(r"HORA_STATE_B64=([A-Za-z0-9+/=]+)")
_BEFORE_B64_RE = re.compile(r"HORA_BEFORE_B64=([A-Za-z0-9+/=]+)")
_STATE_JSON_RE = re.compile(r"HORA_STATE=(\{.*\})")
_BEFORE_JSON_RE = re.compile(r"HORA_BEFORE=(\{.*\})")

# Mensajes con los que Ansible/OpenSSH indican que el problema es la
# contraseña de ``sudo``, no la de la conexión. Solo estos fallos se reintentan
# con otra candidata como contraseña de ``sudo``.
_SUDO_PASSWORD_MARKERS = (
    "incorrect sudo password",
    "missing sudo password",
    "sudo: a password is required",
)


def _result(host: str, success: bool, **extra: Any) -> dict[str, Any]:
    result: dict[str, Any] = {
        "success": success,
        "host": host,
        "output": "",
        "error": "",
        "ok_count": 0,
        "changed_count": 0,
        "failed_count": 0,
        "unreachable_count": 0,
    }
    result.update(extra)
    return result


def _emit_line(callback: Callable[[str], None] | None, message: str) -> None:
    """Entrega una línea a la consola sin dejar que un fallo tumbe el flujo."""
    if callback is None:
        return
    try:
        callback(message)
    except Exception:  # pragma: no cover - salvaguarda
        logger.exception("Error en el callback de salida de Ansible")


def ansible_environment() -> dict[str, str]:
    """Entorno mínimo para las llamadas a Ansible, sin secretos.

    No se hereda ``os.environ`` completo: variables como la clave de sesión,
    la contraseña maestra o credenciales de nube no deben llegar a un proceso
    hijo que ejecuta código remoto. Solo se conservan las variables necesarias
    para localizar binarios, idioma y configuración explícita de Ansible.
    """
    allowed = {
        "PATH",
        "HOME",
        "LANG",
        "LANGUAGE",
        "TERM",
        "TMPDIR",
        "TZ",
        "USER",
        "LOGNAME",
        "SHELL",
        "XDG_CACHE_HOME",
        "XDG_CONFIG_HOME",
        "SSH_AUTH_SOCK",
    }
    env = {
        key: value
        for key, value in os.environ.items()
        if key in allowed
        or key.startswith(("ANSIBLE_", "LC_"))
        or key in {"http_proxy", "https_proxy", "no_proxy"}
    }
    env["ANSIBLE_CONFIG"] = str(ANSIBLE_CFG)
    env["ANSIBLE_NOCOLOR"] = "1"
    # En contenedores con raíz de solo lectura Ansible intenta crear
    # ``~/.ansible/cp`` para el ControlPath de SSH y falla con Errno 30.
    # Un directorio en /tmp es escribible y conserva el valor explícito si existe.
    env.setdefault("ANSIBLE_SSH_CONTROL_PATH_DIR", "/tmp/ansible-ssh-cp")
    # Evita que Ansible intente pedir contraseñas interactivamente.
    env["ANSIBLE_HOST_KEY_CHECKING"] = "True" if HOST_KEY_CHECKING else "False"
    # Política de host keys. ``accept-new`` se traduce a la opción de OpenSSH
    # que registra la huella en el primer contacto sin preguntar, pero sigue
    # rechazando un cambio de clave. Con ``strict`` no se define nada y manda
    # el known_hosts existente. Se descarta cualquier valor heredado para que
    # la política configurada sea la única fuente de verdad.
    env.pop("ANSIBLE_SSH_COMMON_ARGS", None)
    if SSH_HOST_KEY_POLICY == "accept-new":
        env["ANSIBLE_SSH_COMMON_ARGS"] = "-o StrictHostKeyChecking=accept-new"
    return env


def _invoke_playbook(
    host: str,
    user: str,
    password: str | None,
    playbook_path: str,
    extra_vars: dict[str, Any],
    timeout: int | None = None,
    line_callback: Callable[[str], None] | None = None,
    cancel_event: threading.Event | None = None,
    private_key: str | None = None,
    connection: str | None = None,
    become_password: str | None = None,
) -> subprocess.CompletedProcess:
    """Ejecuta ``ansible-playbook`` con las credenciales en un fichero 0600.

    Si se pasa ``line_callback`` o ``cancel_event``, la salida se lee línea a
    línea y el proceso se puede cancelar en caliente. Sin callback se mantiene
    la ruta clásica con ``subprocess.run``.
    """
    path = str(playbook_path)
    payload = dict(extra_vars)
    payload["ansible_password"] = password
    # ``sudo`` puede exigir una contraseña distinta de la de SSH. Si no se
    # indica otra, se mantiene el comportamiento anterior (la misma).
    payload["ansible_become_password"] = become_password or password
    if private_key:
        # La clave se pasa por variables de conexión, no por línea de
        # comandos, para que no aparezca en ``ps`` ni en el historial.
        payload["ansible_ssh_private_key_file"] = private_key
    if connection == "winrm":
        # Windows: la conexión es WinRM (también por variables, nunca por
        # línea de comandos). El playbook define ``become: false`` porque el
        # escalamiento sudo no aplica a WinRM.
        payload["ansible_connection"] = "winrm"
        payload["ansible_port"] = str(WINRM_PORT)
        payload["ansible_winrm_transport"] = WINRM_TRANSPORT
        payload["ansible_winrm_server_cert_validation"] = WINRM_SERVER_CERT_VALIDATION

    with secure_temp_file(
        json.dumps(payload), prefix=".ansible-vars-", suffix=".json"
    ) as vars_file:
        cmd = [
            BIN_ANSIBLE_PLAYBOOK,
            path,
            "-i",
            f"{host},",
            "-u",
            user,
            "--extra-vars",
            f"@{vars_file}",
            "--timeout",
            str(CONNECT_TIMEOUT),
        ]
        env = ansible_environment()
        if line_callback is None and cancel_event is None:
            return subprocess.run(
                cmd,
                capture_output=True,
                text=True,
                timeout=timeout or PLAYBOOK_TIMEOUT,
                env=env,
                check=False,
            )
        return _run_streaming(cmd, env, timeout, line_callback, cancel_event)


def _run_streaming(
    cmd: list[str],
    env: dict[str, str],
    timeout: int | None,
    line_callback: Callable[[str], None] | None,
    cancel_event: threading.Event | None = None,
) -> subprocess.CompletedProcess:
    """Ejecuta un proceso y entrega su salida línea a línea.

    Se usa un hilo lector para no bloquear el pipe si el proceso escribe mucho.
    El proceso se sondea cada 200 ms para poder atender una cancelación sin
    esperar al timeout completo. Al expirar o cancelarse se mata y se propaga
    la excepción correspondiente. La copia en memoria se acota a
    ``MAX_OUTPUT_BUFFER_LINES`` líneas: el callback sigue recibiendo todas.
    """
    process = subprocess.Popen(
        cmd,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        bufsize=1,
        env=env,
    )
    lines: deque = deque(maxlen=max(100, int(MAX_OUTPUT_BUFFER_LINES)))

    def _reader() -> None:
        stream = process.stdout
        if stream is None:  # pragma: no cover - Popen siempre lo crea
            return
        try:
            for line in iter(stream.readline, ""):
                lines.append(line)
                if line_callback is None:
                    continue
                try:
                    line_callback(line.rstrip("\r\n"))
                except Exception:  # pragma: no cover - salvaguarda
                    logger.exception("Error en el callback de salida de Ansible")
        finally:
            try:
                stream.close()
            except OSError:  # pragma: no cover - cierre defensivo
                pass

    reader = threading.Thread(target=_reader, name="ansible-output", daemon=True)
    reader.start()

    limit = timeout or PLAYBOOK_TIMEOUT
    deadline = time.monotonic() + limit
    returncode: int | None = None
    while returncode is None:
        try:
            returncode = process.wait(timeout=0.2)
        except subprocess.TimeoutExpired:
            if cancel_event is not None and cancel_event.is_set():
                process.kill()
                process.wait()
                reader.join(timeout=2)
                raise JobCancelled("Operación cancelada por el usuario.")
            if time.monotonic() >= deadline:
                process.kill()
                process.wait()
                reader.join(timeout=2)
                raise subprocess.TimeoutExpired(cmd, limit)

    reader.join(timeout=2)
    return subprocess.CompletedProcess(
        cmd, returncode, stdout="".join(lines), stderr=""
    )


def _decode_b64_marker(output: str, marker: str) -> dict[str, Any] | None:
    """Decodifica un marcador ``<marker>_B64=<base64-json>``."""
    match = re.search(rf"{re.escape(marker)}_B64=([A-Za-z0-9+/=]+)", output)
    if not match:
        return None
    try:
        raw = base64.b64decode(match.group(1)).decode("utf-8")
        value = json.loads(raw)
    except (ValueError, UnicodeDecodeError, json.JSONDecodeError):
        return None
    return value if isinstance(value, dict) else None


def _decode_json_marker(output: str, marker: str) -> dict[str, Any] | None:
    """Compatibilidad con salida no codificada: ``<marker>={json}``."""
    match = re.search(rf"{re.escape(marker)}=(\{{.*\}})", output)
    if not match:
        return None
    raw = match.group(1).replace('\\"', '"').replace("\\\\", "\\")
    try:
        value = json.loads(raw)
    except json.JSONDecodeError:
        return None
    return value if isinstance(value, dict) else None


def _decode_state(output: str, marker: str) -> dict[str, Any] | None:
    """Lee un estado publicado por el playbook (base64 o JSON plano)."""
    return _decode_b64_marker(output, marker) or _decode_json_marker(output, marker)


def _decode_text_marker(output: str, marker: str) -> str:
    """Lee un marcador de texto/base64; devuelve cadena vacía si no existe."""
    b64_match = re.search(rf"{re.escape(marker)}_B64=([A-Za-z0-9+/=]*)", output)
    if b64_match:
        token = b64_match.group(1)
        if not token:
            return ""
        try:
            return base64.b64decode(token).decode("utf-8")
        except (ValueError, UnicodeDecodeError):
            return ""
    text_match = re.search(rf"{re.escape(marker)}=([^\r\n\"]+)", output)
    return text_match.group(1).strip() if text_match else ""


def _decode_bool_marker(output: str, marker: str) -> bool | None:
    text = _decode_text_marker(output, marker).strip().lower()
    if text in {"true", "yes", "1"}:
        return True
    if text in {"false", "no", "0"}:
        return False
    return None


def _wallpaper_dest_from_uri(uri: str) -> str:
    """Ruta local de una URI ``file://`` usada por GNOME."""
    return uri[7:] if (uri or "").startswith("file://") else (uri or "")


def _epoch_for(value: str, time_mode: str) -> int:
    """Convierte una hora ``AAAA-MM-DDTHH:MM`` a epoch si el modo es UTC."""
    if time_mode != "utc":
        return 0
    try:
        parsed = datetime.strptime(value, "%Y-%m-%dT%H:%M")
    except (TypeError, ValueError):
        return 0
    return int(parsed.replace(tzinfo=UTC).timestamp())


def _missing_playbook(host: str, path: str) -> dict[str, Any]:
    logger.error("Playbook not found: %s", path)
    return _result(
        host,
        False,
        error=f"Playbook no encontrado: {path}",
        playbook_path=path,
    )


def _playbook_error(host: str, path: str, process: subprocess.CompletedProcess) -> str:
    return process.stderr.strip() or process.stdout.strip() or "El playbook falló."


def _sudo_password_rejected(process: subprocess.CompletedProcess) -> bool:
    """Indica si el playbook falló por una contraseña de ``sudo`` incorrecta.

    Se inspeccionan los mensajes conocidos de Ansible y OpenSSH; con un límite
    de intentos ya agotado el mensaje suele ser ``Missing sudo password`` y con
    una contraseña equivocada ``Incorrect sudo password``.
    """
    text = f"{process.stdout or ''}\n{process.stderr or ''}".lower()
    return any(marker in text for marker in _SUDO_PASSWORD_MARKERS)


def run_ansible_playbook(
    host: str,
    user: str,
    action: str,
    value: str,
    password: str | None = None,
    playbook_path: str | None = None,
    timeout: int | None = None,
    line_callback: Callable[[str], None] | None = None,
    cancel_event: threading.Event | None = None,
    private_key: str | None = None,
    connection: str | None = None,
) -> dict[str, Any]:
    """Ejecuta el playbook de configuración de hora contra un host.

    Se conserva por compatibilidad con el flujo anterior. En modo ``DRY_RUN``
    no se toca ningún equipo: se devuelve un resultado simulado.
    """
    path = str(playbook_path or PLAYBOOK_FILE)

    if not os.path.exists(path):
        return _missing_playbook(host, path)

    if DRY_RUN:
        logger.info("DRY RUN: se omite el playbook %s en %s", path, host)
        _emit_line(
            line_callback,
            f"[DRY RUN] Se habría ejecutado {path} en {host} "
            f"(acción={action}, valor={value}, usuario={user})",
        )
        return _result(
            host,
            True,
            output=(
                f"[DRY RUN] Se habría ejecutado {path} en {host} "
                f"(acción={action}, valor={value}, usuario={user})"
            ),
            ok_count=0,
            changed_count=0,
            dry_run=True,
            simulated=True,
            playbook_path=path,
        )

    if not password:
        return _result(
            host,
            False,
            error="No se proporcionó ninguna contraseña candidata.",
            playbook_path=path,
        )

    try:
        process = _invoke_playbook(
            host=host,
            user=user,
            password=password,
            playbook_path=path,
            extra_vars={
                "accion": action,
                "valor": value,
                "modo_hora": "utc",
                "valor_epoch": _epoch_for(value, "utc") if action == "TIME" else 0,
                "ntp_policy": "keep",
                "ntp_servers": [],
                "sync_rtc": False,
                "force": False,
                "tolerancia": TIME_VERIFY_TOLERANCE,
                "target_host": host,
                "requiere_ntp_off": True,
                "local_fold": "",
                "zona_horaria": "",
                "ntp_settle": 0,
            },
            timeout=timeout,
            line_callback=line_callback,
            cancel_event=cancel_event,
            private_key=private_key,
            connection=connection,
        )
    except FileNotFoundError:
        return _result(
            host,
            False,
            error="ansible-playbook no encontrado. Verifica la instalación de Ansible.",
            playbook_path=path,
        )
    except JobCancelled:
        return _result(
            host,
            False,
            error="Operación cancelada por el usuario.",
            playbook_path=path,
        )
    except subprocess.TimeoutExpired:
        return _result(
            host,
            False,
            error=f"Timeout al ejecutar el playbook ({timeout or PLAYBOOK_TIMEOUT}s).",
            playbook_path=path,
        )
    except Exception as exc:  # pragma: no cover - salvaguarda
        logger.exception("Error ejecutando playbook para %s", host)
        return _result(host, False, error=str(exc), playbook_path=path)

    # Compatibilidad con llamadas antiguas: ya no basta con que el proceso
    # termine bien. Igual que ``apply_host``, exige la verificación publicada
    # por el playbook para no reportar como éxito un cambio sin confirmar.
    verified = _decode_bool_marker(process.stdout, "HORA_VERIFIED")
    success = process.returncode == 0 and verified is True
    error = ""
    if process.returncode != 0:
        error = _playbook_error(host, path, process)
    elif verified is False:
        error = (
            _decode_text_marker(process.stdout, "HORA_ERRORS")
            or "La verificación posterior no coincide con el objetivo."
        )
    elif verified is None:
        error = "El playbook no devolvió el resultado de verificación " "HORA_VERIFIED."

    return _result(
        host,
        success,
        output=process.stdout.strip(),
        error=error,
        playbook_path=path,
    )


def inspect_host(
    host: str,
    user: str,
    password: str | None = None,
    timeout: int | None = None,
    line_callback: Callable[[str], None] | None = None,
    force_real: bool = False,
    cancel_event: threading.Event | None = None,
    private_key: str | None = None,
    connection: str | None = None,
) -> dict[str, Any]:
    """Lee el estado de hora/zona horaria/NTP de un host sin cambiar nada.

    Devuelve ``state`` con el diccionario publicado por el playbook o ``None``
    si no se pudo obtener.

    Con ``connection == "winrm"`` inspecciona un host Windows con su playbook
    equivalente (solo soporta la zona horaria de momento).

    La inspección es de solo lectura, así que la vista previa la ejecuta de
    verdad incluso en ``DRY_RUN`` (``force_real=True``). Simularla haría que
    hosts inalcanzables aparecieran como inspeccionados correctamente.
    """
    path = str(
        WINDOWS_INSPECT_PLAYBOOK_FILE
        if connection == "winrm"
        else INSPECT_PLAYBOOK_FILE
    )

    if not os.path.exists(path):
        return _missing_playbook(host, path)

    if DRY_RUN and not force_real:
        logger.info("DRY RUN: se omite la inspección de %s", host)
        _emit_line(line_callback, f"[DRY RUN] Se habría inspeccionado {host}")
        return _result(
            host,
            True,
            output=f"[DRY RUN] Se habría inspeccionado {host}",
            dry_run=True,
            state=None,
            playbook_path=path,
        )

    if not password:
        return _result(
            host,
            False,
            error="No se proporcionó ninguna contraseña candidata.",
            playbook_path=path,
        )

    try:
        process = _invoke_playbook(
            host=host,
            user=user,
            password=password,
            playbook_path=path,
            extra_vars={},
            timeout=timeout,
            line_callback=line_callback,
            cancel_event=cancel_event,
            private_key=private_key,
            connection=connection,
        )
    except FileNotFoundError:
        return _result(
            host,
            False,
            error="ansible-playbook no encontrado. Verifica la instalación de Ansible.",
            playbook_path=path,
        )
    except JobCancelled:
        return _result(
            host,
            False,
            error="Operación cancelada por el usuario.",
            playbook_path=path,
        )
    except subprocess.TimeoutExpired:
        return _result(
            host,
            False,
            error=f"Timeout al inspeccionar el host ({timeout or PLAYBOOK_TIMEOUT}s).",
            playbook_path=path,
        )
    except Exception as exc:  # pragma: no cover - salvaguarda
        logger.exception("Error inspeccionando %s", host)
        return _result(host, False, error=str(exc), playbook_path=path)

    state = _decode_state(process.stdout, "HORA_STATE")
    success = process.returncode == 0 and state is not None
    error = ""
    if process.returncode != 0:
        error = _playbook_error(host, path, process)
    elif state is None:
        error = "El playbook de inspección no devolvió el estado HORA_STATE."

    return _result(
        host,
        success,
        output=process.stdout.strip(),
        error=error,
        state=state,
        playbook_path=path,
    )


def inspect_wallpaper(
    host: str,
    user: str,
    password: str | None = None,
    timeout: int | None = None,
    line_callback: Callable[[str], None] | None = None,
    cancel_event: threading.Event | None = None,
    private_key: str | None = None,
) -> dict[str, Any]:
    """Lee el tapiz configurado en un host Linux/GNOME sin cambiar nada.

    La inspección es de solo lectura: se ejecuta de verdad incluso en
    ``DRY_RUN`` para que la vista previa no oculte hosts caídos.
    """
    path = str(WALLPAPER_INSPECT_PLAYBOOK_FILE)

    if not os.path.exists(path):
        return _missing_playbook(host, path)

    if not password:
        return _result(
            host,
            False,
            error="No se proporcionó ninguna contraseña candidata.",
            playbook_path=path,
        )

    try:
        process = _invoke_playbook(
            host=host,
            user=user,
            password=password,
            playbook_path=path,
            extra_vars={},
            timeout=timeout,
            line_callback=line_callback,
            cancel_event=cancel_event,
            private_key=private_key,
            connection="ssh",
        )
    except FileNotFoundError:
        return _result(
            host,
            False,
            error="ansible-playbook no encontrado. Verifica la instalación de Ansible.",
            playbook_path=path,
        )
    except JobCancelled:
        return _result(
            host,
            False,
            error="Operación cancelada por el usuario.",
            playbook_path=path,
        )
    except subprocess.TimeoutExpired:
        return _result(
            host,
            False,
            error=f"Timeout al inspeccionar el host ({timeout or PLAYBOOK_TIMEOUT}s).",
            playbook_path=path,
        )
    except Exception as exc:  # pragma: no cover - salvaguarda
        logger.exception("Error inspeccionando el tapiz de %s", host)
        return _result(host, False, error=str(exc), playbook_path=path)

    state = _decode_state(process.stdout, "TAPIZ_STATE")
    success = process.returncode == 0 and state is not None
    error = ""
    if process.returncode != 0:
        error = _playbook_error(host, path, process)
    elif state is None:
        error = "El playbook de inspección no devolvió el estado TAPIZ_STATE."

    return _result(
        host,
        success,
        output=process.stdout.strip(),
        error=error,
        state=state,
        playbook_path=path,
    )


def inspect_apt(
    host: str,
    user: str,
    password: str | None = None,
    min_free_gb: float | None = None,
    timeout: int | None = None,
    line_callback: Callable[[str], None] | None = None,
    cancel_event: threading.Event | None = None,
    private_key: str | None = None,
) -> dict[str, Any]:
    """Lee el estado de actualización de un host con apt sin cambiar nada.

    No ejecuta ``apt-get update`` ni modifica paquetes: solo recolecta el
    sistema operativo, recursos y espacio, y estima con ``apt-get -s``. La
    inspección se ejecuta de verdad incluso en ``DRY_RUN`` para que la vista
    previa no oculte hosts caídos.
    """
    path = str(APT_INSPECT_PLAYBOOK_FILE)

    if not os.path.exists(path):
        return _missing_playbook(host, path)

    if not password:
        return _result(
            host,
            False,
            error="No se proporcionó ninguna contraseña candidata.",
            playbook_path=path,
        )

    try:
        process = _invoke_playbook(
            host=host,
            user=user,
            password=password,
            playbook_path=path,
            extra_vars={
                "min_free_gb": float(
                    min_free_gb if min_free_gb is not None else APT_MIN_FREE_GB
                ),
                "blocked_os": APT_BLOCKED_OS,
                "target_host": host,
            },
            timeout=timeout,
            line_callback=line_callback,
            cancel_event=cancel_event,
            private_key=private_key,
            connection="ssh",
        )
    except FileNotFoundError:
        return _result(
            host,
            False,
            error="ansible-playbook no encontrado. Verifica la instalación de Ansible.",
            playbook_path=path,
        )
    except JobCancelled:
        return _result(
            host,
            False,
            error="Operación cancelada por el usuario.",
            playbook_path=path,
        )
    except subprocess.TimeoutExpired:
        return _result(
            host,
            False,
            error=f"Timeout al inspeccionar el host ({timeout or PLAYBOOK_TIMEOUT}s).",
            playbook_path=path,
        )
    except Exception as exc:  # pragma: no cover - salvaguarda
        logger.exception("Error inspeccionando apt en %s", host)
        return _result(host, False, error=str(exc), playbook_path=path)

    state = _decode_state(process.stdout, "APT_STATE")
    success = process.returncode == 0 and state is not None
    error = ""
    if process.returncode != 0:
        error = _playbook_error(host, path, process)
    elif state is None:
        error = "El playbook de inspección no devolvió el estado APT_STATE."

    return _result(
        host,
        success,
        output=process.stdout.strip(),
        error=error,
        state=state,
        playbook_path=path,
    )


def inspect_password(
    host: str,
    user: str,
    password: str | None = None,
    target_user: str = "ladmin",
    timeout: int | None = None,
    line_callback: Callable[[str], None] | None = None,
    cancel_event: threading.Event | None = None,
    private_key: str | None = None,
) -> dict[str, Any]:
    """Comprueba el usuario objetivo sin cambiar su contraseña.

    La inspección es de solo lectura y se ejecuta de verdad incluso en
    ``DRY_RUN``. Publica ``PASSWORD_STATE`` con la existencia, UID, shell y
    estado de la contraseña; nunca incluye la contraseña nueva.
    """
    path = str(PASSWORD_INSPECT_PLAYBOOK_FILE)

    if not os.path.exists(path):
        return _missing_playbook(host, path)

    if not password:
        return _result(
            host,
            False,
            error="No se proporcionó ninguna contraseña candidata.",
            playbook_path=path,
        )

    try:
        process = _invoke_playbook(
            host=host,
            user=user,
            password=password,
            playbook_path=path,
            extra_vars={"target_user": target_user or "ladmin"},
            timeout=timeout,
            line_callback=line_callback,
            cancel_event=cancel_event,
            private_key=private_key,
            connection="ssh",
        )
    except FileNotFoundError:
        return _result(
            host,
            False,
            error="ansible-playbook no encontrado. Verifica la instalación de Ansible.",
            playbook_path=path,
        )
    except JobCancelled:
        return _result(
            host,
            False,
            error="Operación cancelada por el usuario.",
            playbook_path=path,
        )
    except subprocess.TimeoutExpired:
        return _result(
            host,
            False,
            error=f"Timeout al inspeccionar el host ({timeout or PLAYBOOK_TIMEOUT}s).",
            playbook_path=path,
        )
    except Exception as exc:  # pragma: no cover - salvaguarda
        logger.exception("Error inspeccionando el usuario %s en %s", target_user, host)
        return _result(host, False, error=str(exc), playbook_path=path)

    state = _decode_state(process.stdout, "PASSWORD_STATE")
    success = process.returncode == 0 and state is not None
    error = ""
    if process.returncode != 0:
        error = _playbook_error(host, path, process)
    elif state is None:
        error = "El playbook de inspección no devolvió el estado PASSWORD_STATE."

    return _result(
        host,
        success,
        output=process.stdout.strip(),
        error=error,
        state=state,
        playbook_path=path,
    )


def inspect_firewall(
    host: str,
    user: str,
    password: str | None = None,
    timeout: int | None = None,
    line_callback: Callable[[str], None] | None = None,
    cancel_event: threading.Event | None = None,
    private_key: str | None = None,
) -> dict[str, Any]:
    """Lee el estado del firewall sin cambiar nada.

    Publica ``FIREWALL_STATE`` con el gestor detectado (``ufw``,
    ``firewalld`` o ``none``), si está activo y las IP/redes de origen
    permitidas. La inspección se ejecuta de verdad incluso en ``DRY_RUN``.
    """
    path = str(FIREWALL_INSPECT_PLAYBOOK_FILE)

    if not os.path.exists(path):
        return _missing_playbook(host, path)

    if not password:
        return _result(
            host,
            False,
            error="No se proporcionó ninguna contraseña candidata.",
            playbook_path=path,
        )

    try:
        process = _invoke_playbook(
            host=host,
            user=user,
            password=password,
            playbook_path=path,
            extra_vars={},
            timeout=timeout,
            line_callback=line_callback,
            cancel_event=cancel_event,
            private_key=private_key,
            connection="ssh",
        )
    except FileNotFoundError:
        return _result(
            host,
            False,
            error="ansible-playbook no encontrado. Verifica la instalación de Ansible.",
            playbook_path=path,
        )
    except JobCancelled:
        return _result(
            host,
            False,
            error="Operación cancelada por el usuario.",
            playbook_path=path,
        )
    except subprocess.TimeoutExpired:
        return _result(
            host,
            False,
            error=f"Timeout al inspeccionar el host ({timeout or PLAYBOOK_TIMEOUT}s).",
            playbook_path=path,
        )
    except Exception as exc:  # pragma: no cover - salvaguarda
        logger.exception("Error inspeccionando el firewall en %s", host)
        return _result(host, False, error=str(exc), playbook_path=path)

    state = _decode_state(process.stdout, "FIREWALL_STATE")
    success = process.returncode == 0 and state is not None
    error = ""
    if process.returncode != 0:
        error = _playbook_error(host, path, process)
    elif state is None:
        error = "El playbook de inspección no devolvió el estado FIREWALL_STATE."

    return _result(
        host,
        success,
        output=process.stdout.strip(),
        error=error,
        state=state,
        playbook_path=path,
    )


def apply_host(
    host: str,
    user: str,
    action: str,
    value: str,
    password: str | None = None,
    time_mode: str = "utc",
    private_key: str | None = None,
    ntp_policy: str = "keep",
    ntp_servers: list[str] | None = None,
    sync_rtc: bool = False,
    force: bool = False,
    tolerance: int | None = None,
    timeout: int | None = None,
    line_callback: Callable[[str], None] | None = None,
    local_fold: int | None = None,
    time_zone: str = "",
    requiere_ntp_off: bool = True,
    ntp_settle: int = 0,
    target_epoch: int | None = None,
    cancel_event: threading.Event | None = None,
    connection: str | None = None,
    become_passwords: list[str] | None = None,
    backup_dir: str | None = None,
    wallpaper_path: str | None = None,
    wallpaper_uri: str = "",
    min_free_gb: float | None = None,
    new_password: str = "",
    dry_run: bool | None = None,
) -> dict[str, Any]:
    """Aplica el cambio en un host y verifica el resultado.

    Devuelve, además del éxito, ``before_state``, ``after_state``, ``changed``,
    ``verified``, ``warnings`` y ``deviation``. La verificación se considera
    parte del éxito: un playbook que termina pero no deja el estado esperado
    se reporta como fallo.

    ``become_passwords`` permite probar contraseñas de ``sudo`` distintas de
    la que autentica la conexión SSH: se intenta primero la misma y, si Ansible
    responde que la contraseña de ``sudo`` es incorrecta, se reintenta con cada
    candidata hasta que una funcione. Un reintento por ``sudo`` no ha ejecutado
    ninguna tarea con privilegios, así que es seguro.

    Con ``connection == "winrm"`` aplica el playbook de Windows (equivalente).
    Con ``action == "APT"`` actualiza paquetes de forma segura y puede devolver
    ``attention=True`` (migración o espacio insuficiente) sin aplicar cambios.
    Con ``action == "PASSWORD"`` cambia la contraseña del usuario indicado en
    ``value`` sin incluir el secreto en la salida.
    Con ``action == "FIREWALL"`` activa, desactiva o añade una regla de
    origen en el firewall del host y lo recarga para aplicarla.
    """
    is_wallpaper = action.upper() == "WALLPAPER"
    is_apt = action.upper() == "APT"
    is_password = action.upper() == "PASSWORD"
    is_firewall = action.upper() == "FIREWALL"
    if is_wallpaper:
        path = str(WALLPAPER_APPLY_PLAYBOOK_FILE)
    elif is_apt:
        path = str(APT_UPGRADE_PLAYBOOK_FILE)
    elif is_password:
        path = str(PASSWORD_APPLY_PLAYBOOK_FILE)
    elif is_firewall:
        path = str(FIREWALL_APPLY_PLAYBOOK_FILE)
    elif connection == "winrm":
        path = str(WINDOWS_APPLY_PLAYBOOK_FILE)
    else:
        path = str(PLAYBOOK_FILE)

    if not os.path.exists(path):
        return _missing_playbook(host, path)

    if is_wallpaper and not wallpaper_path:
        return _result(
            host,
            False,
            error="No se recibió la imagen del tapiz.",
            playbook_path=path,
        )
    if is_wallpaper and not os.path.isfile(wallpaper_path or ""):
        return _result(
            host,
            False,
            error="La imagen temporal del tapiz ya no está disponible.",
            playbook_path=path,
        )

    # ``dry_run`` permite fijar el modo al arrancar el lote: un cambio del
    # interruptor global no debe mezclar hosts simulados y reales dentro de la
    # misma ejecución. Sin el argumento se conserva el comportamiento anterior.
    effective_dry_run = DRY_RUN if dry_run is None else bool(dry_run)
    if effective_dry_run:
        logger.info("DRY RUN: se omite el cambio real en %s", host)
        if is_wallpaper:
            detail = f"tapiz {wallpaper_uri or value}"
        elif is_apt:
            detail = (
                f"actualización apt segura (umbral "
                f"{min_free_gb if min_free_gb is not None else APT_MIN_FREE_GB} GiB)"
            )
        elif is_password:
            detail = f"cambio de contraseña del usuario {value} (oculto)"
        elif is_firewall:
            detail = f"firewall {value} (con recarga de reglas)"
        else:
            detail = f"{action}={value} (modo={time_mode}, ntp={ntp_policy})"
        _emit_line(
            line_callback,
            f"[DRY RUN] Se habría aplicado {detail} en {host}",
        )
        return _result(
            host,
            True,
            output=f"[DRY RUN] Se habría aplicado {detail} en {host}",
            dry_run=True,
            simulated=True,
            # No se ha aplicado ni verificado nada en el host: no se debe
            # presentar como un cambio confirmado.
            changed=False,
            verified=False,
            before_state=None,
            after_state=None,
            warnings="",
            deviation=None,
            playbook_path=path,
        )

    if not password:
        return _result(
            host,
            False,
            error="No se proporcionó ninguna contraseña candidata.",
            playbook_path=path,
        )

    if is_password and not new_password:
        return _result(
            host,
            False,
            error="No se recibió la nueva contraseña del usuario.",
            playbook_path=path,
        )

    if is_wallpaper:
        extra_vars = {
            "accion": "WALLPAPER",
            "wallpaper_src": str(wallpaper_path),
            "wallpaper_dest": _wallpaper_dest_from_uri(wallpaper_uri),
            "wallpaper_uri": wallpaper_uri,
            "target_host": host,
            "force": bool(force),
        }
    elif is_apt:
        extra_vars = {
            "accion": "APT",
            # ``safe`` = apt-get upgrade: no elimina ni instala paquetes.
            "valor": "safe",
            "min_free_gb": float(
                min_free_gb if min_free_gb is not None else APT_MIN_FREE_GB
            ),
            "blocked_os": APT_BLOCKED_OS,
            "target_host": host,
        }
    elif is_password:
        extra_vars = {
            "target_user": value or "ladmin",
            "new_password": new_password,
        }
    elif is_firewall:
        extra_vars = {
            "accion": "FIREWALL",
            "valor": value,
            "target_host": host,
        }
    else:
        extra_vars = {
            "accion": action,
            "valor": value,
            "modo_hora": time_mode,
            "valor_epoch": (
                int(target_epoch)
                if target_epoch is not None
                else _epoch_for(value, time_mode)
            ),
            "ntp_policy": ntp_policy,
            "ntp_servers": list(ntp_servers or []),
            "sync_rtc": bool(sync_rtc),
            "force": bool(force),
            "tolerancia": int(
                tolerance if tolerance is not None else TIME_VERIFY_TOLERANCE
            ),
            "target_host": host,
            "local_fold": "" if local_fold is None else int(local_fold),
            "zona_horaria": time_zone or "",
            "requiere_ntp_off": bool(requiere_ntp_off),
            "ntp_settle": max(0, int(ntp_settle or 0)),
        }
    if backup_dir and not is_wallpaper and not is_apt and connection != "winrm":
        # Solo Linux: el playbook hace fetch de /etc/timezone.bak. En Windows
        # no existe ese archivo (el estado previo queda en la base de datos).
        os.makedirs(backup_dir, exist_ok=True)
        extra_vars["acc_backup_dir"] = backup_dir

    # Contraseñas de ``sudo`` a probar: la que autenticó la conexión y, si es
    # distinta, el resto de candidatas del vault. En Windows no hay ``become``.
    sudo_passwords: list[str] = [password]
    if connection != "winrm":
        for candidate in become_passwords or []:
            if candidate and candidate not in sudo_passwords:
                sudo_passwords.append(candidate)

    process: subprocess.CompletedProcess | None = None
    for attempt, sudo_password in enumerate(sudo_passwords):
        try:
            process = _invoke_playbook(
                host=host,
                user=user,
                password=password,
                playbook_path=path,
                extra_vars=extra_vars,
                timeout=timeout,
                line_callback=line_callback,
                cancel_event=cancel_event,
                private_key=private_key,
                connection=connection,
                become_password=sudo_password,
            )
        except FileNotFoundError:
            return _result(
                host,
                False,
                error="ansible-playbook no encontrado. Verifica la instalación de Ansible.",
                playbook_path=path,
            )
        except JobCancelled:
            return _result(
                host,
                False,
                error="Operación cancelada por el usuario.",
                playbook_path=path,
            )
        except subprocess.TimeoutExpired:
            return _result(
                host,
                False,
                error=(
                    "Timeout al ejecutar el playbook "
                    f"({timeout or PLAYBOOK_TIMEOUT}s)."
                ),
                playbook_path=path,
            )
        except Exception as exc:  # pragma: no cover - salvaguarda
            logger.exception("Error aplicando el playbook en %s", host)
            return _result(host, False, error=str(exc), playbook_path=path)

        if process.returncode == 0 or not _sudo_password_rejected(process):
            break
        pending = len(sudo_passwords) - attempt - 1
        if pending:
            _emit_line(
                line_callback,
                "[ACC] La contraseña de sudo no coincide; se prueba otra "
                f"candidata como contraseña de sudo ({pending} restante(s)).",
            )

    if process is None:  # pragma: no cover - la lista nunca está vacía
        return _result(
            host, False, error="No se ejecutó el playbook.", playbook_path=path
        )

    if is_wallpaper:
        before_state = _decode_state(process.stdout, "TAPIZ_BEFORE")
        after_state = _decode_state(process.stdout, "TAPIZ_STATE")
        changed = _decode_bool_marker(process.stdout, "TAPIZ_CHANGED")
        verified = _decode_bool_marker(process.stdout, "TAPIZ_VERIFIED")
        errors = _decode_text_marker(process.stdout, "TAPIZ_ERRORS")
        warnings = ""
        deviation = None
        attention = False
        attention_kind = ""
        attention_reason = ""
        policy_skipped = False
    elif is_apt:
        before_state = _decode_state(process.stdout, "APT_BEFORE")
        after_state = _decode_state(process.stdout, "APT_STATE")
        changed = _decode_bool_marker(process.stdout, "APT_CHANGED")
        verified = _decode_bool_marker(process.stdout, "APT_VERIFIED")
        policy_skipped = _decode_bool_marker(process.stdout, "APT_SKIP") is True
        errors = ""
        warnings = ""
        deviation = None
        attention = bool((after_state or {}).get("attention"))
        attention_kind = str((after_state or {}).get("attention_kind") or "")
        attention_reason = str((after_state or {}).get("attention_reason") or "")
        if not attention and policy_skipped:
            # Respaldo si el estado final no llegó a incluir la clasificación.
            attention = True
            attention_kind = "migration"
            attention_reason = "La estación requiere atención antes de actualizar."
    elif is_password:
        before_state = _decode_state(process.stdout, "PASSWORD_BEFORE")
        after_state = _decode_state(process.stdout, "PASSWORD_STATE")
        changed = _decode_bool_marker(process.stdout, "PASSWORD_CHANGED")
        verified = _decode_bool_marker(process.stdout, "PASSWORD_VERIFIED")
        errors = ""
        warnings = ""
        deviation = None
        attention = False
        attention_kind = ""
        attention_reason = ""
        policy_skipped = False
    elif is_firewall:
        before_state = _decode_state(process.stdout, "FIREWALL_BEFORE")
        after_state = _decode_state(process.stdout, "FIREWALL_STATE")
        changed = _decode_bool_marker(process.stdout, "FIREWALL_CHANGED")
        verified = _decode_bool_marker(process.stdout, "FIREWALL_VERIFIED")
        errors = _decode_text_marker(process.stdout, "FIREWALL_ERRORS")
        warnings = ""
        deviation = None
        attention = False
        attention_kind = ""
        attention_reason = ""
        policy_skipped = False
    else:
        before_state = _decode_state(process.stdout, "HORA_BEFORE")
        after_state = _decode_state(process.stdout, "HORA_STATE")
        changed = _decode_bool_marker(process.stdout, "HORA_CHANGED")
        verified = _decode_bool_marker(process.stdout, "HORA_VERIFIED")
        errors = _decode_text_marker(process.stdout, "HORA_ERRORS")
        warnings = _decode_text_marker(process.stdout, "HORA_WARNINGS")
        deviation_text = _decode_text_marker(process.stdout, "HORA_DEVIATION")
        deviation = int(deviation_text) if deviation_text.isdigit() else None
        attention = False
        attention_kind = ""
        attention_reason = ""
        policy_skipped = False

    success = process.returncode == 0 and verified is True
    error = ""
    if process.returncode != 0:
        error = _playbook_error(host, path, process)
    elif verified is False:
        error = (
            errors
            or attention_reason
            or ("La verificación posterior no coincide con el objetivo.")
        )
    elif verified is None:
        marker = (
            "TAPIZ_VERIFIED"
            if is_wallpaper
            else (
                "APT_VERIFIED"
                if is_apt
                else (
                    "PASSWORD_VERIFIED"
                    if is_password
                    else ("FIREWALL_VERIFIED" if is_firewall else "HORA_VERIFIED")
                )
            )
        )
        error = "El playbook no devolvió el resultado de verificación " f"{marker}."

    return _result(
        host,
        success,
        output=process.stdout.strip(),
        error=error,
        before_state=before_state,
        after_state=after_state,
        changed=bool(changed),
        verified=verified,
        warnings=warnings,
        deviation=deviation,
        attention=attention,
        attention_kind=attention_kind,
        attention_reason=attention_reason,
        policy_skipped=policy_skipped,
        playbook_path=path,
    )


def run_playbook_simple(
    host: str,
    user: str,
    vault_password: str,
    playbook_path: str | None = None,
) -> dict[str, Any]:
    """Ejecución simplificada (mantenida por compatibilidad)."""
    return run_ansible_playbook(
        host=host,
        user=user,
        action="TZ",
        value="UTC",
        password=vault_password,
        playbook_path=playbook_path,
    )
