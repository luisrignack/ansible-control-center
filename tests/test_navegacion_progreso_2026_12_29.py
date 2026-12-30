# tests/test_navegacion_progreso_2026_12_29.py
# Pruebas de retorno a la consola en vivo y cancelación visible sin depender
# de que el JavaScript haya podido ejecutarse.
from __future__ import annotations

import re

import pytest

import app as app_module
from acc import runtime
from models.batch import ExecutionBatch
from models.user import User


@pytest.fixture()
def entorno(tmp_path, monkeypatch):
    db_path = str(tmp_path / "progreso.db")
    monkeypatch.setattr(runtime, "get_db_path", lambda: db_path)
    app_module.init_db()
    User.create_or_update("admin", "admin-password-123", db_path=db_path, role="admin")
    User.create_or_update(
        "alice", "alice-password-123", db_path=db_path, role="operator"
    )
    User.create_or_update("bob", "bob-password-123", db_path=db_path, role="operator")
    app_module.app.config.update(TESTING=True)
    with app_module._tasks_lock:
        app_module._tasks.clear()
        app_module._task_events.clear()
    with app_module.app.test_client() as client:
        yield {"db_path": db_path, "client": client}


def _csrf(client) -> str:
    with client.session_transaction() as sess:
        token = sess.get("_csrf_token")
    if not token:
        client.get("/login")
        with client.session_transaction() as sess:
            token = sess.get("_csrf_token")
    return token


def _login(client, username: str) -> None:
    client.post(
        "/login",
        data={
            "username": username,
            "password": f"{username}-password-123",
            "csrf_token": _csrf(client),
        },
    )


def _user_id(db_path: str, username: str) -> int:
    user = User.get_by_username(username, db_path=db_path)
    assert user is not None
    return int(user.id)


def _tarea_en_curso(
    db_path: str, *, owner: str = "alice", batch_id: str = "lote-vivo"
) -> str:
    task_id = app_module.create_task(owner=owner)
    app_module.update_task(
        task_id,
        {
            "status": "running",
            "progress": 45,
            "message": "Procesando 10.0.0.15",
            "batch_id": batch_id,
        },
    )
    ExecutionBatch.create_batch(
        batch_id=batch_id,
        operator=owner,
        action="TZ",
        value="America/Havana",
        target="10.0.0.15",
        total_hosts=1,
        status="running",
        owner_user_id=_user_id(db_path, owner),
        db_path=db_path,
    )
    return task_id


def test_progress_muestra_cancelar_en_html_sin_depender_de_js(entorno):
    db_path = entorno["db_path"]
    client = entorno["client"]
    task_id = _tarea_en_curso(db_path)
    _login(client, "alice")

    html = client.get(f"/progress/{task_id}").get_data(as_text=True)
    tag = re.search(r'<form[^>]*id="cancelForm"[^>]*>', html)
    assert tag is not None
    assert "d-none" not in tag.group(0)
    assert f'action="/tasks/{task_id}/cancel"' in html


def test_progress_oculta_cancelar_cuando_la_tarea_ya_termino(entorno):
    db_path = entorno["db_path"]
    client = entorno["client"]
    task_id = _tarea_en_curso(db_path)
    app_module.update_task(
        task_id, {"status": "completed", "completed": True, "progress": 100}
    )
    _login(client, "alice")

    html = client.get(f"/progress/{task_id}").get_data(as_text=True)
    tag = re.search(r'<form[^>]*id="cancelForm"[^>]*>', html)
    assert tag is not None
    assert "d-none" in tag.group(0)


def test_tarea_detalle_ofrece_volver_a_la_consola_en_vivo(entorno):
    client = entorno["client"]
    task_id = _tarea_en_curso(entorno["db_path"])

    _login(client, "alice")
    html = client.get("/tarea/zona-todas").get_data(as_text=True)
    assert f'href="/progress/{task_id}"' in html
    assert "Volver a la consola en vivo" in html

    # Un operador distinto no ve el enlace a una tarea ajena.
    client.post("/logout", data={"csrf_token": _csrf(client)})
    _login(client, "bob")
    html = client.get("/tarea/zona-todas").get_data(as_text=True)
    assert f'href="/progress/{task_id}"' not in html


def test_panel_enlaza_a_la_consola_en_vivo_del_lote_en_curso(entorno):
    client = entorno["client"]
    task_id = _tarea_en_curso(entorno["db_path"])
    _login(client, "alice")

    html = client.get("/").get_data(as_text=True)
    assert f'href="/progress/{task_id}"' in html
    assert "Volver a la consola en vivo" in html


def test_ejecuciones_y_lote_enlazan_a_la_consola_en_vivo(entorno):
    client = entorno["client"]
    task_id = _tarea_en_curso(entorno["db_path"], batch_id="lote-vivo")
    _login(client, "alice")

    ejecuciones = client.get("/ejecuciones").get_data(as_text=True)
    assert f'href="/progress/{task_id}"' in ejecuciones

    lote = client.get("/batches/lote-vivo").get_data(as_text=True)
    assert f'href="/progress/{task_id}"' in lote


def test_consola_en_vivo_se_recupera_desde_sqlite_si_no_esta_en_memoria(entorno):
    client = entorno["client"]
    task_id = _tarea_en_curso(entorno["db_path"], batch_id="lote-persistido")
    with app_module._tasks_lock:
        app_module._tasks.pop(task_id, None)

    _login(client, "alice")
    panel = client.get("/").get_data(as_text=True)
    assert f'href="/progress/{task_id}"' in panel
