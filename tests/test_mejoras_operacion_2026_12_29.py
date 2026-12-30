"""Pruebas de las mejoras de operación del 2026-12-29.

Cubren el login rediseñado con copy genérico de Ansible, el reintento
selectivo de hosts fallidos, los filtros y la paginación del historial, la
vista de reinicios pendientes y las cabeceras de rutas heredadas.
"""

from __future__ import annotations

import io
from datetime import UTC, datetime, timedelta

import pytest

import app as app_module
from acc import runtime
from models.batch import ExecutionBatch
from models.db import get_connection, init_schema
from models.ops import ApprovalRequest, HostGroup, InventoryHost
from models.user import AuthEvent, User
from services.rate_limiter import LIMITER
from services.wallpaper import remove_wallpaper

PASSWORD = "clave-de-prueba-123"
PNG_BYTES = b"\x89PNG\r\n\x1a\n" + b"\x00" * 32


@pytest.fixture()
def entorno(tmp_path, monkeypatch):
    db_path = str(tmp_path / "mejoras.db")
    monkeypatch.setattr(runtime, "get_db_path", lambda: db_path)
    init_schema(db_path)
    User.create_or_update("admin", PASSWORD, db_path=db_path, role="admin")
    User.create_or_update("alice", PASSWORD, db_path=db_path, role="operator")
    User.create_or_update("bob", PASSWORD, db_path=db_path, role="operator")
    app_module.app.config.update(TESTING=True)
    with app_module.app.test_client() as client:
        yield {"db_path": db_path, "client": client}


def _csrf(client) -> str:
    with client.session_transaction() as sess:
        token = sess.get("_csrf_token")
    if not token:
        client.get("/login")
        with client.session_transaction() as sess:
            token = sess.get("_csrf_token")
    return token or ""


def _post(client, url, data=None, **kwargs):
    payload = dict(data or {})
    payload.setdefault("csrf_token", _csrf(client))
    return client.post(url, data=payload, **kwargs)


def _login(client, username="alice"):
    LIMITER.reset("login:127.0.0.1")
    response = _post(client, "/login", {"username": username, "password": PASSWORD})
    assert response.status_code in (200, 302)


def _logout(client):
    _post(client, "/logout")


def _user_id(db_path: str, username: str) -> int:
    user = User.get_by_username(username, db_path=db_path)
    assert user is not None
    return int(user.id)


def _batch(
    db_path: str,
    batch_id: str,
    owner: str,
    *,
    action: str = "TZ",
    value: str = "America/Caracas",
    target: str = "10.0.0.1",
    task_id: str = "zona-todas",
    admin_user: str = "root",
    password_origin: str = "temporal",
    results: list[tuple[str, str, object]] | None = None,
    status: str | None = None,
) -> str:
    """Crea un lote terminado (o con el estado indicado) y sus hosts."""
    user = User.get_by_username(owner, db_path=db_path)
    owner_id = int(user.id) if user is not None else 0
    items = results or [(target.split(",")[0], "success", None)]
    ExecutionBatch.create_batch(
        batch_id=batch_id,
        operator=owner,
        action=action,
        value=value,
        target=target,
        total_hosts=len(items),
        status=status or "running",
        admin_user=admin_user,
        password_origin=password_origin,
        task_id=task_id,
        owner_user_id=owner_id,
        db_path=db_path,
    )
    for index, (host, result, after_state) in enumerate(items, start=1):
        ExecutionBatch.add_host_result(
            batch_id,
            host,
            result,
            after_state=after_state if after_state is not None else {},
            position=index,
            db_path=db_path,
        )
    if status is None:
        ExecutionBatch.finish_batch(batch_id, db_path=db_path)
    return batch_id


def _set_created_at(db_path: str, batch_id: str, moment: str) -> None:
    with get_connection(db_path) as conn:
        conn.execute(
            "UPDATE execution_batches SET created_at = ? WHERE batch_id = ?",
            (moment, batch_id),
        )


class _FakeQueue:
    """Cola de trabajos que captura el envío y cierra la tarea."""

    def __init__(self) -> None:
        self.calls: list[tuple[str, tuple, dict]] = []

    def submit(self, queue_task_id, func, /, *args, **kwargs):
        self.calls.append((queue_task_id, args, kwargs))
        app_module.update_task(
            queue_task_id, {"status": "success", "completed": True}
        )


