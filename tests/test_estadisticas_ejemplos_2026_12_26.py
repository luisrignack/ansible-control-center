"""Ejemplos, vista previa e informe PDF de la vista Estadísticas."""

from __future__ import annotations

import re
import uuid
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace

import pytest

import app as app_module
from acc import runtime
from models.batch import ExecutionBatch
from models.user import User
from services.pdf_report import build_statistics_report
from services.statistics import build_statistics_context, example_statistics

PASSWORD = "clave-de-prueba-123"


@pytest.fixture()
def client(tmp_path, monkeypatch):
    db_path = str(tmp_path / "estadisticas.db")
    monkeypatch.setattr(runtime, "get_db_path", lambda: db_path)
    app_module.init_db()
    User.create_or_update("admin", PASSWORD, db_path=db_path, role="admin")
    User.create_or_update("operador", PASSWORD, db_path=db_path, role="operator")
    app_module.app.config.update(TESTING=True)
    with app_module.app.test_client() as test_client:
        yield test_client


def _csrf(client) -> str:
    with client.session_transaction() as sess:
        token = sess.get("_csrf_token")
    if not token:
        client.get("/login")
        with client.session_transaction() as sess:
            token = sess.get("_csrf_token")
    return token


def _login(client, username="admin"):
    with client.session_transaction() as sess:
        sess.clear()
    response = client.post(
        "/login",
        data={
            "username": username,
            "password": PASSWORD,
            "csrf_token": _csrf(client),
        },
    )
    assert response.status_code in (302, 200)


def _owner_id(username: str) -> int:
    user = User.get_by_username(username, db_path=runtime.get_db_path())
    return int(user.id) if user is not None else 0


def _create_batch(
    operator: str = "admin",
    *,
    action: str = "TZ",
    value: str = "America/Caracas",
    target: str = "10.42.0.0/24",
    status: str = "success",
    results: tuple[str, ...] = ("success", "success", "failure"),
    dry_run: bool = False,
) -> str:
    db_path = runtime.get_db_path()
    batch = ExecutionBatch.create_batch(
        batch_id=f"lote-{uuid.uuid4().hex[:8]}",
        operator=operator,
        action=action,
        value=value,
        target=target,
        total_hosts=len(results),
        status="running",
        dry_run=dry_run,
        admin_user="root",
        task_id="zona-todas",
        owner_user_id=_owner_id(operator),
        db_path=db_path,
    )
    for index, result in enumerate(results):
        ExecutionBatch.add_host_result(
            batch.batch_id,
            f"10.42.0.{10 + index}",
            result,
            error="UNREACHABLE" if result == "failure" else "",
            db_path=db_path,
        )
    ExecutionBatch.finish_batch(batch.batch_id, status=status, db_path=db_path)
    return batch.batch_id


def test_estadisticas_sin_datos_muestra_ejemplo_y_como_funciona(client):
    _login(client)
    response = client.get("/estadisticas")
    assert response.status_code == 200
    body = response.get_data(as_text=True)
    assert "Todavía no hay ejecuciones registradas" in body
    assert "Cómo funciona" in body
    assert "Datos de ejemplo" in body
    assert "Informe de estadísticas de ejecuciones" in body
    assert "Abrir PDF de ejemplo" in body
    assert "Descargar PDF de ejemplo" in body
    assert "demo-7f3" in body
    assert "Vista previa del documento" in body


def test_estadisticas_con_datos_reales_muestra_ambos_bloques(client):
    _login(client)
    _create_batch("admin", action="TZ", results=("success", "success", "failure"))
    response = client.get("/estadisticas")
    assert response.status_code == 200
    body = response.get_data(as_text=True)
    assert "Datos reales" in body
    assert "Estadísticas globales" in body
    assert "Generar informe PDF" in body
    assert "Abrir PDF" in body
    assert "Datos de ejemplo" in body
    assert "Todavía no hay ejecuciones registradas" not in body


