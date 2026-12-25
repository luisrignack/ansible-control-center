# tests/test_desbloqueo_2026_12_14.py
# Desbloqueo manual de cuentas bloqueadas por intentos fallidos.
#
# El bloqueo automático (``LOGIN_LOCKOUT_THRESHOLD`` fallos) deja la cuenta con
# ``locked_until`` en el futuro. Hasta ahora el administrador solo podía
# esperar o cambiar la contraseña de una cuenta local; una cuenta LDAPS quedaba
# fuera hasta que expirase el bloqueo. Ahora /usuarios ofrece «Desbloquear» y el
# admin decide cuándo se levanta el bloqueo.
from __future__ import annotations

import pytest

import app as app_module
import config
from acc import runtime
from models.user import AuthEvent, User
from services.rate_limiter import LIMITER

PASSWORD = "clave-desbloqueo-123"


@pytest.fixture()
def client(tmp_path, monkeypatch):
    db_path = str(tmp_path / "desbloqueo.db")
    monkeypatch.setattr(runtime, "get_db_path", lambda: db_path)
    app_module.init_db()
    User.create_or_update("admin", "admin-password-123", db_path=db_path)
    app_module.app.config.update(TESTING=True)
    LIMITER.reset()
    with app_module.app.test_client() as test_client:
        yield test_client


def _csrf_token(client) -> str:
    with client.session_transaction() as sess:
        token = sess.get("_csrf_token")
    if not token:
        client.get("/login")
        with client.session_transaction() as sess:
            token = sess.get("_csrf_token")
    return token


def _post(client, url, data=None, **kwargs):
    payload = dict(data or {})
    payload.setdefault("csrf_token", _csrf_token(client))
    return client.post(url, data=payload, **kwargs)


def _login(client, username: str, password: str):
    return _post(client, "/login", {"username": username, "password": password})


def _login_admin(client) -> None:
    LIMITER.reset()
    assert _login(client, "admin", "admin-password-123").status_code == 302


def _logout(client) -> None:
    _post(client, "/logout")


def _lock(username: str, db_path: str, attempts: int = 3) -> User:
    user = User.get_by_username(username, db_path=db_path)
    assert user is not None
    for _ in range(attempts):
        user.register_failure(threshold=attempts, lock_minutes=30, db_path=db_path)
    locked = User.get_by_username(username, db_path=db_path)
    assert locked is not None and locked.is_locked
    return locked


def test_admin_desbloquea_y_la_cuenta_puede_entrar(client):
    _login_admin(client)
    _post(
        client,
        "/usuarios/crear",
        {
            "username": "bloqueada",
            "password": PASSWORD,
            "password_confirm": PASSWORD,
            "role": "operator",
            "active": "1",
        },
    )
    db_path = runtime.get_db_path()
    _logout(client)
    LIMITER.reset()

    # Los intentos fallidos configurados dejan la cuenta bloqueada.
    for _ in range(config.LOGIN_LOCKOUT_THRESHOLD):
        LIMITER.reset()
        _login(client, "bloqueada", "incorrecta")
    bloqueada = User.get_by_username("bloqueada", db_path=db_path)
    assert bloqueada is not None and bloqueada.is_locked
    assert bloqueada.failed_attempts == config.LOGIN_LOCKOUT_THRESHOLD
    LIMITER.reset()
    assert _login(client, "bloqueada", PASSWORD).status_code == 200

    # El admin entra y usa el botón de desbloqueo.
    _login_admin(client)
    response = _post(
        client,
        "/usuarios/desbloquear",
        {"username": "bloqueada"},
        follow_redirects=True,
    )
    body = response.get_data(as_text=True)
    assert response.status_code == 200
    assert "desbloqueada" in body

    desbloqueada = User.get_by_username("bloqueada", db_path=db_path)
    assert desbloqueada is not None
    assert not desbloqueada.is_locked
    assert desbloqueada.failed_attempts == 0

    # Y ya puede iniciar sesión con su contraseña correcta.
    _logout(client)
    LIMITER.reset()
    assert _login(client, "bloqueada", PASSWORD).status_code == 302


def test_desbloqueo_queda_en_la_auditoria(client):
    _login_admin(client)
    _post(
        client,
        "/usuarios/crear",
        {
            "username": "auditada",
            "password": PASSWORD,
            "password_confirm": PASSWORD,
            "role": "operator",
            "active": "1",
        },
    )
    db_path = runtime.get_db_path()
    _lock("auditada", db_path)

    _post(client, "/usuarios/desbloquear", {"username": "auditada"})

    events = AuthEvent.recent(limit=50, db_path=db_path)
    unlocked = [e for e in events if e["event"] == "account_unlocked"]
    assert unlocked, "el desbloqueo debe registrarse en la auditoría"
    assert unlocked[0]["username"] == "auditada"
    assert "admin" in (unlocked[0]["detail"] or "")


def test_desbloquear_reinicia_fallos_sin_bloqueo_activo(client):
    _login_admin(client)
    _post(
        client,
        "/usuarios/crear",
        {
            "username": "confallos",
            "password": PASSWORD,
            "password_confirm": PASSWORD,
            "role": "operator",
            "active": "1",
        },
    )
    db_path = runtime.get_db_path()
    user = User.get_by_username("confallos", db_path=db_path)
    assert user is not None
    # Un solo fallo: hay contador pero no bloqueo.
    user.register_failure(threshold=5, lock_minutes=30, db_path=db_path)
    assert not User.get_by_username("confallos", db_path=db_path).is_locked

    _post(client, "/usuarios/desbloquear", {"username": "confallos"})
    assert User.get_by_username("confallos", db_path=db_path).failed_attempts == 0


def test_solo_el_admin_puede_desbloquear(client):
    _login_admin(client)
    _post(
        client,
        "/usuarios/crear",
        {
            "username": "operador",
            "password": PASSWORD,
            "password_confirm": PASSWORD,
            "role": "operator",
            "active": "1",
        },
    )
    _post(
        client,
        "/usuarios/crear",
        {
            "username": "victima",
            "password": PASSWORD,
            "password_confirm": PASSWORD,
            "role": "operator",
            "active": "1",
        },
    )
    db_path = runtime.get_db_path()
    _lock("victima", db_path)
    _logout(client)
    LIMITER.reset()

    assert _login(client, "operador", PASSWORD).status_code == 302
    response = _post(client, "/usuarios/desbloquear", {"username": "victima"})
    assert response.status_code == 403
    assert User.get_by_username("victima", db_path=db_path).is_locked


def test_usuario_inexistente_avisa_sin_romper(client):
    _login_admin(client)
    response = _post(
        client,
        "/usuarios/desbloquear",
        {"username": "fantasma"},
        follow_redirects=True,
    )
    assert response.status_code == 200
    assert "no existe" in response.get_data(as_text=True)


def test_la_tabla_de_usuarios_muestra_el_boton_de_desbloqueo(client):
    _login_admin(client)
    _post(
        client,
        "/usuarios/crear",
        {
            "username": "visible",
            "password": PASSWORD,
            "password_confirm": PASSWORD,
            "role": "operator",
            "active": "1",
        },
    )
    db_path = runtime.get_db_path()
    _lock("visible", db_path, attempts=2)

    body = client.get("/usuarios").get_data(as_text=True)
    assert "bloqueada" in body
    assert "Desbloquear" in body
    assert "/usuarios/desbloquear" in body