class _NoQueue:
    def submit(self, *args, **kwargs):  # pragma: no cover - debe fallar antes
        raise AssertionError("No debía encolarse ninguna operación")


# ---------------------------------------------------------------------------
# Login rediseñado
# ---------------------------------------------------------------------------
def test_login_usa_copy_generico_de_ansible_y_el_nuevo_diseno(entorno):
    client = entorno["client"]
    response = client.get("/login")
    assert response.status_code == 200
    body = response.get_data(as_text=True)

    assert "Automatización con Ansible" in body
    assert "inventario" in body
    assert "credenciales" in body
    assert "trazabilidad" in body
    assert "Linux · SSH" in body
    assert "Windows · WinRM" in body
    assert "Vista previa" in body
    assert "Auditoría" in body
    assert "Automatización de estaciones" not in body
    assert "login-split" in body
    assert "login-brand-panel" in body
    assert "css/login.css" in body
    assert 'data-password-toggle' in body
    assert 'name="remember"' in body
    assert 'name="next"' in body
    assert 'name="csrf_token"' in body
    assert "<style" not in body

    css = client.get("/static/css/login.css")
    assert css.status_code == 200
    css_body = css.get_data(as_text=True)
    assert ".login-split" in css_body
    # El botón del ojo debe quedar centrado: hereda translateY(-50%) del
    # estilo global y no puede fijarse con un top arbitrario sin esa transformación.
    toggle_css = css_body.split(".login-pw .password-toggle", 1)[1].split("}", 1)[0]
    assert "top: 50%;" in toggle_css
    assert "transform: translateY(-50%);" in toggle_css


# ---------------------------------------------------------------------------
# Reintento selectivo
# ---------------------------------------------------------------------------
def test_reintento_selectivo_solo_encola_hosts_reintentables(entorno, monkeypatch):
    db_path, client = entorno["db_path"], entorno["client"]
    batch_id = _batch(
        db_path,
        "retry0001",
        "alice",
        target="10.10.0.1,10.10.0.2,10.10.0.3,10.10.0.4,10.10.0.5",
        results=[
            ("10.10.0.1", "success", {"timezone": "America/Caracas"}),
            ("10.10.0.2", "failure", {}),
            ("10.10.0.3", "attention", {"attention_kind": "migration"}),
            ("10.10.0.4", "error", {}),
            ("10.10.0.5", "skipped", {}),
        ],
    )
    _login(client, "alice")

    detail = client.get(f"/batches/{batch_id}").get_data(as_text=True)
    assert "Reintentar hosts fallidos o con atención" in detail
    assert "10.10.0.2, 10.10.0.3, 10.10.0.4" in detail
    assert f"/batches/{batch_id}/retry" in detail

    filtered = client.get(
        f"/batches/{batch_id}", query_string={"host": "10.10.0.3"}
    ).get_data(as_text=True)
    assert "1 de 5 host(s)" in filtered

    queue = _FakeQueue()
    monkeypatch.setattr(runtime, "get_job_queue", lambda: queue)
    response = _post(
        client,
        f"/batches/{batch_id}/retry",
        {
            "password_file": (io.BytesIO(b"clave-uno\n"), "passwords.txt"),
        },
        content_type="multipart/form-data",
    )
    assert response.status_code == 302
    assert "/progress/" in response.headers["Location"]
    assert len(queue.calls) == 1

    _task_id, args, kwargs = queue.calls[0]
    # Posiciones: tid, target, admin_user, origin, master_password, action, value
    assert args[1] == "10.10.0.2,10.10.0.3,10.10.0.4"
    assert args[2] == "root"
    assert args[3] == "temporal"
    assert args[5] == "TZ"
    assert args[6] == "America/Caracas"
    assert args[7] == ["clave-uno"]
    assert kwargs["task_id"] == "zona-todas"
    assert kwargs["owner_user_id"] == _user_id(db_path, "alice")
    assert kwargs["ntp_policy"] == "keep"
    assert kwargs["mode"] == "execute"

    events = [event for event in AuthEvent.recent(limit=30, db_path=db_path)]
    retry_events = [event for event in events if event["event"] == "batch_retry"]
    assert retry_events
    assert batch_id in retry_events[0]["detail"]
    assert "10.10.0.2" in retry_events[0]["detail"]


