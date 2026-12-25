"""Motivos estructurados de los resultados por estación.

El historial guarda, además del texto técnico del error, un código estable
(``reason_code``) y un detalle legible (``reason_detail``). Así las
estadísticas, los filtros y el informe PDF no dependen de interpretar texto
libre con expresiones regulares y pueden distinguir con honestidad un host
apagado de unas credenciales rechazadas o de una verificación fallida.
"""

from __future__ import annotations

from typing import Any

# Códigos de motivo. Son parte del contrato de la API/exportaciones: no se
# renombran para no romper consultas históricas; se añaden nuevos si hace falta.
REASON_LABELS: dict[str, str] = {
    # Resultados correctos (el detalle de auditoría distingue si hubo cambio).
    "ok_unchanged": "Ya cumplía; sin cambios",
    "ok_changed": "Modificado en esta ejecución",
    "ok_unknown": "Correcto (sin detalle de cambio)",
    "ok_simulated": "Simulación sin cambios aplicados",
    "inspection_ok": "Inspección correcta",
    # Requieren atención (política de actualización o revisión manual).
    "attention_apt_migration": "Requiere migración de distribución",
    "attention_apt_space": "Espacio insuficiente para actualizar",
    "attention_apt_policy": "Requiere atención antes de actualizar",
    # Red y servicio.
    "unreachable_no_response": (
        "Sin respuesta (posiblemente apagada, desconectada o sin ruta de red)"
    ),
    "icmp_ok_ssh_refused": "Responde a ping, pero SSH rechaza o filtra la conexión",
    "icmp_ok_winrm_refused": "Responde a ping, pero WinRM rechaza o filtra la conexión",
    "ssh_refused": "SSH rechaza o filtra la conexión",
    "winrm_refused": "WinRM rechaza o filtra la conexión",
    "connection_error": "Error de conexión con la estación",
    "timeout": "Tiempo de espera agotado",
    # Autenticación.
    "authentication_failed": "Credenciales rechazadas por SSH o WinRM",
    "sudo_failed": "Contraseña de sudo rechazada o insuficiente",
    "no_credentials": "No hay credenciales candidatas",
    # Ejecución del playbook.
    "verification_failed": "Verificación final fallida",
    "playbook_failed": "El playbook falló en la estación",
    "ansible_missing": "Ansible no encontrado en el servidor",
    # Omisiones controladas.
    "host_locked_by_other_batch": "Host ocupado por otro lote en curso",
    "cancelled_by_user": "Cancelado por el usuario",
    "batch_time_budget_exhausted": "Presupuesto de tiempo del lote agotado",
    "skipped": "Omitida en esta corrida",
    # Respaldo.
    "unknown": "Motivo desconocido",
}

# Agrupación para filtros/tarjetas de motivos.
REASON_GROUPS: dict[str, tuple[str, tuple[str, ...]]] = {
    "connection": (
        "Sin respuesta / sin ruta",
        ("unreachable_no_response", "connection_error", "timeout"),
    ),
    "service_refused": (
        "SSH / WinRM rechazado",
        (
            "icmp_ok_ssh_refused",
            "icmp_ok_winrm_refused",
            "ssh_refused",
            "winrm_refused",
        ),
    ),
    "credentials": (
        "Credenciales rechazadas",
        ("authentication_failed", "sudo_failed", "no_credentials"),
    ),
    "verification": (
        "Verificación fallida",
        ("verification_failed", "playbook_failed", "ansible_missing"),
    ),
    "attention": (
        "Migración / espacio",
        (
            "attention_apt_migration",
            "attention_apt_space",
            "attention_apt_policy",
        ),
    ),
    "skipped": (
        "Bloqueo / cancelación / límite",
        (
            "host_locked_by_other_batch",
            "cancelled_by_user",
            "batch_time_budget_exhausted",
            "skipped",
        ),
    ),
}

# Códigos que representan un resultado correcto.
SUCCESS_REASONS = {"ok_unchanged", "ok_changed", "ok_unknown", "ok_simulated"}
ATTENTION_REASONS = {
    "attention_apt_migration",
    "attention_apt_space",
    "attention_apt_policy",
}
SKIPPED_REASONS = {
    "host_locked_by_other_batch",
    "cancelled_by_user",
    "batch_time_budget_exhausted",
    "skipped",
}

