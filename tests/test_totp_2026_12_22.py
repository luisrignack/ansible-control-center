# tests/test_totp_2026_12_22.py
# Verificación en dos pasos (TOTP) configurable por el administrador.
#
# Cubre: interruptor global en /usuarios, alta en /cuenta, segundo paso del
# login, códigos de recuperación de un solo uso, replay de un código y el
# comando de emergencia ``totp-disable``.
from __future__ import annotations

import json
import os
import stat

import pytest

import app as app_module
import config
from acc import runtime
from models.user import AuthEvent, User
from services import totp
from services.rate_limiter import LIMITER

PASSWORD = "clave-totp-123456"


@pytest.fixture()
def client(tmp_path, monkeypatch):
    db_path = str(tmp_path / "totp.db")
    monkeypatch.setattr(runtime, "get_db_path", lambda: db_path)
    app_module.init_db()
    User.create_or_update("admin", PASSWORD, db_path=db_path)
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


def _login(client, username: str = "admin", password: str = PASSWORD):
    return _post(client, "/login", {"username": username, "password": password})


def _login_admin(client) -> None:
    LIMITER.reset()
    assert _login(client).status_code == 302


def _enroll(client) -> str:
    """Activa TOTP para el admin y devuelve el secreto en claro."""
    _post(client, "/cuenta/totp/iniciar")
    with client.session_transaction() as sess:
        secret = sess.get("totp_setup_secret")
    assert secret
    response = _post(client, "/cuenta/totp/activar", {"code": totp.code_at(secret)})
    assert response.status_code == 200
    assert "Códigos de recuperación" in response.get_data(as_text=True)
    return secret


def _is_authenticated(client) -> bool:
    body = client.get("/cuenta").get_data(as_text=True)
    return "Mi cuenta" in body and "Iniciar sesión" not in body


# ---------------------------------------------------------------------------
# Servicio TOTP
# ---------------------------------------------------------------------------


def test_hotp_coincide_con_el_vector_de_la_rfc_6238():
    # RFC 6238 Apéndice B (SHA-1, 6 dígitos): secreto "12345678901234567890".
    secret = "GEZDGNBVGY3TQOJQGEZDGNBVGY3TQOJQ"
    assert totp.hotp(secret, 1) == "287082"
    assert totp.code_at(secret, now=59) == "287082"


def test_verify_acepta_la_ventana_y_rechaza_un_codigo_ya_usado():
    secret = totp.generate_secret()
    now = 1_700_000_000
    code = totp.code_at(secret, now=now)
    step, reason = totp.verify(secret, code, at=now, window=0)
    assert reason == ""
    assert step == totp.current_step(now)
    # La ventana de ±1 paso tolera el código del paso anterior.
    assert totp.verify(secret, code, at=now + totp.STEP_SECONDS, window=1)[0] == step
    # El mismo código no se acepta dos veces.
    used, reason = totp.verify(secret, code, at=now, window=0, last_step=step)
    assert used is None
    assert reason == "reutilizado"


def test_verify_rechaza_formato_y_codigo_incorrecto():
    secret = totp.generate_secret()
    assert totp.verify(secret, "12345")[1] == "formato"
    assert totp.verify(secret, "000000")[0] is None


def test_el_secreto_se_cifra_en_la_base_y_no_se_guarda_en_claro(client):
    db_path = runtime.get_db_path()
    secret = totp.generate_secret()
    token = totp.encrypt_secret(secret)
    assert secret not in token
    assert totp.decrypt_secret(token) == secret
    User.set_totp_secret("admin", secret, db_path=db_path)
    stored = User.get_by_username("admin", db_path=db_path)
    assert stored is not None
    assert stored.totp_secret != secret
    assert stored.totp_plain_secret() == secret
    key_file = config.TOTP_KEY_FILE
    assert stat.S_IMODE(os.stat(key_file).st_mode) == 0o600