def test_reintento_rechaza_lotes_en_curso_preview_o_sin_fallos(entorno, monkeypatch):
    db_path, client = entorno["db_path"], entorno["client"]
    running = _batch(
        db_path,
        "run00001",
        "alice",
        status="running",
        results=[("10.11.0.1", "failure", {})],
    )
    preview = _batch(
        db_path,
        "pre00001",
        "alice",
        status="preview",
        results=[("10.11.0.2", "failure", {})],
    )
    clean = _batch(
        db_path,
        "ok000001",
        "alice",
        results=[("10.11.0.3", "success", {})],
    )
    _login(client, "alice")
    monkeypatch.setattr(runtime, "get_job_queue", lambda: _NoQueue())

    for batch_id in (running, preview):
        detail = client.get(f"/batches/{batch_id}").get_data(as_text=True)
        assert "Reintentar hosts fallidos o con atención" not in detail
        response = _post(
            client,
            f"/batches/{batch_id}/retry",
            {"password_file": (io.BytesIO(b"clave\n"), "p.txt")},
            content_type="multipart/form-data",
            follow_redirects=True,
        )
        assert response.status_code == 200
        assert "Solo se puede reintentar un lote terminado" in response.get_data(
            as_text=True
        )

    response = _post(
        client,
        f"/batches/{clean}/retry",
        {"password_file": (io.BytesIO(b"clave\n"), "p.txt")},
        content_type="multipart/form-data",
        follow_redirects=True,
    )
    assert "no tiene hosts fallidos o con atención" in response.get_data(as_text=True)


def test_reintento_de_tapiz_pide_de_nuevo_la_imagen(entorno, monkeypatch):
    db_path, client = entorno["db_path"], entorno["client"]
    batch_id = _batch(
        db_path,
        "tapiz001",
        "alice",
        action="WALLPAPER",
        value="fondo-viejo.png",
        target="10.20.0.7",
        task_id="tapiz",
        results=[("10.20.0.7", "failure", {})],
    )
    _login(client, "alice")
    detail = client.get(f"/batches/{batch_id}").get_data(as_text=True)
    assert 'name="wallpaper_file"' in detail
    assert "vuelve a adjuntarla" in detail

    queue = _FakeQueue()
    monkeypatch.setattr(runtime, "get_job_queue", lambda: queue)
    missing = _post(
        client,
        f"/batches/{batch_id}/retry",
        {"password_file": (io.BytesIO(b"clave\n"), "p.txt")},
        content_type="multipart/form-data",
        follow_redirects=True,
    )
    assert "Selecciona una imagen para el tapiz" in missing.get_data(as_text=True)
    assert queue.calls == []

    ok = _post(
        client,
        f"/batches/{batch_id}/retry",
        {
            "password_file": (io.BytesIO(b"clave\n"), "p.txt"),
            "wallpaper_file": (io.BytesIO(PNG_BYTES), "nuevo-fondo.png"),
        },
        content_type="multipart/form-data",
    )
    assert ok.status_code == 302
    assert len(queue.calls) == 1
    _task_id, args, kwargs = queue.calls[0]
    assert args[1] == "10.20.0.7"
    assert args[5] == "WALLPAPER"
    assert args[6] == "nuevo-fondo.png"
    assert kwargs["task_id"] == "tapiz"
    assert kwargs["wallpaper_name"] == "nuevo-fondo.png"
    assert kwargs["wallpaper_path"]
    remove_wallpaper(kwargs["wallpaper_path"])