SUDO_MARKERS = (
    "incorrect sudo password",
    "missing sudo password",
    "sudo: a password is required",
    "permission denied, please try again",
)

AUTH_MARKERS = (
    "authentication failed",
    "authentication failure",
    "invalid password",
    "incorrect password",
    "password incorrect",
    "access denied",
    "login failed",
    "permission denied",
    "too many authentication failures",
    "credentials were rejected",
    "no se proporcionó contraseña",
    "no se proporcionó ninguna contraseña",
    "no se proporcionó contraseña ni clave",
)

VERIFICATION_MARKERS = (
    "verificación",
    "verificacion",
    "verification",
    "no coincide con el objetivo",
    "no devolvió el resultado de verificación",
    "verification_failed",
    "hora_errors",
    "zona final",
)

UNREACHABLE_MARKERS = (
    "connection timed out",
    "timed out",
    "timeout",
    "no route to host",
    "network is unreachable",
    "host unreachable",
    "failed to connect",
    "unreachable",
    "connection reset",
    "temporarily unavailable",
    "connection refused",
    "could not resolve",
    "name or service not known",
)

ANSIBLE_MISSING_MARKERS = (
    "ansible-playbook no encontrado",
    "comando ansible no encontrado",
)


def reason_label(code: str, fallback: str = "") -> str:
    """Etiqueta legible de un código; usa ``fallback`` si no se conoce."""
    if not code:
        return fallback or ""
    label = REASON_LABELS.get(code)
    if label:
        return label
    return fallback or code


def reason_group(code: str) -> str:
    """Grupo del código de motivo (o cadena vacía si no está agrupado)."""
    for key, (_label, codes) in REASON_GROUPS.items():
        if code in codes:
            return key
    return ""


def is_failure_reason(code: str) -> bool:
    """True si el código corresponde a una incidencia (no a un éxito)."""
    return bool(code) and code not in SUCCESS_REASONS and code != "inspection_ok"


def _short_detail(text: str, limit: int = 220) -> str:
    """Primera línea técnica útil, sin avisos de Ansible ni exceso de texto."""
    meaningful = [
        line.strip()
        for line in (text or "").splitlines()
        if line.strip()
        and not line.strip().startswith(("[WARNING]", "[DEPRECATION WARNING]"))
        and "deprecation" not in line.lower()
    ]
    detail = meaningful[0] if meaningful else (text or "").strip()
    if len(detail) > limit:
        detail = detail[: limit - 1].rstrip() + "…"
    return detail


def _contains(text: str, markers: tuple[str, ...]) -> bool:
    return any(marker in text for marker in markers)


def classify_connection_probe(
    probe: dict[str, Any] | None,
    error: str = "",
    connection: str = "ssh",
) -> str:
    """Clasifica un fallo de acceso usando la sonda TCP/ICMP y el error.

    Distingue:
    - ``unreachable_no_response``: no responde ni por TCP ni a ping.
    - ``icmp_ok_*_refused``: responde a ping pero el servicio rechaza/filtra.
    - ``ssh_refused``/``winrm_refused``: puerto rechazado sin ping concluyente.
    - ``authentication_failed``/``sudo_failed`` si el texto lo delata.
    """
    text = (error or "").lower()
    if _contains(text, SUDO_MARKERS):
        return "sudo_failed"
    if _contains(text, AUTH_MARKERS):
        return "authentication_failed"

    probe = probe if isinstance(probe, dict) else {}
    tcp_state = str(probe.get("tcp_state") or "")
    icmp_ok = probe.get("icmp_ok")
    service = "winrm" if (connection or "").lower() == "winrm" else "ssh"
    refused_code = (
        f"icmp_ok_{service}_refused" if icmp_ok is True else f"{service}_refused"
    )

    if tcp_state == "refused":
        return refused_code
    if tcp_state in {"timeout", "unreachable", "error"}:
        if icmp_ok is True:
            return f"icmp_ok_{service}_refused"
        return "unreachable_no_response"
    if tcp_state == "open":
        # El puerto abre: el fallo no es de red, probablemente de protocolo o
        # autenticación no reconocida en el texto.
        if _contains(text, UNREACHABLE_MARKERS):
            return f"icmp_ok_{service}_refused"
        return "connection_error"
    # Sin sonda disponible: se decide por el texto del error.
    return classify_failure_helper(error, connection=connection)


