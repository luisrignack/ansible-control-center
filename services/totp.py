"""Verificación en dos pasos por tiempo (TOTP, RFC 6238).

Sin dependencias externas de TOTP: se implementa con ``hmac``/``hashlib`` de la
biblioteca estándar. El secreto se guarda cifrado con Fernet y una clave local
``0600`` en ``ACC_DATA_DIR`` (``ACC_TOTP_KEY_FILE``), igual que el pepper de
las contraseñas.

Decisiones:

* 30 segundos por paso, 6 dígitos, HMAC-SHA1: el perfil que entienden todas
  las aplicaciones de autenticación.
* Ventana de ±1 paso por defecto, para tolerar un reloj desviado.
* Nunca se registra el secreto ni el código; los errores son genéricos.
* Cada código se acepta una sola vez: el modelo guarda el último paso usado.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import logging
import os
import secrets
import struct
import time
from pathlib import Path
from urllib.parse import quote

from werkzeug.security import check_password_hash, generate_password_hash

import config

logger = logging.getLogger("acc")

STEP_SECONDS = 30
DIGITS = 6
# Longitud de un código de recuperación sin separadores.
RECOVERY_CODE_LENGTH = 10


def _fernet():
    """Devuelve el cifrador Fernet del secreto TOTP, creando la clave.

    La clave se crea con ``O_EXCL`` para tolerar varios workers arrancando a
    la vez: solo uno escribe y el resto lee el mismo valor.
    """
    from cryptography.fernet import Fernet

    key_file = Path(config.TOTP_KEY_FILE)
    for _ in range(2):
        try:
            data = key_file.read_bytes().strip()
        except OSError:
            data = b""
        if data:
            try:
                return Fernet(data)
            except (ValueError, TypeError) as exc:
                raise RuntimeError(
                    f"La clave TOTP de {key_file} no es válida. Restáurala desde "
                    "una copia de seguridad o elimínala para generar una nueva "
                    "(los secretos guardados dejarían de descifrarse)."
                ) from exc
        key_file.parent.mkdir(parents=True, exist_ok=True)
        new_key = Fernet.generate_key()
        try:
            fd = os.open(key_file, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        except FileExistsError:
            # Otro proceso ganó la carrera; se reintenta la lectura.
            continue
        try:
            with os.fdopen(fd, "wb") as handle:
                handle.write(new_key + b"\n")
        except OSError:
            continue
        return Fernet(new_key)
    data = key_file.read_bytes().strip()
    return Fernet(data)


def encrypt_secret(secret: str) -> str:
    """Cifra el secreto base32 para guardarlo en SQLite."""
    if not secret:
        return ""
    return _fernet().encrypt(secret.encode("utf-8")).decode("utf-8")


def decrypt_secret(token: str) -> str:
    """Descifra el secreto guardado; cadena vacía si el token no es válido."""
    if not token:
        return ""
    from cryptography.fernet import InvalidToken

    try:
        return _fernet().decrypt(token.encode("utf-8")).decode("utf-8")
    except (InvalidToken, ValueError, TypeError, OSError, RuntimeError):
        logger.warning("No se pudo descifrar el secreto TOTP guardado")
        return ""


def generate_secret() -> str:
    """Genera un secreto base32 de 160 bits, sin relleno ``=``."""
    raw = secrets.token_bytes(20)
    return base64.b32encode(raw).decode("ascii").rstrip("=")


def _normalize_secret(secret: str) -> bytes:
    padded = secret.strip().upper()
    padded += "=" * (-len(padded) % 8)
    return base64.b32decode(padded)


def hotp(secret: str, counter: int) -> str:
    """Código HOTP de 6 dígitos para un contador concreto."""
    digest = hmac.new(
        _normalize_secret(secret), struct.pack(">Q", int(counter)), hashlib.sha1
    ).digest()
    offset = digest[-1] & 0x0F
    code = struct.unpack(">I", digest[offset : offset + 4])[0] & 0x7FFFFFFF
    return str(code % (10**DIGITS)).zfill(DIGITS)


def current_step(now: float | None = None) -> int:
    return int((time.time() if now is None else now) // STEP_SECONDS)


def code_at(secret: str, now: float | None = None) -> str:
    """Código válido en este instante (útil para pruebas y soporte)."""
    return hotp(secret, current_step(now))


def normalize_code(raw: str) -> str:
    """Quita espacios y guiones de un código de 6 dígitos."""
    return "".join(ch for ch in (raw or "") if ch.isdigit())


def verify(
    secret: str,
    code: str,
    *,
    at: float | None = None,
    window: int | None = None,
    last_step: int = 0,
) -> tuple[int | None, str]:
    """Valida un código de 6 dígitos.

    Devuelve ``(paso, "")`` si es válido, o ``(None, motivo)``. También
    rechaza un código ya usado (paso anterior o igual al registrado), para que
    no se pueda repetir un código observado.
    """
    if not secret:
        return None, "sin_secreto"
    clean = normalize_code(code)
    if len(clean) != DIGITS:
        return None, "formato"
    if window is None:
        window = config.TOTP_WINDOW
    current = current_step(at)
    for delta in range(-window, window + 1):
        step = current + delta
        if step < 0 or step <= last_step:
            continue
        if hmac.compare_digest(hotp(secret, step), clean):
            return step, ""
    if last_step and last_step >= current - window:
        return None, "reutilizado"
    return None, "invalido"


def provisioning_uri(username: str, secret: str, issuer: str | None = None) -> str:
    """URI ``otpauth://`` que se puede pegar en la app de autenticación."""
    issuer = issuer or config.TOTP_ISSUER
    label = f"{issuer}:{username}"
    return (
        "otpauth://totp/"
        + quote(label, safe="")
        + "?secret="
        + quote(secret, safe="")
        + "&issuer="
        + quote(issuer, safe="")
        + f"&digits={DIGITS}&period={STEP_SECONDS}"
    )