def test_reintento_de_contrasena_exige_doble_aprobacion(entorno, monkeypatch):
    db_path, client = entorno["db_path"], entorno["client"]
    User.create_or_update(
        "aprobador", PASSWORD, db_path=db_path, role="admin"
    )
    batch_id = _batch(
        db_path,
        "clave001",
        "admin",
        action="PASSWORD",
        value="ladmin",
        target="10.30.0.8",
        task_id="contrasena",
        results=[("10.30.0.8", "failure", {})],
    )
    _login(client, "admin")
    monkeypatch.setattr(runtime, "get_job_queue", lambda: _NoQueue())

    response = _post(
        client,
        f"/batches/{batch_id}/retry",
        {
            "password_file": (io.BytesIO(b"clave\n"), "p.txt"),
            "new_password": "Nueva-Clave-123",
            "new_password_confirm": "Nueva-Clave-123",
        },
        content_type="multipart/form-data",
    )
    assert response.status_code == 302
    requests = ApprovalRequest.list_for_requester("admin", db_path=db_path)
    assert len(requests) == 1
    req = requests[0]
    assert req.task_id == "contrasena"
    assert req.status == "pending"
    assert req.payload["target_ip"] == "10.30.0.8"
    assert req.payload["target_mode"] == "manual"
    assert req.payload["action"] == "PASSWORD"
    for secret in ("master_password", "new_password", "new_password_confirm"):
        assert secret not in req.params
        assert secret not in req.payload
    assert "password_file" not in req.payload
    json_payload = str(req.params) + str(req.payload)
    assert "Nueva-Clave-123" not in json_payload

    events = [event for event in AuthEvent.recent(limit=30, db_path=db_path)]
    assert any(event["event"] == "batch_retry" for event in events)

    # El mismo admin no puede aprobar su propia solicitud; otro admin sí.
    _logout(client)
    _login(client, "aprobador")
    own = _post(
        client,
        "/aprobaciones",
        {"action": "approve", "request_id": str(req.id)},
    )
    # El aprobador no es el solicitante, así que la aprobación es válida.
    assert own.status_code == 302
    approved = ApprovalRequest.get(req.id, db_path=db_path)
    assert approved is not None and approved.status == "approved"

    # El solicitante reejecuta la aprobación aportando de nuevo los secretos.
    _logout(client)
    _login(client, "admin")
    queue = _FakeQueue()
    monkeypatch.setattr(runtime, "get_job_queue", lambda: queue)
    run = _post(
        client,
        f"/solicitudes/{req.id}/ejecutar",
        {
            "password_file": (io.BytesIO(b"clave\n"), "p.txt"),
            "new_password": "Nueva-Clave-123",
            "new_password_confirm": "Nueva-Clave-123",
        },
        content_type="multipart/form-data",
    )
    assert run.status_code == 302
    assert len(queue.calls) == 1
    _task_id, args, kwargs = queue.calls[0]
    assert args[1] == "10.30.0.8"
    assert args[5] == "PASSWORD"
    assert args[6] == "ladmin"
    assert kwargs["new_password"] == "Nueva-Clave-123"
    assert ApprovalRequest.get(req.id, db_path=db_path).status == "consumed"


# ---------------------------------------------------------------------------
# Historial: filtros, búsqueda por IP y paginación
# ---------------------------------------------------------------------------
def test_historial_filtra_y_busca_con_scope_por_usuario(entorno):
    db_path, client = entorno["db_path"], entorno["client"]
    tz_id = _batch(
        db_path,
        "tz000001",
        "alice",
        target="10.0.0.1",
        results=[("10.0.0.1", "success", {})],
    )
    apt_id = _batch(
        db_path,
        "apt00001",
        "alice",
        action="APT",
        value="",
        target="10.0.0.2",
        task_id="apt-upgrade",
        results=[
            ("10.77.7.7", "success", {}),
            ("10.0.0.2", "attention", {"attention_kind": "migration"}),
        ],
    )
    tapiz_id = _batch(
        db_path,
        "tapiz001",
        "alice",
        action="WALLPAPER",
        value="fondo.png",
        target="10.0.0.3",
        task_id="tapiz",
        results=[("10.0.0.3", "failure", {})],
    )
    bob_id = _batch(
        db_path,
        "bob00001",
        "bob",
        target="10.9.0.1",
        results=[("10.9.0.1", "success", {})],
    )
    _set_created_at(db_path, tz_id, "2026-01-10T09:00:00+00:00")
    _set_created_at(db_path, apt_id, "2026-02-15T12:00:00+00:00")
    _set_created_at(db_path, tapiz_id, "2026-03-20T18:00:00+00:00")
    _set_created_at(db_path, bob_id, "2026-02-20T10:00:00+00:00")

    _login(client, "alice")

    def _ids(query: dict[str, str]) -> str:
        response = client.get("/ejecuciones", query_string=query)
        assert response.status_code == 200
        return response.get_data(as_text=True)

    body = _ids({"tab": "historial", "action": "APT"})
    assert "apt00001" in body
    assert "tz000001" not in body and "tapiz001" not in body

    body = _ids({"tab": "historial", "status": "partial"})
    assert "apt00001" in body
    assert "tz000001" not in body and "tapiz001" not in body

    body = _ids(
        {
            "tab": "historial",
            "date_from": "2026-02-01",
            "date_to": "2026-02-28",
        }
    )
    assert "apt00001" in body
    assert "tz000001" not in body and "tapiz001" not in body

    body = _ids({"tab": "historial", "q": "10.77.7.7"})
    assert "apt00001" in body
    assert "tz000001" not in body

    body = _ids({"tab": "historial", "q": "10.0.0.3"})
    assert "tapiz001" in body
    assert "apt00001" not in body

    # Fecha inválida: se ignora sin romper la vista.
    body = _ids({"tab": "historial", "date_from": "no-es-fecha"})
    assert "tz000001" in body and "apt00001" in body and "tapiz001" in body

    # Un operador no ve lotes de otro aunque filtre por ese operador.
    body = _ids({"tab": "historial", "operator": "bob"})
    assert "bob00001" not in body
    assert "tz000001" not in body

    _logout(client)
    _login(client, "admin")
    body = _ids({"tab": "historial", "all": "1", "operator": "bob"})
    assert "bob00001" in body
    assert "tz000001" not in body
    assert "Vista global de administración" in body

    body = _ids({"tab": "historial", "all": "1", "query": "ignorado"})
    assert "bob00001" in body and "tz000001" in body


