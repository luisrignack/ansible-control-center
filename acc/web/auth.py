"""Rutas y utilidades de autenticacion."""

from __future__ import annotations

import logging
import sqlite3
import time

from flask import flash, jsonify, redirect, render_template, request, session, url_for
from flask_login import current_user, login_required, login_user, logout_user

import config
from acc import runtime
from acc.extensions import login_manager
from acc.runtime import (
    load_ldap_access_setting,
    load_totp_setting,
)
from acc.security import (
    _check_rate_limit,
    _client_ip,
    _is_safe_redirect,
    _rate_limited_response,
)
from acc.web.hooks import home_url
from config import (
    LOGIN_LOCKOUT_MINUTES,
    LOGIN_LOCKOUT_THRESHOLD,
    LOGIN_RATE_LIMIT,
    LOGIN_RATE_WINDOW,
    TOTP_PENDING_MINUTES,
)
from models.db import get_connection
from models.user import (
    AuthEvent,
    User,
)
from services import ldap_auth, totp
from services.csrf import rotate_csrf_token
from services.rate_limiter import LIMITER

logger = logging.getLogger("acc")

# Mensaje único para cualquier fallo de autenticación (credenciales
# incorrectas, cuenta inexistente, desactivada o bloqueada). El motivo real
# queda en la auditoría y en el log, nunca en la respuesta al usuario.
LOGIN_ERROR_MESSAGE = (
    "No se pudo iniciar sesión. Verifica tu usuario y contraseña e inténtalo de nuevo."
)

# Claves de sesión del flujo TOTP:
#   * ``totp_pending``: la contraseña ya se validó y falta el código.
#   * ``totp_setup_secret``: secreto de un alta empezada en /cuenta.
TOTP_PENDING_KEY = "totp_pending"
TOTP_SETUP_KEY = "totp_setup_secret"


from acc.web.registry import RouteRegistry

app = RouteRegistry()


@login_manager.user_loader
def load_user(user_id: str):
    # ``User.get_id`` devuelve "id:versión": si la contraseña cambió, la
    # versión del identificador deja de coincidir y la sesión (o la cookie
    # «remember») queda invalidada.
    raw_id, _, raw_version = str(user_id).partition(":")
    try:
        user = User.get_by_id(int(raw_id), db_path=runtime.get_db_path())
    except (TypeError, ValueError):
        return None
    # Una cuenta desactivada pierde el acceso de inmediato, aunque conserve la
    # cookie de sesión o la cookie "remember" de Flask-Login.
    if user is None or not user.is_active:
        return None
    if str(user.session_version) != raw_version:
        return None
    return user


@app.route("/healthz")
def healthz():
    """Comprobación de salud para Docker/balanceadores (sin autenticación).

    Solo confirma que el proceso responde y que SQLite es accesible; no expone
    configuración ni datos.
    """
    try:
        with get_connection(runtime.get_db_path()) as conn:
            conn.execute("SELECT 1").fetchone()
    except (sqlite3.Error, OSError):
        logger.exception("Healthcheck: base de datos no disponible")
        response = jsonify({"status": "error", "database": "unavailable"})
        response.status_code = 503
    else:
        response = jsonify({"status": "ok", "database": "ok"})
    response.headers["Cache-Control"] = "no-store"
    return response


def _finish_session_login(
    user: User,
    client_ip: str,
    event: str,
    detail: str,
    remember: bool | None = None,
    next_url: str | None = None,
):
    """Completa el flujo común tras validar credenciales (local o LDAPS)."""
    if remember is None:
        remember = bool(request.form.get("remember"))
    if next_url is None:
        next_url = request.args.get("next") or request.form.get("next")
    user.register_success(db_path=runtime.get_db_path())
    AuthEvent.record(
        user.username,
        client_ip,
        event,
        detail,
        db_path=runtime.get_db_path(),
    )
    LIMITER.reset(f"login:{client_ip}")
    # Evita fijación de sesión: se descarta cualquier estado previo antes de
    # emitir la cookie autenticada.
    session.clear()
    rotate_csrf_token()
    session.permanent = True
    login_user(user, remember=remember)
    # Una cuenta LDAPS nueva no entra al sistema hasta que un administrador
    # le asigne un rol: siempre aterriza en la vista de solicitud pendiente.
    if getattr(user, "access_pending", False):
        return redirect(url_for("acceso_pendiente"))
    return redirect(
        next_url if next_url and _is_safe_redirect(next_url) else home_url()
    )


