"""Hooks de peticion: metricas, CSP, cabeceras de seguridad y contexto."""

from __future__ import annotations

import logging
import secrets
import time

from flask import g, redirect, request, url_for
from flask_login import current_user

from acc import runtime
from acc.runtime import (
    is_dry_run,
    load_totp_setting,
    request_metrics,
)
from config import (
    CSP_ENABLED,
    HSTS_ENABLED,
    HSTS_MAX_AGE,
    IS_PRODUCTION,
    MAX_HOSTS,
    REQUEST_METRICS_ENABLED,
    SECURITY_HEADERS_ENABLED,
    SLOW_REQUEST_MS,
)
from models.batch import (
    HOST_RESULT_LABELS,
    STATUS_LABELS,
)
from models.ops import (
    APPROVAL_PENDING,
    ApprovalRequest,
)
from models.user import User
from services import task_catalog
from services.csrf import (
    csrf_protect,
    generate_csrf_token,
)

logger = logging.getLogger("acc")


from acc.web.registry import RouteRegistry

app = RouteRegistry()


_METRICS_SKIP_ENDPOINTS = {"static", "healthz", "progress_sse"}


def home_url() -> str:
    """Destino de inicio; Tareas cuando el Panel está oculto por configuración."""
    return url_for("tareas" if runtime.UI_HIDE_PANEL else "panel")


@app.before_request
def _metrics_before_request():
    if REQUEST_METRICS_ENABLED:
        g._acc_request_started = time.perf_counter()



# Rutas heredadas que solo existen para no romper enlaces o marcadores
# antiguos. Se marcan con cabecera ``Deprecation`` y se retirarán en la
# próxima versión mayor; la interfaz ya no las genera.
_LEGACY_GET_ENDPOINTS = {
    "history",
    "passwords",
    "audit",
    "metricas",
    "configuracion",
    "modulos",
    "acerca_de",
    "mis_solicitudes",
    "preview_detail",
}


@app.after_request
def _legacy_deprecation_headers(response):
    if (
        request.endpoint in _LEGACY_GET_ENDPOINTS
        and request.method in {"GET", "HEAD"}
    ):
        response.headers.setdefault("Deprecation", "true")
        response.headers.setdefault(
            "X-ACC-Deprecated",
            "Ruta heredada; consulta docs/DEPRECACIONES.md",
        )
    return response


@app.after_request
def _metrics_after_request(response):
    started = getattr(g, "_acc_request_started", None)
    if started is None:
        return response
    endpoint = request.endpoint or "desconocido"
    if endpoint in _METRICS_SKIP_ENDPOINTS:
        return response
    duration_ms = (time.perf_counter() - started) * 1000.0
    request_metrics.record(endpoint, duration_ms, response.status_code)
    if duration_ms >= SLOW_REQUEST_MS:
        logger.warning(
            "Petición lenta: endpoint=%s status=%s duracion_ms=%.1f",
            endpoint,
            response.status_code,
            duration_ms,
        )
    return response


_PENDING_ACCESS_ALLOWED_ENDPOINTS = {
    "acceso_pendiente",
    "logout",
    "static",
    "healthz",
}


@app.before_request
def _security_before_request():
    g.csp_nonce = secrets.token_urlsafe(16)
    response = csrf_protect()
    if response is not None:
        return response
    # Una cuenta LDAPS pendiente de rol solo puede ver la vista de aviso y
    # cerrar sesión; cualquier otra ruta la devuelve a la solicitud pendiente.
    if (
        current_user.is_authenticated
        and getattr(current_user, "access_pending", False)
        and request.endpoint not in _PENDING_ACCESS_ALLOWED_ENDPOINTS
    ):
        return redirect(url_for("acceso_pendiente"))
    return None


@app.context_processor
def _security_context():
    pending_approvals = 0
    if current_user.is_authenticated and current_user.has_role("admin", "operator"):
        try:
            db_path = runtime.get_db_path()
            if current_user.has_role("admin"):
                pending_approvals = len(
                    ApprovalRequest.list_status(
                        APPROVAL_PENDING, limit=50, db_path=db_path
                    )
                )
            else:
                pending_approvals = sum(
                    1
                    for item in ApprovalRequest.list_for_requester(
                        current_user.username, limit=50, db_path=db_path
                    )
                    if item.status == APPROVAL_PENDING
                )
        except Exception:  # noqa: BLE001 - contexto nunca debe romper
            pending_approvals = 0
    palette_tasks = [
        {
            "id": task["id"],
            "name": task["name"],
            "icon": task.get("icon", "bi-lightning-charge"),
        }
        for task in task_catalog.TASK_CATALOG
    ]
    totp_policy_on = False
    totp_setup_pending = False
    is_access_pending = bool(
        current_user.is_authenticated
        and getattr(current_user, "access_pending", False)
    )
    pending_access_users: list[str] = []
    if current_user.is_authenticated:
        try:
            totp_policy_on = load_totp_setting()
            totp_setup_pending = bool(
                totp_policy_on
                and current_user.is_admin
                and not current_user.totp_configured
            )
            if current_user.has_role("admin") and not is_access_pending:
                pending_access_users = [
                    user.username
                    for user in User.list_pending_access(
                        db_path=runtime.get_db_path()
                    )
                ]
        except Exception:  # noqa: BLE001 - el contexto nunca rompe la página
            totp_policy_on = False
            pending_access_users = []
    return {
        "csrf_token": generate_csrf_token,
        "csp_nonce": getattr(g, "csp_nonce", ""),
        "totp_policy_on": totp_policy_on,
        "totp_setup_pending": totp_setup_pending,
        "is_access_pending": is_access_pending,
        "pending_access_users": pending_access_users,
        "pending_access_count": len(pending_access_users),
        "dry_run": is_dry_run(),
        "is_production": IS_PRODUCTION,
        "max_hosts": MAX_HOSTS,
        "status_labels": STATUS_LABELS,
        "host_result_labels": HOST_RESULT_LABELS,
        "ui_config_panel": runtime.UI_CONFIG_PANEL,
        "ui_hide_panel": runtime.UI_HIDE_PANEL,
        "pending_approvals": pending_approvals,
        "palette_tasks": palette_tasks,
        "task_schedulable": task_catalog.task_schedulable,
    }


@app.after_request
def _security_headers(response):
    if not SECURITY_HEADERS_ENABLED:
        return response

    response.headers.setdefault("X-Content-Type-Options", "nosniff")
    response.headers.setdefault("X-Frame-Options", "DENY")
    response.headers.setdefault("Referrer-Policy", "no-referrer")
    response.headers.setdefault(
        "Permissions-Policy", "geolocation=(), microphone=(), camera=()"
    )

    if CSP_ENABLED:
        nonce = getattr(g, "csp_nonce", "")
        response.headers.setdefault(
            "Content-Security-Policy",
            (
                "default-src 'self'; "
                f"script-src 'self' 'nonce-{nonce}'; "
                "style-src 'self'; "
                "font-src 'self'; "
                "img-src 'self' data:; "
                "connect-src 'self'; "
                "object-src 'none'; "
                "base-uri 'self'; "
                "form-action 'self'; "
                "frame-ancestors 'none'"
            ),
        )

    if HSTS_ENABLED:
        response.headers.setdefault(
            "Strict-Transport-Security",
            f"max-age={HSTS_MAX_AGE}; includeSubDomains",
        )

    if response.mimetype == "text/html":
        response.headers.setdefault("Cache-Control", "no-store")

    return response


def register(flask_app) -> None:
    app.apply(flask_app)