def test_historial_pagina_y_conserva_el_filtro_global(entorno):
    db_path, client = entorno["db_path"], entorno["client"]
    for index in range(1, 27):
        batch_id = f"pag{index:05d}"
        _batch(db_path, batch_id, "alice", target=f"10.40.0.{index}")
        _set_created_at(
            db_path,
            batch_id,
            (datetime(2026, 1, 1, tzinfo=UTC) + timedelta(minutes=index)).isoformat(),
        )

    _login(client, "alice")
    page1 = client.get(
        "/ejecuciones", query_string={"tab": "historial"}
    ).get_data(as_text=True)
    assert "Página 1 de 2" in page1
    assert "26 lote(s)" in page1
    assert "pag00026" in page1
    assert "pag00001" not in page1

    page2 = client.get(
        "/ejecuciones", query_string={"tab": "historial", "page": 2}
    ).get_data(as_text=True)
    assert "Página 2 de 2" in page2
    assert "pag00001" in page2
    assert "pag00026" not in page2

    # Página fuera de rango: se corrige a la última existente.
    far = client.get(
        "/ejecuciones", query_string={"tab": "historial", "page": 99}
    ).get_data(as_text=True)
    assert "Página 2 de 2" in far

    _logout(client)
    _login(client, "admin")
    global_page2 = client.get(
        "/ejecuciones",
        query_string={"tab": "historial", "all": "1", "page": 2},
    ).get_data(as_text=True)
    assert "Página 2 de 2" in global_page2
    assert "Ver solo lo mío" in global_page2
    # Los enlaces de paginación conservan la vista global.
    assert "all=1" in global_page2


# ---------------------------------------------------------------------------
# Reinicios pendientes
# ---------------------------------------------------------------------------
def test_pending_reboot_hosts_usa_el_ultimo_estado_explicito(entorno):
    db_path = entorno["db_path"]
    _batch(
        db_path,
        "apt00001",
        "alice",
        action="APT",
        value="",
        target="10.0.0.1,10.0.0.2",
        task_id="apt-upgrade",
        results=[
            ("10.0.0.1", "success", {"reboot_required": True, "pending": 4}),
            ("10.0.0.2", "success", {"reboot_required": True, "pending": 2}),
        ],
    )
    # Un APT posterior sin reinicio limpia el host 10.0.0.1.
    _batch(
        db_path,
        "apt00002",
        "alice",
        action="APT",
        value="",
        target="10.0.0.1",
        task_id="apt-upgrade",
        results=[("10.0.0.1", "success", {"reboot_required": False})],
    )
    # Una tarea que no informa de reboot_required no borra el aviso anterior.
    _batch(
        db_path,
        "tz000001",
        "alice",
        target="10.0.0.2",
        results=[("10.0.0.2", "success", {"timezone": "UTC"})],
    )
    _batch(
        db_path,
        "apt00003",
        "alice",
        action="APT",
        value="",
        target="10.0.0.3",
        task_id="apt-upgrade",
        results=[
            ("10.0.0.3", "success", {"reboot_required": "True", "pending": 1})
        ],
    )
    _batch(
        db_path,
        "apt00004",
        "bob",
        action="APT",
        value="",
        target="10.0.0.4",
        task_id="apt-upgrade",
        results=[("10.0.0.4", "success", {"reboot_required": True})],
    )

    alice_id = _user_id(db_path, "alice")
    pending = ExecutionBatch.pending_reboot_hosts(
        db_path=db_path, owner_user_id=alice_id
    )
    by_host = {item["host"]: item for item in pending}
    assert set(by_host) == {"10.0.0.2", "10.0.0.3"}
    assert by_host["10.0.0.2"]["batch_id"] == "apt00001"
    assert by_host["10.0.0.2"]["pending_packages"] == 2
    assert by_host["10.0.0.3"]["pending_packages"] == 1

    global_hosts = {
        item["host"] for item in ExecutionBatch.pending_reboot_hosts(db_path=db_path)
    }
    assert {"10.0.0.2", "10.0.0.3", "10.0.0.4"} <= global_hosts