def test_los_codigos_de_recuperacion_son_de_un_solo_uso():
    codes = totp.generate_recovery_codes(4)
    assert len(codes) == 4
    stored = totp.hash_recovery_codes(codes)
    remaining, used = totp.consume_recovery_code(stored, codes[0].lower())
    assert used
    assert codes[0] not in remaining
    _rest, second = totp.consume_recovery_code(remaining, codes[0])
    assert not second


# ---------------------------------------------------------------------------
# Interruptor global
# ---------------------------------------------------------------------------


def test_el_admin_activa_y_desactiva_el_interruptor(client):
    _login_admin(client)
    assert not runtime.load_totp_setting()
    response = _post(client, "/usuarios/totp", follow_redirects=True)
    assert response.status_code == 200
    assert runtime.load_totp_setting()
    assert "activada" in response.get_data(as_text=True).lower()

    _post(client, "/usuarios/totp")
    assert not runtime.load_totp_setting()

    events = AuthEvent.recent(limit=20, db_path=runtime.get_db_path())
    assert [e for e in events if e["event"] == "totp_access_changed"]


def test_solo_el_admin_local_cambia_el_interruptor(client):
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
    _post(client, "/logout")
    LIMITER.reset()
    assert _login(client, "operador", PASSWORD).status_code == 302
    response = _post(client, "/usuarios/totp")
    assert response.status_code == 403
    assert not runtime.load_totp_setting()


# ---------------------------------------------------------------------------
# Alta en /cuenta
# ---------------------------------------------------------------------------


def test_alta_muestra_la_clave_y_exige_un_codigo_valido(client):
    _login_admin(client)
    _post(client, "/cuenta/totp/iniciar")
    with client.session_transaction() as sess:
        secret = sess.get("totp_setup_secret")
    assert secret

    page = client.get("/cuenta?totp=alta").get_data(as_text=True)
    assert secret in page
    assert "otpauth://totp/" in page

    # Un código incorrecto no activa nada.
    bad = _post(client, "/cuenta/totp/activar", {"code": "000000"})
    assert bad.status_code == 302
    assert not User.get_by_username(
        "admin", db_path=runtime.get_db_path()
    ).totp_configured

    _post(client, "/cuenta/totp/activar", {"code": totp.code_at(secret)})
    activated = User.get_by_username("admin", db_path=runtime.get_db_path())
    assert activated is not None and activated.totp_configured
    assert json.loads(activated.totp_recovery_hashes)


def test_desactivar_exige_un_codigo_y_cierra_la_sesion(client):
    _login_admin(client)
    secret = _enroll(client)
    _post(client, "/cuenta/totp/desactivar", {"code": "000000"})
    still = User.get_by_username("admin", db_path=runtime.get_db_path())
    assert still is not None and still.totp_configured

    _post(client, "/cuenta/totp/desactivar", {"code": totp.code_at(secret)})
    disabled = User.get_by_username("admin", db_path=runtime.get_db_path())
    assert disabled is not None and not disabled.totp_configured
    # La sesión abierta queda invalidada por el cambio de versión.
    assert client.get("/cuenta").status_code == 302


# ---------------------------------------------------------------------------
# Login con segundo factor
# ---------------------------------------------------------------------------


def test_con_la_politica_activa_el_login_pide_el_codigo(client):
    db_path = runtime.get_db_path()
    _login_admin(client)
    secret = _enroll(client)
    _post(client, "/usuarios/totp")
    _post(client, "/logout")
    assert not _is_authenticated(client)

    LIMITER.reset()
    response = _login(client)
    assert response.status_code == 302
    assert "/login/totp" in response.headers["Location"]
    assert not _is_authenticated(client)

    page = client.get("/login/totp").get_data(as_text=True)
    assert "Verificación en dos pasos" in page

    # Código incorrecto: sigue sin sesión.
    _post(client, "/login/totp", {"code": "000000"})
    assert not _is_authenticated(client)

    _post(client, "/login/totp", {"code": totp.code_at(secret)})
    assert _is_authenticated(client)
    events = AuthEvent.recent(limit=20, db_path=db_path)
    assert [e for e in events if e["event"] == "totp_success"]