def _totp_required(user: User) -> bool:
    """Indica si este inicio de sesión debe pedir el segundo factor."""
    if not load_totp_setting():
        return False
    if config.TOTP_REQUIRE_ADMIN and not user.is_admin:
        return False
    return user.totp_configured


def _start_totp_challenge(user: User, client_ip: str, event: str, detail: str):
    """Guarda el primer paso validado y pide el código TOTP.

    La contraseña ya se comprobó, pero la sesión todavía no se emite. El
    estado pendiente vive en la cookie de sesión firmada y caduca en
    ``ACC_TOTP_PENDING_MINUTES``.
    """
    session.clear()
    session[TOTP_PENDING_KEY] = {
        "user_id": user.id,
        "username": user.username,
        "remember": bool(request.form.get("remember")),
        "next": request.args.get("next") or request.form.get("next") or "",
        "expires": time.time() + TOTP_PENDING_MINUTES * 60,
        "event": event,
        "detail": detail,
    }
    rotate_csrf_token()
    logger.info("Segundo factor solicitado para usuario=%r", user.username)
    return redirect(url_for("login_totp"))


def _register_login_failure(
    user: User | None, username: str, client_ip: str, detail: str = ""
) -> None:
    """Registra un intento fallido (bloqueo, evento y flash).

    Una cuenta desactivada no acumula intentos fallidos: ya está fuera de
    servicio y bloquearla solo añadiría ruido a la auditoría (y un mensaje
    engañoso al usuario). El intento sí queda registrado como evento.
    """
    locked = False
    disabled = user is not None and not user.is_active
    if user is not None and not disabled:
        try:
            locked = user.register_failure(
                LOGIN_LOCKOUT_THRESHOLD,
                LOGIN_LOCKOUT_MINUTES,
                db_path=runtime.get_db_path(),
            )
        except Exception:  # pragma: no cover - no tumbar el login
            logger.exception("No se pudo registrar el fallo de login")
    AuthEvent.record(
        username,
        client_ip,
        (
            "login_disabled"
            if disabled
            else ("account_locked" if locked else "login_failure")
        ),
        (
            "Intento de acceso con una cuenta desactivada"
            if disabled
            else ("Cuenta bloqueada por intentos fallidos" if locked else detail)
        )
        or "Credenciales incorrectas",
        db_path=runtime.get_db_path(),
    )
    logger.warning("Intento de login fallido para usuario=%r", username)
    # El bloqueo recién activado tampoco se anuncia en la interfaz: un mensaje
    # distinto permitiría confirmar qué nombres de usuario existen (L1).
    flash(LOGIN_ERROR_MESSAGE, "danger")


def _try_ldap_login(
    username: str, password: str, user: User | None, client_ip: str
) -> None:
    """Intenta el login corporativo LDAPS para el usuario tipeado.

    Solo se llama cuando la cuenta local no valida contraseñas (o no
    existe) y LDAPS está habilitado. Devuelve la respuesta de la sesión
    creada o ``None``.
    """
    # Una cuenta local preexistente con ese nombre nunca se autentica vía
    # LDAP: evita que un uid del directorio tome un rol local (p. ej. admin).
    # El mensaje al usuario es genérico (no revela qué nombres son cuentas
    # locales); el detalle queda en el evento de auditoría y el log.
    if user is not None and user.auth_source == "local":
        AuthEvent.record(
            username,
            client_ip,
            "login_rejected_local_account",
            "El nombre corresponde a una cuenta local; se negó el login LDAP",
            db_path=runtime.get_db_path(),
        )
        logger.info("Login LDAP rechazado: %r es una cuenta local", username)
        flash(LOGIN_ERROR_MESSAGE, "danger")
        return

    if user is not None and not user.is_active:
        AuthEvent.record(
            username,
            client_ip,
            "login_disabled",
            "Cuenta LDAP desactivada por el admin",
            db_path=runtime.get_db_path(),
        )
        logger.warning("Login LDAP rechazado para usuario desactivado %r", username)
        flash(LOGIN_ERROR_MESSAGE, "danger")
        return

    try:
        ldap_user = ldap_auth.authenticate(username, password)
    except ldap_auth.LdapError as exc:
        logger.error("LDAPS no disponible para %s: %s", username, exc)
        AuthEvent.record(
            username,
            client_ip,
            "ldap_unreachable",
            str(exc),
            db_path=runtime.get_db_path(),
        )
        flash(
            "Servidor LDAP no disponible. Inténtalo más tarde o pregunta "
            "al administrador.",
            "danger",
        )
        return

    if ldap_user is None:
        _register_login_failure(
            user, username, client_ip, "Credenciales LDAPS incorrectas"
        )
        return

    first_login = False
    if user is None:
        # Cuenta sombra corporativa: sin contraseña local, rol base y el
        # admin local decide el rol definitivo en /usuarios.
        try:
            user = User.create_or_update(
                username,
                "",
                db_path=runtime.get_db_path(),
                role=config.LDAP_DEFAULT_ROLE,
                auth_source="ldaps",
                access_pending=True,
            )
        except ValueError:
            # Carrera con la creación local: el upsert se negó a
            # sobrescribir una cuenta local que apareció entre la consulta
            # y el INSERT. Mensaje genérico; sin sesión.
            AuthEvent.record(
                username,
                client_ip,
                "login_rejected_local_account",
                "Conflicto de origen al crear la sombra LDAPS: la cuenta ya "
                "es local",
                db_path=runtime.get_db_path(),
            )
            logger.warning(
                "Login LDAP rechazado por conflicto de origen para %r",
                username,
            )
            flash(LOGIN_ERROR_MESSAGE, "danger")
            return
        first_login = True
        AuthEvent.record(
            username,
            client_ip,
            "ldap_first_login",
            f"Cuenta LDAPS creada con rol provisional '{user.role}'; "
            "acceso pendiente de que un administrador asigne un rol",
            db_path=runtime.get_db_path(),
        )
    event = "ldap_first_login" if first_login else "login_success"
    detail = f"Autenticación LDAPS ({user.role})"
    if _totp_required(user):
        return _start_totp_challenge(user, client_ip, event, detail)
    return _finish_session_login(user, client_ip, event, detail)