def _format_recovery_code(raw: str) -> str:
    half = RECOVERY_CODE_LENGTH // 2
    return f"{raw[:half]}-{raw[half:]}"


def generate_recovery_codes(count: int | None = None) -> list[str]:
    """Genera códigos de recuperación legibles, en grupos de 5."""
    count = count or config.TOTP_RECOVERY_CODES
    codes = []
    for _ in range(count):
        alphabet = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"
        raw = "".join(secrets.choice(alphabet) for _ in range(RECOVERY_CODE_LENGTH))
        codes.append(_format_recovery_code(raw))
    return codes


def hash_recovery_codes(codes: list[str]) -> str:
    """Serializa los códigos como hashes (nunca en claro) en JSON."""
    return json.dumps(
        [generate_password_hash(_normalize_recovery_code(code)) for code in codes]
    )


def _normalize_recovery_code(code: str) -> str:
    return "".join(ch for ch in (code or "").upper() if ch.isalnum())


def consume_recovery_code(stored_json: str, code: str) -> tuple[str, bool]:
    """Busca y consume un código de recuperación.

    Devuelve ``(json_restante, usado)``. Un código solo se puede usar una vez:
    al coincidir se elimina de la lista.
    """
    try:
        stored = json.loads(stored_json or "[]")
    except (TypeError, ValueError):
        stored = []
    if not isinstance(stored, list) or not stored:
        return stored_json or "[]", False
    candidate = _normalize_recovery_code(code)
    if len(candidate) != RECOVERY_CODE_LENGTH:
        return json.dumps(stored), False
    for index, hashed in enumerate(stored):
        try:
            if check_password_hash(str(hashed), candidate):
                remaining = stored[:index] + stored[index + 1 :]
                return json.dumps(remaining), True
        except (ValueError, TypeError):
            continue
    return json.dumps(stored), False