def test_un_codigo_repetido_no_sirve_dos_veces(client):
    _login_admin(client)
    secret = _enroll(client)
    _post(client, "/usuarios/totp")
    _post(client, "/logout")

    code = totp.code_at(secret)
    LIMITER.reset()
    _login(client)
    _post(client, "/login/totp", {"code": code})
    assert _is_authenticated(client)

    _post(client, "/logout")
    LIMITER.reset()
    _login(client)
    _post(client, "/login/totp", {"code": code})
    assert not _is_authenticated(client)


def test_el_codigo_de_recuperacion_permite_entrar_una_sola_vez(client):
    _login_admin(client)
    secret = _enroll(client)
    # Recupera un código nuevo generado para la prueba.
    codes = totp.generate_recovery_codes(2)
    User.enable_totp(
        "admin", totp.hash_recovery_codes(codes), db_path=runtime.get_db_path()
    )
    _post(client, "/usuarios/totp")
    _post(client, "/logout")

    LIMITER.reset()
    _login(client)
    _post(client, "/login/totp", {"code": codes[0]})
    assert _is_authenticated(client)

    _post(client, "/logout")
    LIMITER.reset()
    _login(client)
    _post(client, "/login/totp", {"code": codes[0]})
    assert not _is_authenticated(client)
    assert secret  # el secreto sigue intacto


def test_sin_la_politica_el_login_no_pide_codigo(client):
    _login_admin(client)
    _enroll(client)
    _post(client, "/logout")
    LIMITER.reset()
    response = _login(client)
    assert response.status_code == 302
    assert "/login/totp" not in response.headers["Location"]
    assert _is_authenticated(client)


def test_un_admin_sin_alta_entra_con_aviso(client):
    _login_admin(client)
    _post(client, "/usuarios/totp")
    _post(client, "/logout")
    LIMITER.reset()
    response = _login(client)
    assert response.status_code == 302
    assert "/login/totp" not in response.headers["Location"]
    assert _is_authenticated(client)
    page = client.get("/").get_data(as_text=True)
    assert "verificación en dos pasos está activa" in page.lower()


def test_el_codigo_pendiente_caduca(client):
    _login_admin(client)
    secret = _enroll(client)
    _post(client, "/usuarios/totp")
    _post(client, "/logout")
    LIMITER.reset()
    _login(client)

    # Fuerza la caducidad del primer paso, como si hubiera pasado el plazo.
    with client.session_transaction() as sess:
        pending = sess.get("totp_pending")
        assert pending
        sess["totp_pending"] = {**pending, "expires": 0}

    response = client.get("/login/totp", follow_redirects=False)
    assert response.status_code == 302
    assert response.headers["Location"].endswith("/login")
    response = _post(client, "/login/totp", {"code": totp.code_at(secret)})
    assert response.status_code == 302
    assert not _is_authenticated(client)


# ---------------------------------------------------------------------------
# CLI de emergencia
# ---------------------------------------------------------------------------


def test_el_cli_quita_el_segundo_factor(client):
    db_path = runtime.get_db_path()
    _login_admin(client)
    _enroll(client)
    runner = app_module.app.test_cli_runner()
    result = runner.invoke(args=["totp-disable", "admin", "--yes"])
    assert result.exit_code == 0, result.output
    assert "Segundo factor eliminado" in result.output
    user = User.get_by_username("admin", db_path=db_path)
    assert user is not None and not user.totp_configured
    assert user.totp_secret == ""


def test_totp_status_no_muestra_secretos(client):
    db_path = runtime.get_db_path()
    User.set_totp_secret("admin", totp.generate_secret(), db_path=db_path)
    runner = app_module.app.test_cli_runner()
    result = runner.invoke(args=["totp-status"])
    assert result.exit_code == 0, result.output
    assert "Interruptor global" in result.output
    assert "admin" in result.output
    stored = User.get_by_username("admin", db_path=db_path)
    assert stored is not None
    assert stored.totp_plain_secret() not in result.output