@app.route("/login", methods=["GET", "POST"])
def login():
    if current_user.is_authenticated:
        return redirect(home_url())

    if request.method == "POST":
        client_ip = _client_ip()
        retry_after = _check_rate_limit(
            f"login:{client_ip}", LOGIN_RATE_LIMIT, LOGIN_RATE_WINDOW
        )
        if retry_after is not None:
            logger.warning(
                "Login bloqueado por rate limit para IP %s (%ss)",
                client_ip,
                retry_after,
            )
            return _rate_limited_response(
                retry_after,
                "Demasiados intentos de inicio de sesión. Espera antes de reintentar.",
            )

        username = request.form.get("username", "").strip()
        password = request.form.get("password", "")
        user = User.get_by_username(username, db_path=runtime.get_db_path())

        if user is not None and user.is_locked:
            AuthEvent.record(
                username,
                client_ip,
                "login_locked",
                "Intento con cuenta bloqueada",
                db_path=runtime.get_db_path(),
            )
            logger.warning(
                "Login bloqueado para usuario=%r (cuenta bloqueada)", username
            )
            # Mismo mensaje genérico que el resto de fallos: el estado de
            # bloqueo solo queda en auditoría y en el log (L1).
            flash(LOGIN_ERROR_MESSAGE, "danger")
        elif user is not None and user.is_active and user.check_password(password):
            # Ruta local: el admin (y cualquier cuenta creada aquí) primero.
            if _totp_required(user):
                return _start_totp_challenge(
                    user, client_ip, "login_success", "Inicio de sesión correcto"
                )
            return _finish_session_login(
                user, client_ip, "login_success", "Inicio de sesión correcto"
            )
        elif (
            username
            and password
            and load_ldap_access_setting()
            and ldap_auth.ldap_configured()
        ):
            # Ruta corporativa: la credencial se valida en el directorio.
            # Para nombres ya tomados por cuentas locales el helper no
            # consulta el directorio y explica la política al usuario.
            ldap_response = _try_ldap_login(username, password, user, client_ip)
            if ldap_response is not None:
                return ldap_response
        else:
            _register_login_failure(user, username, client_ip)

    no_admin = User.count(db_path=runtime.get_db_path()) == 0
    return render_template("auth/login.html", no_admin=no_admin)