def classify_failure_helper(
    error: str,
    *,
    connection: str = "ssh",
) -> str:
    """Clasifica el texto de un error de conexión/playbook sin sonda."""
    text = (error or "").lower()
    if _contains(text, ANSIBLE_MISSING_MARKERS):
        return "ansible_missing"
    if _contains(text, SUDO_MARKERS):
        return "sudo_failed"
    if _contains(text, AUTH_MARKERS):
        return "authentication_failed"
    if _contains(text, VERIFICATION_MARKERS):
        return "verification_failed"
    service = "winrm" if (connection or "").lower() == "winrm" else "ssh"
    if "connection refused" in text:
        return f"{service}_refused"
    if _contains(text, UNREACHABLE_MARKERS):
        if "timeout" in text or "timed out" in text or "unreachable" in text:
            return "unreachable_no_response"
        return "connection_error"
    if "playbook" in text:
        return "playbook_failed"
    return "unknown"


def classify_reason(
    error: str,
    result: str,
    *,
    changed: bool | None = None,
    attention_kind: str = "",
    simulated: bool = False,
    connection: str = "ssh",
    probe: dict[str, Any] | None = None,
    forced_code: str = "",
) -> tuple[str, str]:
    """Devuelve ``(reason_code, reason_detail)`` para un resultado por host.

    ``changed`` solo aplica a resultados correctos: ``True`` indica que el
    playbook modificó la estación y ``False`` que ya cumplía. ``None`` se
    conserva para filas históricas sin ese dato.
    """
    if forced_code:
        return forced_code, reason_label(forced_code, _short_detail(error))

    normalized = (result or "").strip().lower()
    detail_text = (error or "").strip()

    if normalized == "success":
        if simulated:
            return "ok_simulated", reason_label("ok_simulated")
        if changed is True:
            return "ok_changed", reason_label("ok_changed")
        if changed is False:
            return "ok_unchanged", reason_label("ok_unchanged")
        return "ok_unknown", reason_label("ok_unknown")

    if normalized == "preview":
        if detail_text:
            code = classify_failure_helper(detail_text, connection=connection)
            return code, reason_label(code, _short_detail(detail_text))
        return "inspection_ok", reason_label("inspection_ok")

    if normalized == "attention":
        kind = (attention_kind or "").strip().lower()
        if kind == "migration":
            code = "attention_apt_migration"
        elif kind == "space":
            code = "attention_apt_space"
        else:
            code = "attention_apt_policy"
        detail = _short_detail(detail_text) or reason_label(code)
        return code, detail

    if normalized == "skipped":
        low = detail_text.lower()
        if "cancelad" in low:
            code = "cancelled_by_user"
        elif "presupuesto" in low or "time budget" in low:
            code = "batch_time_budget_exhausted"
        elif (
            "otra operación" in low
            or "otra operacion" in low
            or "ocupado" in low
            or "bloque" in low
        ):
            code = "host_locked_by_other_batch"
        else:
            code = "skipped"
        return code, reason_label(code, _short_detail(detail_text))

    # Fallos y errores: primero la sonda de red, luego el texto técnico.
    if probe:
        code = classify_connection_probe(probe, detail_text, connection)
    else:
        code = classify_failure_helper(detail_text, connection=connection)
    detail = reason_label(code, _short_detail(detail_text))
    if code == "unknown" and detail_text:
        detail = _short_detail(detail_text)
    return code, detail


def classify_legacy_host(
    result: str,
    error: str,
    after_state: Any = None,
) -> tuple[str, str]:
    """Clasifica una fila histórica anterior a la migración v24.

    No hay ``changed`` fiable para los éxitos antiguos, así que se usa
    ``ok_unknown`` (no se inventa si hubo cambio). Para ``attention`` se lee
    ``attention_kind`` del estado posterior cuando está disponible.
    """
    attention_kind = ""
    if isinstance(after_state, dict):
        attention_kind = str(after_state.get("attention_kind") or "")
    return classify_reason(
        error,
        result,
        changed=None,
        attention_kind=attention_kind,
    )