def test_informe_estadisticas_pdf_real_y_descarga(client):
    _login(client)
    _create_batch("admin", action="TZ", results=("success", "success", "failure"))
    response = client.get("/estadisticas/informe.pdf")
    assert response.status_code == 200
    assert response.mimetype == "application/pdf"
    assert response.headers["Content-Disposition"].startswith("inline;")
    assert response.headers["Cache-Control"] == "no-store"
    data = response.data
    assert data.startswith(b"%PDF-1.4")
    assert b"%%EOF" in data
    text = data.decode("cp1252", errors="replace")
    assert "Informe de estadísticas de ejecuciones" in text
    assert "Vista global de administración" in text
    assert "Resumen de resultados" in text
    assert "Resultados por acción" in text
    assert "Lotes recientes" in text
    assert "Zona horaria" in text
    assert "Página 1 de" in text

    download = client.get("/estadisticas/informe.pdf?descargar=1")
    assert download.status_code == 200
    assert download.headers["Content-Disposition"].startswith("attachment;")


def test_informe_estadisticas_pdf_ejemplo(client):
    _login(client)
    response = client.get("/estadisticas/informe.pdf?ejemplo=1")
    assert response.status_code == 200
    assert response.mimetype == "application/pdf"
    text = response.data.decode("cp1252", errors="replace")
    assert "Ejemplo de demostración" in text
    assert "datos ficticios" in text
    assert "Informe de estadísticas de ejecuciones" in text
    assert "Actualización segura del sistema" in text
    assert "demo-7f3a-" in text
    assert "Página 1 de" in text


def test_informe_estadisticas_respeta_el_ambito_del_operador(client):
    _login(client, "admin")
    _create_batch("admin", action="TZ", target="10.42.0.0/24")
    _create_batch("operador", action="APT", target="10.99.20.0/24")

    _login(client, "operador")
    page = client.get("/estadisticas").get_data(as_text=True)
    assert "Estadísticas personales" in page
    assert "Historial personal de operador" in page
    assert "10.99.20.0/24" in page
    assert "10.42.0.0/24" not in page

    report = client.get("/estadisticas/informe.pdf").data.decode(
        "cp1252", errors="replace"
    )
    assert "Historial personal de operador" in report
    assert "10.99.20.0/24" in report
    assert "10.42.0.0/24" not in report


def test_contexto_de_ejemplo_es_coherente():
    stats, batches = example_statistics()
    context = build_statistics_context(stats, batches)
    assert context["has_data"] is True
    assert stats["batches"] == len(batches) == 9
    assert stats["hosts"] == sum(batch.total_hosts for batch in batches)
    assert stats["preview"] == 6
    assert stats["simulated"] == 6
    assert stats["simulated_batches"] == 1
    assert context["success_rate"] > 0
    assert context["action_rows"]
    assert context["recent_batches"][0]["short_id"] == "demo-7f3"


def test_informe_estadisticas_pagina_con_muchos_lotes():
    now = datetime(2026, 12, 26, 12, 0, tzinfo=UTC)
    batches = [
        SimpleNamespace(
            batch_id=f"lote-{index:04d}",
            created_at=now - timedelta(hours=index),
            operator="admin",
            action="TZ",
            target=f"10.42.{index // 200}.{index % 200}",
            status="success",
            total_hosts=1,
            success_count=1,
            failure_count=0,
            error_count=0,
            attention_count=0,
            preview_count=0,
            skipped_count=0,
            dry_run=False,
        )
        for index in range(40)
    ]
    stats = {
        "batches": 40,
        "hosts": 40,
        "success": 40,
        "failure": 0,
        "error": 0,
        "skipped": 0,
        "attention": 0,
        "preview": 0,
        "simulated": 0,
        "simulated_batches": 0,
    }
    pdf = build_statistics_report(stats, batches, scope_label="Prueba")
    pages = len(re.findall(rb"/Type /Page\b", pdf))
    assert pages >= 1
    assert "Informe de estadísticas de ejecuciones" in pdf.decode("latin-1")