@app.route("/login/totp", methods=["GET", "POST"])
def login_totp():
    """Segundo paso del inicio de sesión: código TOTP o de recuperación."""
    pending = session.get(TOTP_PENDING_KEY)
    if not isinstance(pending, dict):
        flash(
            "La verificación en dos pasos no está pendiente. Inicia sesión.", "warning"
        )
        return redirect(url_for("login"))
    if time.time() > float(pending.get("expires") or 0):
        session.pop(TOTP_PENDING_KEY, None)
        flash("La verificación en dos pasos caducó. Inicia sesión de nuevo.", "warning")
        return redirect(url_for("login"))

    try:
        user = User.get_by_id(
            int(pending.get("user_id") or 0), db_path=runtime.get_db_path()
        )
    except (TypeError, ValueError):
        user = None
    if user is None or not user.is_active:
        session.pop(TOTP_PENDING_KEY, None)
        flash(LOGIN_ERROR_MESSAGE, "danger")
        return redirect(url_for("login"))

    # Si el interruptor se apagó o el alta desapareció, no se bloquea el acceso
    # con una contraseña ya validada.
    if not _totp_required(user):
        session.pop(TOTP_PENDING_KEY, None)
        return _finish_session_login(
            user,
            _client_ip(),
            str(pending.get("event") or "login_success"),
            str(pending.get("detail") or "Inicio de sesión correcto"),
            remember=bool(pending.get("remember")),
            next_url=str(pending.get("next") or "") or None,
        )

    if request.method == "POST":
        client_ip = _client_ip()
        retry_after = _check_rate_limit(
            f"totp:{client_ip}", LOGIN_RATE_LIMIT, LOGIN_RATE_WINDOW
        )
        if retry_after is not None:
            return _rate_limited_response(
                retry_after,
                "Demasiados intentos de código. Espera antes de reintentar.",
            )

        raw = request.form.get("code", "")
        step: int | None = None
        used_recovery = False
        if len(totp.normalize_code(raw)) != totp.DIGITS:
            used_recovery = User.use_recovery_code(
                user.username, raw, db_path=runtime.get_db_path()
            )
        if not used_recovery:
            step, _reason = totp.verify(
                user.totp_plain_secret(), raw, last_step=user.totp_last_step
            )

        if used_recovery or step is not None:
            if step is not None:
                User.record_totp_step(
                    user.username, step, db_path=runtime.get_db_path()
                )
            session.pop(TOTP_PENDING_KEY, None)
            AuthEvent.record(
                user.username,
                client_ip,
                "totp_success",
                (
                    "Segundo factor superado con código de recuperación"
                    if used_recovery
                    else "Segundo factor superado"
                ),
                db_path=runtime.get_db_path(),
            )
            return _finish_session_login(
                user,
                client_ip,
                str(pending.get("event") or "login_success"),
                str(pending.get("detail") or "Inicio de sesión correcto"),
                remember=bool(pending.get("remember")),
                next_url=str(pending.get("next") or "") or None,
            )

        locked = False
        try:
            locked = user.register_failure(
                LOGIN_LOCKOUT_THRESHOLD,
                LOGIN_LOCKOUT_MINUTES,
                db_path=runtime.get_db_path(),
            )
        except Exception:  # pragma: no cover - no tumbar el login
            logger.exception("No se pudo registrar el fallo del segundo factor")
        AuthEvent.record(
            user.username,
            client_ip,
            "totp_failure",
            "Código de segundo factor incorrecto"
            + (" (cuenta bloqueada)" if locked else ""),
            db_path=runtime.get_db_path(),
        )
        logger.warning("Código TOTP incorrecto para usuario=%r", user.username)
        if locked:
            session.pop(TOTP_PENDING_KEY, None)
            flash(LOGIN_ERROR_MESSAGE, "danger")
            return redirect(url_for("login"))
        flash(
            "Código incorrecto. Revisa la app de autenticación e inténtalo de nuevo.",
            "danger",
        )

    return render_template("auth/login_totp.html", username=user.username)


@app.route("/acceso-pendiente")
@login_required
def acceso_pendiente():
    """Aviso para cuentas LDAPS nuevas a la espera de que un admin les asigne rol."""
    if not getattr(current_user, "access_pending", False):
        return redirect(home_url())
    return render_template("acceso_pendiente.html")


@app.route("/logout", methods=["POST"])
@login_required
def logout():
    logout_user()
    flash("Sesión cerrada.", "info")
    return redirect(url_for("login"))


@app.route("/cuenta")
@login_required
def cuenta():
    """Cuenta del usuario y preferencias locales (tema)."""
    role_labels = {
        "admin": "Administrador",
        "operator": "Operador",
    }
    setup_secret = ""
    if request.args.get("totp") == "alta":
        candidate = session.get(TOTP_SETUP_KEY)
        if isinstance(candidate, str) and candidate:
            setup_secret = candidate
    return render_template(
        "cuenta.html",
        role_label=role_labels.get(current_user.role, current_user.role),
        auth_source_label=(
            "LDAPS" if current_user.auth_source == "ldaps" else "Cuenta local"
        ),
        totp_policy_on=load_totp_setting(),
        totp_required=_totp_required(current_user),
        totp_setup_secret=setup_secret,
        totp_setup_uri=(
            totp.provisioning_uri(current_user.username, setup_secret)
            if setup_secret
            else ""
        ),
    )