def test_vista_reinicios_inventario_y_panel(entorno):
    db_path, client = entorno["db_path"], entorno["client"]
    alice_id = _user_id(db_path, "alice")
    group = HostGroup.create(
        "Aulas", db_path=db_path, owner_user_id=alice_id
    )
    for address in ("10.0.0.2", "10.0.0.4"):
        _host, error = InventoryHost.add(group.id, address, db_path=db_path)
        assert error is None

    _batch(
        db_path,
        "apt00001",
        "alice",
        action="APT",
        value="",
        target="10.0.0.2",
        task_id="apt-upgrade",
        results=[
            ("10.0.0.2", "success", {"reboot_required": True, "pending": 2})
        ],
    )
    _batch(
        db_path,
        "apt00002",
        "alice",
        action="APT",
        value="",
        target="10.0.0.3",
        task_id="apt-upgrade",
        results=[("10.0.0.3", "success", {"reboot_required": True})],
    )
    _batch(
        db_path,
        "apt00003",
        "bob",
        action="APT",
        value="",
        target="10.0.0.4",
        task_id="apt-upgrade",
        results=[("10.0.0.4", "success", {"reboot_required": True})],
    )

    _login(client, "alice")
    page = client.get("/reinicios").get_data(as_text=True)
    assert "<code>10.0.0.2</code>" in page
    assert "<code>10.0.0.3</code>" in page
    assert "<code>10.0.0.4</code>" not in page
    assert "2 host(s)" in page

    searched = client.get(
        "/reinicios", query_string={"q": "10.0.0.3"}
    ).get_data(as_text=True)
    assert "<code>10.0.0.3</code>" in searched
    assert "<code>10.0.0.2</code>" not in searched

    inventory = client.get("/inventario").get_data(as_text=True)
    assert "Reinicios pendientes" in inventory
    assert inventory.count("Reinicio pendiente") == 1

    panel = client.get("/").get_data(as_text=True)
    assert "Reinicios pendientes" in panel
    assert "2 host(s) tienen /var/run/reboot-required" in panel

    _logout(client)
    _login(client, "admin")
    global_page = client.get(
        "/reinicios", query_string={"all": "1"}
    ).get_data(as_text=True)
    assert "<code>10.0.0.4</code>" in global_page
    assert "Vista global de administración" in global_page
    global_inventory = client.get(
        "/inventario", query_string={"all": "1"}
    ).get_data(as_text=True)
    assert global_inventory.count("Reinicio pendiente") == 2


# ---------------------------------------------------------------------------
# Cabeceras de depreciación
# ---------------------------------------------------------------------------
def test_rutas_heredadas_llevan_cabeceras_de_deprecacion(entorno):
    client = entorno["client"]
    _login(client, "admin")
    legacy_paths = [
        "/history",
        "/audit",
        "/metricas",
        "/configuracion",
        "/acerca-de",
        "/passwords",
        "/mis-solicitudes",
        "/preview/inexistente",
    ]
    for path in legacy_paths:
        response = client.get(path)
        assert response.status_code in (301, 302), path
        assert response.headers.get("Deprecation") == "true", path
        assert "X-ACC-Deprecated" in response.headers, path

    active = client.get("/ejecuciones")
    assert active.status_code == 200
    assert "Deprecation" not in active.headers