@app.route("/cuenta/totp/iniciar", methods=["POST"])
@login_required
def cuenta_totp_iniciar():
    """Empieza el alta del segundo factor y muestra el secreto."""
    if current_user.auth_source != "local":
        flash(
            "Las cuentas LDAPS cambian su contraseña en el directorio; el "
            "segundo factor se activa en una cuenta local.",
            "warning",
        )
        return redirect(url_for("cuenta"))
    if current_user.totp_configured:
        flash("La verificación en dos pasos ya está activa.", "info")
        return redirect(url_for("cuenta"))
    session[TOTP_SETUP_KEY] = totp.generate_secret()
    return redirect(url_for("cuenta", totp="alta"))


@app.route("/cuenta/totp/activar", methods=["POST"])
@login_required
def cuenta_totp_activar():
    """Confirma el alta con un código válido y muestra los códigos de rescate."""
    secret = session.get(TOTP_SETUP_KEY)
    if not isinstance(secret, str) or not secret:
        flash("No hay un alta en curso. Empieza el proceso de nuevo.", "danger")
        return redirect(url_for("cuenta"))

    step, _reason = totp.verify(secret, request.form.get("code", ""), last_step=0)
    if step is None:
        AuthEvent.record(
            current_user.username,
            _client_ip(),
            "totp_setup_failed",
            "Código de confirmación del alta incorrecto",
            db_path=runtime.get_db_path(),
        )
        flash(
            "El código no es válido. Comprueba la hora del equipo y vuelve a "
            "intentarlo.",
            "danger",
        )
        return redirect(url_for("cuenta", totp="alta"))

    codes = totp.generate_recovery_codes()
    db_path = runtime.get_db_path()
    User.set_totp_secret(current_user.username, secret, db_path=db_path)
    User.enable_totp(
        current_user.username, totp.hash_recovery_codes(codes), db_path=db_path
    )
    # El código de confirmación no se marca como usado: el usuario suele
    # entrar justo después y, si no, tendría que esperar al siguiente paso.
    session.pop(TOTP_SETUP_KEY, None)
    AuthEvent.record(
        current_user.username,
        _client_ip(),
        "totp_enabled",
        "El usuario activó la verificación en dos pasos",
        db_path=db_path,
    )
    return render_template("cuenta_totp_codigos.html", recovery_codes=codes)


@app.route("/cuenta/totp/desactivar", methods=["POST"])
@login_required
def cuenta_totp_desactivar():
    """Desactiva el segundo factor; exige un código vigente de la cuenta."""
    if not current_user.totp_configured:
        flash("La verificación en dos pasos no está activa.", "info")
        return redirect(url_for("cuenta"))

    raw = request.form.get("code", "")
    step: int | None = None
    if len(totp.normalize_code(raw)) == totp.DIGITS:
        step, _reason = totp.verify(current_user.totp_plain_secret(), raw, last_step=0)
    valid = step is not None or User.use_recovery_code(
        current_user.username, raw, db_path=runtime.get_db_path()
    )
    if not valid:
        AuthEvent.record(
            current_user.username,
            _client_ip(),
            "totp_disable_failed",
            "Intento de desactivar el segundo factor con un código incorrecto",
            db_path=runtime.get_db_path(),
        )
        flash("Código incorrecto. No se ha desactivado.", "danger")
        return redirect(url_for("cuenta"))

    User.disable_totp(
        current_user.username, bump_session=True, db_path=runtime.get_db_path()
    )
    AuthEvent.record(
        current_user.username,
        _client_ip(),
        "totp_disabled",
        "El usuario desactivó la verificación en dos pasos",
        db_path=runtime.get_db_path(),
    )
    # ``disable_totp`` incrementa ``session_version``: la sesión actual y las
    # demás quedan invalidadas. Se pide iniciar sesión de nuevo.
    session.clear()
    flash(
        "Verificación en dos pasos desactivada. Inicia sesión de nuevo.",
        "info",
    )
    return redirect(url_for("login"))


def register(flask_app) -> None:
    app.apply(flask_app)
