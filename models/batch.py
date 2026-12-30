# models/batch.py
# Modelo SQLite para lotes de ejecución y resultados por host (fase P4).
#
# Un lote representa una operación completa sobre un grupo de equipos. Cada
# host del lote guarda su resultado, duración, estado previo y estado posterior
# para poder auditar qué ocurrió realmente en cada equipo.
from __future__ import annotations

import json
import math
import os
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

from config import resolve_db_path
from models.db import get_connection, init_schema

BATCH_STATUSES = {
    "running",
    "success",
    "partial",
    "failure",
    "preview",
    "error",
    "incomplete",
    "cancelled",
}
HOST_RESULTS = {"success", "failure", "skipped", "error", "preview", "attention"}

# Etiquetas legibles para la interfaz. Los estados internos nunca se muestran
# tal cual al operador.
STATUS_LABELS = {
    "running": "En curso",
    "success": "Correcto",
    "partial": "Parcial",
    "failure": "Fallido",
    "preview": "Vista previa",
    "error": "Error",
    "incomplete": "Incompleto",
    "cancelled": "Cancelado",
    "pending": "Pendiente",
}
HOST_RESULT_LABELS = {
    "success": "Correcto",
    "failure": "Fallido",
    "skipped": "Omitido",
    "error": "Error",
    "preview": "Vista previa",
    "attention": "Requiere atención",
}

# Sentencias completas por resultado: el nombre de la columna sale de este
# mapa de constantes, nunca de una interpolación con datos de entrada.
_RESULT_UPDATE_SQL = {
    "success": (
        "UPDATE execution_batches SET success_count = success_count + 1 "
        "WHERE batch_id = ?"
    ),
    "failure": (
        "UPDATE execution_batches SET failure_count = failure_count + 1 "
        "WHERE batch_id = ?"
    ),
    "skipped": (
        "UPDATE execution_batches SET skipped_count = skipped_count + 1 "
        "WHERE batch_id = ?"
    ),
    "error": (
        "UPDATE execution_batches SET error_count = error_count + 1 "
        "WHERE batch_id = ?"
    ),
    "preview": (
        "UPDATE execution_batches SET preview_count = preview_count + 1 "
        "WHERE batch_id = ?"
    ),
    "attention": (
        "UPDATE execution_batches SET attention_count = attention_count + 1 "
        "WHERE batch_id = ?"
    ),
}

# Reconciliación de lotes huérfanos. Las variantes son SQL completo: el filtro
# por antigüedad no se concatena en tiempo de ejecución.
_RECONCILE_ALL_SQL = (
    "UPDATE execution_batches "
    "SET status = 'error', "
    "interrupted = 1, "
    "finished_at = COALESCE(finished_at, ?) "
    "WHERE status = 'running'"
)
_RECONCILE_STALE_SQL = (
    "UPDATE execution_batches "
    "SET status = 'error', "
    "interrupted = 1, "
    "finished_at = COALESCE(finished_at, ?) "
    "WHERE status = 'running' "
    "AND created_at < ? "
    "AND NOT EXISTS ("
    "  SELECT 1 FROM execution_hosts h "
    "  WHERE h.batch_id = execution_batches.batch_id "
    "  AND h.created_at >= ?"
    ")"
)


def _default_db_path() -> str:
    """Ruta de SQLite resuelta en tiempo de ejecución (producción o instance/)."""
    return str(resolve_db_path())


def _now() -> str:
    return datetime.now(UTC).isoformat()


def _parse_datetime(value: str | None) -> datetime | None:
    if not value:
        return None
    try:
        return datetime.fromisoformat(value)
    except ValueError:
        return None


def _dumps_state(value: Any) -> str:
    """Serializa el estado de un host; ``None`` se guarda como cadena vacía."""
    if value is None:
        return ""
    if isinstance(value, str):
        return value
    try:
        return json.dumps(value, ensure_ascii=False, sort_keys=True)
    except (TypeError, ValueError):
        return str(value)


def _loads_state(value: str | None) -> Any:
    if not value:
        return None
    try:
        return json.loads(value)
    except (TypeError, ValueError):
        return value


class HostResult:
    """Resultado de un host dentro de un lote."""

    def __init__(
        self,
        id: int,
        batch_id: str,
        host: str,
        result: str,
        error: str = "",
        duration_ms: int = 0,
        before_state: Any = None,
        after_state: Any = None,
        password_hash: str = "",
        password_origin: str = "",
        created_at: str | None = None,
        reason_code: str = "",
        reason_detail: str = "",
        changed: bool | None = None,
        os: str = "",
        os_info: str = "",
        os_pretty: str = "",
        group_name: str = "",
        connection: str = "ssh",
    ):
        self.id = id
        self.batch_id = batch_id
        self.host = host
        self.result = result
        self.error = error
        self.duration_ms = int(duration_ms or 0)
        self.before_state = before_state
        self.after_state = after_state
        self.password_hash = password_hash
        self.password_origin = password_origin
        self.created_at = _parse_datetime(created_at)
        self.reason_code = reason_code or ""
        self.reason_detail = reason_detail or ""
        self.changed = changed
        self.os = os or os_info or os_pretty or ""
        self.os_info = os_info or os or os_pretty or ""
        self.os_pretty = os_pretty or os_info or os or ""
        self.group_name = group_name or ""
        self.connection = connection or "ssh"

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "batch_id": self.batch_id,
            "host": self.host,
            "result": self.result,
            "error": self.error,
            "duration_ms": self.duration_ms,
            "before_state": self.before_state,
            "after_state": self.after_state,
            "password_hash": self.password_hash,
            "password_origin": self.password_origin,
            "created_at": self.created_at.isoformat() if self.created_at else None,
            "reason_code": self.reason_code,
            "reason_detail": self.reason_detail,
            "changed": self.changed,
            "os": self.os,
            "os_info": self.os_info,
            "os_pretty": self.os_pretty,
            "group_name": self.group_name,
            "connection": self.connection,
        }


class ExecutionBatch:
    """Lote de ejecución con contadores agregados por resultado."""

    def __init__(
        self,
        id: int,
        batch_id: str,
        created_at: datetime | None,
        finished_at: datetime | None,
        operator: str,
        action: str,
        value: str,
        target: str,
        time_mode: str,
        ntp_policy: str,
        status: str,
        total_hosts: int = 0,
        success_count: int = 0,
        failure_count: int = 0,
        skipped_count: int = 0,
        error_count: int = 0,
        preview_count: int = 0,
        attention_count: int = 0,
        dry_run: bool = False,
        admin_user: str = "",
        password_origin: str = "",
        ntp_servers: list[str] | None = None,
        sync_rtc: bool = False,
        force: bool = False,
        local_fold: int | None = None,
        time_zone: str = "",
        task_id: str = "",
        min_free_gb: float | None = None,
        owner_user_id: int = 0,
        interrupted: bool = False,
    ):
        self.id = id
        self.batch_id = batch_id
        self.created_at = created_at
        self.finished_at = finished_at
        self.operator = operator
        self.action = action
        self.value = value
        self.target = target
        self.time_mode = time_mode
        self.ntp_policy = ntp_policy
        self.status = status
        self.total_hosts = int(total_hosts or 0)
        self.success_count = int(success_count or 0)
        self.failure_count = int(failure_count or 0)
        self.skipped_count = int(skipped_count or 0)
        self.error_count = int(error_count or 0)
        self.preview_count = int(preview_count or 0)
        self.attention_count = int(attention_count or 0)
        self.dry_run = bool(dry_run)
        self.admin_user = admin_user or ""
        self.password_origin = password_origin or ""
        self.ntp_servers = list(ntp_servers or [])
        self.sync_rtc = bool(sync_rtc)
        self.force = bool(force)
        self.local_fold = local_fold
        self.time_zone = time_zone or ""
        # Tarea del catálogo que lanzó el lote ("zona-todas", "hora", ...).
        self.task_id = task_id or ""
        # Umbral de espacio libre usado por la tarjeta APT (GiB).
        self.min_free_gb = float(min_free_gb) if min_free_gb is not None else None
        # Usuario que lanzó el lote: define quién ve su historial. ``0`` es
        # una fila antigua o desatendida sin dueño (solo visible en la vista
        # global de administración).
        self.owner_user_id = int(owner_user_id or 0)
        # El proceso murió con el lote en curso: el resultado remoto de los
        # hosts pendientes es desconocido. ``status`` sigue siendo ``error``
        # por compatibilidad; ``interrupted`` lo distingue de un fallo real.
        self.interrupted = bool(interrupted)

    @property
    def processed_count(self) -> int:
        return (
            self.success_count
            + self.failure_count
            + self.skipped_count
            + self.error_count
            + self.preview_count
            + self.attention_count
        )

    @property
    def duration_seconds(self) -> float | None:
        if not self.created_at or not self.finished_at:
            return None
        return round((self.finished_at - self.created_at).total_seconds(), 2)

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "batch_id": self.batch_id,
            "created_at": self.created_at.isoformat() if self.created_at else None,
            "finished_at": self.finished_at.isoformat() if self.finished_at else None,
            "operator": self.operator,
            "action": self.action,
            "value": self.value,
            "target": self.target,
            "time_mode": self.time_mode,
            "ntp_policy": self.ntp_policy,
            "status": self.status,
            "total_hosts": self.total_hosts,
            "success_count": self.success_count,
            "failure_count": self.failure_count,
            "skipped_count": self.skipped_count,
            "error_count": self.error_count,
            "preview_count": self.preview_count,
            "attention_count": self.attention_count,
            "processed_count": self.processed_count,
            "duration_seconds": self.duration_seconds,
            "dry_run": self.dry_run,
            "admin_user": self.admin_user,
            "password_origin": self.password_origin,
            "ntp_servers": self.ntp_servers,
            "sync_rtc": self.sync_rtc,
            "force": self.force,
            "local_fold": self.local_fold,
            "time_zone": self.time_zone,
            "task_id": self.task_id,
            "min_free_gb": self.min_free_gb,
            "owner_user_id": self.owner_user_id,
            "interrupted": self.interrupted,
        }

    # ------------------------------------------------------------------
    # Lectura
    # ------------------------------------------------------------------
    @staticmethod
    def init_db(db_path: str | None = None) -> None:
        """Crea o migra el esquema completo sin borrar datos existentes."""
        init_schema(db_path or _default_db_path())

    @staticmethod
    def get_batch(batch_id: str, db_path: str | None = None) -> ExecutionBatch | None:
        if db_path is None:
            db_path = _default_db_path()

        with get_connection(db_path) as conn:
            row = conn.execute(
                "SELECT * FROM execution_batches WHERE batch_id = ?",
                (batch_id,),
            ).fetchone()
        return _row_to_batch(row) if row else None

    @staticmethod
    def get_batches(
        limit: int = 50,
        offset: int = 0,
        db_path: str | None = None,
        owner_user_id: int | None = None,
    ) -> list[ExecutionBatch]:
        """Lotes ordenados del más reciente al más antiguo.

        ``owner_user_id`` acota el resultado al historial de ese usuario;
        ``None`` equivale a la vista global (solo administradores).
        """
        if db_path is None:
            db_path = _default_db_path()

        with get_connection(db_path) as conn:
            rows = conn.execute(
                """
                SELECT * FROM execution_batches
                WHERE (? IS NULL OR owner_user_id = ?)
                ORDER BY created_at DESC, id DESC
                LIMIT ? OFFSET ?
                """,
                (owner_user_id, owner_user_id, limit, offset),
            ).fetchall()
        return [_row_to_batch(row) for row in rows]

    @staticmethod
    def search_batches(
        *,
        limit: int = 25,
        offset: int = 0,
        db_path: str | None = None,
        owner_user_id: int | None = None,
        action: str = "",
        status: str = "",
        operator: str = "",
        date_from: str = "",
        date_to: str = "",
        query: str = "",
        exclude_running: bool = False,
    ) -> tuple[list[ExecutionBatch], int]:
        """Historial filtrado y paginado, junto al total de coincidencias.

        Los filtros son opcionales y se combinan con AND. ``date_from`` y
        ``date_to`` son fechas ISO ``AAAA-MM-DD`` inclusivas en UTC. ``query``
        busca por IP/host de cualquier resultado del lote, por el objetivo
        visible o por el identificador del lote.
        """
        if db_path is None:
            db_path = _default_db_path()

        clauses = ["(? IS NULL OR b.owner_user_id = ?)"]
        params: list[Any] = [owner_user_id, owner_user_id]
        if exclude_running:
            clauses.append("b.status != 'running'")
        if action:
            clauses.append("UPPER(b.action) = ?")
            params.append(str(action).strip().upper())
        if status:
            clauses.append("LOWER(b.status) = ?")
            params.append(str(status).strip().lower())
        if operator:
            clauses.append("b.operator = ?")
            params.append(str(operator).strip())
        if date_from:
            try:
                day_from = datetime.strptime(date_from, "%Y-%m-%d").date()
            except ValueError:
                day_from = None
            if day_from is not None:
                clauses.append("b.created_at >= ?")
                params.append(f"{day_from.isoformat()}T00:00:00")
        if date_to:
            try:
                day_to = datetime.strptime(date_to, "%Y-%m-%d").date()
            except ValueError:
                day_to = None
            if day_to is not None:
                clauses.append("b.created_at < ?")
                params.append(
                    f"{(day_to + timedelta(days=1)).isoformat()}T00:00:00"
                )
        needle = (query or "").strip().lower()
        if needle:
            clauses.append(
                "("
                "instr(lower(b.target), ?) > 0 "
                "OR instr(lower(b.batch_id), ?) > 0 "
                "OR EXISTS ("
                "SELECT 1 FROM execution_hosts h "
                "WHERE h.batch_id = b.batch_id "
                "AND instr(lower(h.host), ?) > 0"
                ")"
                ")"
            )
            params.extend([needle, needle, needle])
        where_sql = " AND ".join(clauses)
        safe_limit = max(1, int(limit))
        safe_offset = max(0, int(offset))
        with get_connection(db_path) as conn:
            total = int(
                conn.execute(
                    f"SELECT COUNT(*) FROM execution_batches b WHERE {where_sql}",
                    params,
                ).fetchone()[0]
            )
            rows = conn.execute(
                f"""
                SELECT b.* FROM execution_batches b
                WHERE {where_sql}
                ORDER BY b.created_at DESC, b.id DESC
                LIMIT ? OFFSET ?
                """,
                [*params, safe_limit, safe_offset],
            ).fetchall()
        return [_row_to_batch(row) for row in rows], total

    @staticmethod
    def history_facets(
        db_path: str | None = None, owner_user_id: int | None = None
    ) -> dict[str, list[str]]:
        """Valores distintos de operador y acción presentes en el historial."""
        if db_path is None:
            db_path = _default_db_path()
        scope = (owner_user_id, owner_user_id)
        with get_connection(db_path) as conn:
            operators = [
                str(row[0])
                for row in conn.execute(
                    "SELECT DISTINCT operator FROM execution_batches "
                    "WHERE (? IS NULL OR owner_user_id = ?) "
                    "AND operator != '' AND status != 'running' "
                    "ORDER BY operator COLLATE NOCASE",
                    scope,
                ).fetchall()
            ]
            actions = [
                str(row[0])
                for row in conn.execute(
                    "SELECT DISTINCT action FROM execution_batches "
                    "WHERE (? IS NULL OR owner_user_id = ?) "
                    "AND action != '' AND status != 'running' "
                    "ORDER BY action COLLATE NOCASE",
                    scope,
                ).fetchall()
            ]
        return {"operators": operators, "actions": actions}

    @staticmethod
    def get_latest_by_task(
        task_id: str,
        db_path: str | None = None,
        owner_user_id: int | None = None,
    ) -> ExecutionBatch | None:
        """Último lote lanzado por una tarea del catálogo.

        Los lotes anteriores a la migración v9 no guardan ``task_id``
        (queda como cadena vacía); en ese caso esta consulta no los
        encuentra, y el llamante puede recurrir al último lote global.
        ``owner_user_id`` limita la búsqueda al historial de ese usuario.
        """
        if not task_id:
            return None
        if db_path is None:
            db_path = _default_db_path()

        with get_connection(db_path) as conn:
            row = conn.execute(
                """
                SELECT * FROM execution_batches
                WHERE task_id = ?
                  AND (? IS NULL OR owner_user_id = ?)
                ORDER BY created_at DESC, id DESC
                LIMIT 1
                """,
                (task_id, owner_user_id, owner_user_id),
            ).fetchone()
        return _row_to_batch(row) if row else None

    @staticmethod
    def get_host_results(batch_id: str, db_path: str | None = None) -> list[HostResult]:
        if db_path is None:
            db_path = _default_db_path()

        with get_connection(db_path) as conn:
            rows = conn.execute(
                """
                SELECT * FROM execution_hosts
                WHERE batch_id = ?
                ORDER BY position ASC, id ASC
                """,
                (batch_id,),
            ).fetchall()
        return [_row_to_host_result(row) for row in rows]

    @staticmethod
    def get_duration_stats(batch_id: str, db_path: str | None = None) -> dict[str, Any]:
        """Latencia por host del lote (p50/p95/máximo) a partir de SQLite.

        Es la métrica de rendimiento que sobrevive a reinicios: no depende de
        la ventana en memoria de ``services.metrics``. Solo cuenta hosts con
        duración medida (> 0); las omisiones no aportan señal de latencia.
        """
        if db_path is None:
            db_path = _default_db_path()

        with get_connection(db_path) as conn:
            rows = conn.execute(
                "SELECT duration_ms FROM execution_hosts "
                "WHERE batch_id = ? AND duration_ms > 0",
                (batch_id,),
            ).fetchall()

        values = sorted(int(row["duration_ms"]) for row in rows)
        if not values:
            return {
                "count": 0,
                "avg_ms": 0,
                "p50_ms": 0,
                "p95_ms": 0,
                "max_ms": 0,
            }

        def _percentile(pct: float) -> int:
            index = max(0, math.ceil(pct / 100.0 * len(values)) - 1)
            return values[min(index, len(values) - 1)]

        return {
            "count": len(values),
            "avg_ms": round(sum(values) / len(values), 1),
            "p50_ms": _percentile(50),
            "p95_ms": _percentile(95),
            "max_ms": values[-1],
        }

    @staticmethod
    def recent_completed_durations(
        action: str | None = None,
        limit: int = 20,
        db_path: str | None = None,
    ) -> list[float]:
        """Duración total de los últimos lotes cerrados, en segundos.

        Sirve para estimar la espera de una tarea encolada. Se excluyen las
        vistas previas y los lotes cancelados o incompletos para no mezclar
        duraciones que no representan un trabajo completo.
        """
        if db_path is None:
            db_path = _default_db_path()

        sql = (
            "SELECT (julianday(finished_at) - julianday(created_at)) * 86400.0 "
            "AS seconds FROM execution_batches "
            "WHERE finished_at IS NOT NULL "
            "AND status IN ('success', 'partial', 'failure') "
        )
        params: list[Any] = []
        if action:
            sql += "AND action = ? "
            params.append(str(action).upper())
        sql += "ORDER BY finished_at DESC LIMIT ?"
        params.append(max(1, int(limit)))

        with get_connection(db_path) as conn:
            rows = conn.execute(sql, params).fetchall()

        durations: list[float] = []
        for row in rows:
            try:
                seconds = float(row["seconds"])
            except (TypeError, ValueError):
                continue
            if seconds > 0:
                durations.append(round(seconds, 2))
        return durations

    @staticmethod
    def get_stats(
        db_path: str | None = None, owner_user_id: int | None = None
    ) -> dict[str, Any]:
        """Estadísticas de lotes y hosts.

        Los contadores de éxito/fallo son solo de ejecuciones reales: los
        lotes simulados (``dry_run=1``) se agregan aparte para no presentar
        una simulación como un cambio aplicado. ``preview`` cuenta las
        inspecciones reales de solo lectura. Con ``owner_user_id`` las cifras
        se acotan al historial de ese usuario.
        """
        if db_path is None:
            db_path = _default_db_path()

        scope = (owner_user_id, owner_user_id)
        with get_connection(db_path) as conn:
            batches = int(
                conn.execute(
                    "SELECT COUNT(*) FROM execution_batches "
                    "WHERE (? IS NULL OR owner_user_id = ?)",
                    scope,
                ).fetchone()[0]
            )
            simulated_batches = int(
                conn.execute(
                    "SELECT COUNT(*) FROM execution_batches "
                    "WHERE dry_run = 1 AND status != 'preview' "
                    "AND (? IS NULL OR owner_user_id = ?)",
                    scope,
                ).fetchone()[0]
            )
            hosts = int(
                conn.execute(
                    "SELECT COUNT(*) FROM execution_hosts "
                    "WHERE batch_id IN ("
                    "SELECT batch_id FROM execution_batches "
                    "WHERE (? IS NULL OR owner_user_id = ?))",
                    scope,
                ).fetchone()[0]
            )
            rows = conn.execute(
                """
                SELECT b.status AS batch_status, b.dry_run AS dry_run,
                       h.result AS result, COUNT(*) AS total
                FROM execution_hosts h
                JOIN execution_batches b ON b.batch_id = h.batch_id
                WHERE (? IS NULL OR b.owner_user_id = ?)
                GROUP BY b.status, b.dry_run, h.result
                """,
                scope,
            ).fetchall()

        real = {
            row["result"]: int(row["total"])
            for row in rows
            if row["batch_status"] != "preview" and not row["dry_run"]
        }
        # Una vista previa es una inspección real aunque el lote se cree en
        # modo DRY_RUN; no debe contarse como cambio simulado. Sus fallos
        # tampoco contaminan los contadores de ejecuciones reales.
        preview = sum(int(row["total"]) for row in rows if row["result"] == "preview")
        simulated = sum(
            int(row["total"])
            for row in rows
            if row["batch_status"] != "preview"
            and row["dry_run"]
            and row["result"] != "preview"
        )
        return {
            "batches": batches,
            "simulated_batches": simulated_batches,
            "hosts": hosts,
            "success": real.get("success", 0),
            "failure": real.get("failure", 0),
            "skipped": real.get("skipped", 0),
            "error": real.get("error", 0),
            "attention": real.get("attention", 0),
            "preview": preview,
            "simulated": simulated,
        }

    # ------------------------------------------------------------------
    # Escritura
    # ------------------------------------------------------------------
    @staticmethod
    def create_batch(
        batch_id: str,
        operator: str,
        action: str,
        value: str,
        target: str,
        time_mode: str = "utc",
        ntp_policy: str = "keep",
        total_hosts: int = 0,
        status: str = "running",
        dry_run: bool = False,
        admin_user: str = "",
        password_origin: str = "",
        ntp_servers: list[str] | None = None,
        sync_rtc: bool = False,
        force: bool = False,
        local_fold: int | None = None,
        time_zone: str = "",
        task_id: str = "",
        min_free_gb: float | None = None,
        owner_user_id: int = 0,
        db_path: str | None = None,
    ) -> ExecutionBatch:
        if db_path is None:
            db_path = _default_db_path()
        if status not in BATCH_STATUSES:
            raise ValueError(f"Estado de lote no válido: {status}")

        with get_connection(db_path) as conn:
            conn.execute(
                """
                INSERT INTO execution_batches
                    (batch_id, created_at, operator, action, value, target,
                     time_mode, ntp_policy, status, total_hosts, dry_run,
                     admin_user, password_origin, ntp_servers, sync_rtc, force,
                     local_fold, time_zone, task_id, min_free_gb, owner_user_id)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    batch_id,
                    _now(),
                    operator,
                    action,
                    value,
                    target,
                    time_mode,
                    ntp_policy,
                    status,
                    int(total_hosts or 0),
                    1 if dry_run else 0,
                    admin_user or "",
                    password_origin or "",
                    json.dumps(list(ntp_servers or []), ensure_ascii=False),
                    1 if sync_rtc else 0,
                    1 if force else 0,
                    int(local_fold) if local_fold in (0, 1) else None,
                    time_zone or "",
                    task_id or "",
                    float(min_free_gb) if min_free_gb is not None else None,
                    int(owner_user_id or 0),
                ),
            )

        batch = ExecutionBatch.get_batch(batch_id, db_path=db_path)
        if batch is None:  # pragma: no cover - el INSERT acaba de ejecutarse
            raise RuntimeError(
                f"No se pudo recuperar el lote recién creado: {batch_id}"
            )
        return batch

    @staticmethod
    def add_host_result(
        batch_id: str,
        host: str,
        result: str,
        error: str = "",
        duration_ms: int = 0,
        before_state: Any = None,
        after_state: Any = None,
        password_hash: str = "",
        password_origin: str = "",
        position: int = 0,
        db_path: str | None = None,
        reason_code: str = "",
        reason_detail: str = "",
        changed: bool | None = None,
        os: str = "",
        os_info: str = "",
        os_pretty: str = "",
        group_name: str = "",
        connection: str = "ssh",
    ) -> HostResult:
        """Inserta el resultado de un host y actualiza el contador del lote.

        ``position`` es el orden del host dentro del lote. Si no se indica, se
        asigna el siguiente número disponible; los lotes en paralelo lo pasan
        explícitamente para no perder el orden de entrada.
        """
        if db_path is None:
            db_path = _default_db_path()
        if result not in HOST_RESULTS:
            raise ValueError(f"Resultado de host no válido: {result}")

        created_at = _now()
        update_counter_sql = _RESULT_UPDATE_SQL[result]

        with get_connection(db_path) as conn:
            if int(position or 0) <= 0:
                row = conn.execute(
                    "SELECT COALESCE(MAX(position), 0) + 1 "
                    "FROM execution_hosts WHERE batch_id = ?",
                    (batch_id,),
                ).fetchone()
                position = int(row[0])
            cursor = conn.execute(
                """
                INSERT INTO execution_hosts
                    (batch_id, host, result, error, duration_ms,
                     before_state, after_state, password_hash,
                     password_origin, position, created_at,
                     reason_code, reason_detail, changed,
                     os, os_info, os_pretty, group_name, connection)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?,
                        ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    batch_id,
                    host,
                    result,
                    error or "",
                    int(duration_ms or 0),
                    _dumps_state(before_state),
                    _dumps_state(after_state),
                    password_hash or "",
                    password_origin or "",
                    int(position),
                    created_at,
                    reason_code or "",
                    reason_detail or "",
                    (None if changed is None else (1 if changed else 0)),
                    (os or os_info or os_pretty or ""),
                    (os_info or os or os_pretty or ""),
                    (os_pretty or os_info or os or ""),
                    group_name or "",
                    connection or "ssh",
                ),
            )
            host_result_id = int(cursor.lastrowid or 0)
            conn.execute(update_counter_sql, (batch_id,))

        return HostResult(
            id=host_result_id,
            batch_id=batch_id,
            host=host,
            result=result,
            error=error or "",
            duration_ms=int(duration_ms or 0),
            before_state=before_state,
            after_state=after_state,
            password_hash=password_hash or "",
            password_origin=password_origin or "",
            created_at=created_at,
            reason_code=reason_code or "",
            reason_detail=reason_detail or "",
            changed=changed,
            os=os or "",
            os_info=os_info or "",
            os_pretty=os_pretty or "",
            group_name=group_name or "",
            connection=connection or "ssh",
        )

    @staticmethod
    def finish_batch(
        batch_id: str,
        status: str | None = None,
        total_hosts: int | None = None,
        db_path: str | None = None,
    ) -> ExecutionBatch | None:
        """Cierra el lote recalculando contadores y estado final."""
        if db_path is None:
            db_path = _default_db_path()

        with get_connection(db_path) as conn:
            row = conn.execute(
                """
                SELECT
                    COUNT(*) AS total,
                    COALESCE(SUM(CASE WHEN result = 'success' THEN 1 ELSE 0 END), 0)
                        AS success,
                    COALESCE(SUM(CASE WHEN result = 'failure' THEN 1 ELSE 0 END), 0)
                        AS failure,
                    COALESCE(SUM(CASE WHEN result = 'skipped' THEN 1 ELSE 0 END), 0)
                        AS skipped,
                    COALESCE(SUM(CASE WHEN result = 'error' THEN 1 ELSE 0 END), 0)
                        AS errors,
                    COALESCE(SUM(CASE WHEN result = 'preview' THEN 1 ELSE 0 END), 0)
                        AS preview,
                    COALESCE(SUM(CASE WHEN result = 'attention' THEN 1 ELSE 0 END), 0)
                        AS attention
                FROM execution_hosts
                WHERE batch_id = ?
                """,
                (batch_id,),
            ).fetchone()

            success = int(row["success"])
            failure = int(row["failure"])
            skipped = int(row["skipped"])
            errors = int(row["errors"])
            preview = int(row["preview"])
            attention = int(row["attention"])
            processed = success + failure + skipped + errors + preview + attention

            if status is None:
                status = _derive_status(
                    success,
                    failure,
                    skipped,
                    errors,
                    preview,
                    processed,
                    attention,
                )
            if status not in BATCH_STATUSES:
                raise ValueError(f"Estado de lote no válido: {status}")

            final_total = int(total_hosts) if total_hosts is not None else processed
            conn.execute(
                """
                UPDATE execution_batches SET
                    finished_at = ?,
                    status = ?,
                    total_hosts = ?,
                    success_count = ?,
                    failure_count = ?,
                    skipped_count = ?,
                    error_count = ?,
                    preview_count = ?,
                    attention_count = ?
                WHERE batch_id = ?
                """,
                (
                    _now(),
                    status,
                    final_total,
                    success,
                    failure,
                    skipped,
                    errors,
                    preview,
                    attention,
                    batch_id,
                ),
            )

        return ExecutionBatch.get_batch(batch_id, db_path=db_path)

    @staticmethod
    def reconcile_orphans(
        db_path: str | None = None, stale_minutes: int | None = None
    ) -> int:
        """Marca como error los lotes que quedaron ``running`` tras un reinicio.

        Los hilos de ejecución son daemon y el estado vive en memoria: si el
        proceso muere, el lote no puede cerrarse solo. Al arrancar se cierran
        los huérfanos para que el historial no muestre lotes eternamente en
        curso. Devuelve cuántos lotes se reconciliaron.

        Con ``stale_minutes`` solo se cierran lotes sin actividad reciente
        (ni resultados de host dentro de la ventana), para no matar un lote
        que otro worker está ejecutando.
        """
        if db_path is None:
            db_path = _default_db_path()

        params: list[Any] = [_now()]
        if stale_minutes is not None:
            cutoff = (
                datetime.now(UTC) - timedelta(minutes=max(1, int(stale_minutes)))
            ).isoformat()
            params.extend([cutoff, cutoff])
            update_sql = _RECONCILE_STALE_SQL
        else:
            update_sql = _RECONCILE_ALL_SQL

        with get_connection(db_path) as conn:
            cursor = conn.execute(update_sql, tuple(params))
            return int(cursor.rowcount or 0)

    @staticmethod
    def purge_old(days: int, db_path: str | None = None) -> int:
        """Elimina lotes (y sus hosts por cascada) anteriores a ``days``."""
        if db_path is None:
            db_path = _default_db_path()
        cutoff = (datetime.now(UTC) - timedelta(days=max(1, int(days)))).isoformat()
        with get_connection(db_path) as conn:
            cursor = conn.execute(
                "DELETE FROM execution_batches WHERE created_at < ?", (cutoff,)
            )
            return int(cursor.rowcount or 0)

    @staticmethod
    def latest_host_outcomes(db_path: str | None = None) -> dict[str, dict[str, Any]]:
        """Último resultado de ejecución por dirección de host.

        Solo lectura: alimenta el inventario con «última ejecución» sin
        ejecutar nada contra los equipos. Usa el ``id`` más alto de
        ``execution_hosts`` por host, que corresponde al resultado más
        reciente.
        """
        if db_path is None:
            db_path = _default_db_path()
        with get_connection(db_path) as conn:
            rows = conn.execute("""
                SELECT h.host, h.result, h.created_at
                FROM execution_hosts h
                JOIN (
                    SELECT host, MAX(id) AS last_id
                    FROM execution_hosts
                    GROUP BY host
                ) latest ON latest.last_id = h.id
                """).fetchall()
        return {
            str(row["host"]): {
                "last_result": row["result"],
                "last_run": row["created_at"],
            }
            for row in rows
        }

    @staticmethod
    def pending_reboot_hosts(
        db_path: str | None = None, owner_user_id: int | None = None
    ) -> list[dict[str, Any]]:
        """Hosts cuyo último estado explícito indica que requieren reinicio.

        Se recorre el historial de más reciente a más antiguo y se toma el
        primer ``after_state`` que contenga la clave ``reboot_required``. Así
        una actualización APT que marcó el reinicio sigue visible aunque
        después se ejecute otra tarea que no informe de esa clave, y un APT
        posterior sin reinicio pendiente lo limpia. Solo lectura.
        ``owner_user_id`` acota el resultado al historial de ese usuario.
        """
        if db_path is None:
            db_path = _default_db_path()
        with get_connection(db_path) as conn:
            rows = conn.execute(
                """
                SELECT h.host, h.result, h.created_at, h.after_state,
                       h.batch_id, b.action, b.operator, b.target
                FROM execution_hosts h
                LEFT JOIN execution_batches b ON b.batch_id = h.batch_id
                WHERE (? IS NULL OR b.owner_user_id = ?)
                ORDER BY h.id DESC
                """,
                (owner_user_id, owner_user_id),
            ).fetchall()
        seen: set[str] = set()
        pending: list[dict[str, Any]] = []
        for row in rows:
            host = str(row["host"])
            if host in seen:
                continue
            state = _loads_state(row["after_state"])
            if not isinstance(state, dict) or "reboot_required" not in state:
                continue
            seen.add(host)
            reboot_required = state.get("reboot_required")
            if isinstance(reboot_required, str):
                reboot_required = reboot_required.strip().lower() in {
                    "1",
                    "true",
                    "yes",
                    "si",
                    "sí",
                    "on",
                }
            if not reboot_required:
                continue
            pending.append(
                {
                    "host": host,
                    "result": row["result"],
                    "recorded_at": row["created_at"],
                    "batch_id": row["batch_id"] or "",
                    "action": row["action"] or "",
                    "operator": row["operator"] or "",
                    "target": row["target"] or "",
                    "pending_packages": state.get("pending", 0),
                }
            )
        return pending

    @staticmethod
    def export_history(
        db_path: str | None = None, owner_user_id: int | None = None
    ) -> list[dict[str, Any]]:
        """Serializa el historial (lotes y resultados por host).

        Se usa para exportar antes de un borrado y para la descarga desde la
        interfaz. No incluye el ``id`` interno de SQLite: el identificador
        estable es ``batch_id``. Las fechas ya son cadenas ISO en la base, así
        que el resultado es serializable con ``json`` sin conversiones.
        ``owner_user_id`` limita la exportación al historial de ese usuario.
        """
        if db_path is None:
            db_path = _default_db_path()
        scope = (owner_user_id, owner_user_id)
        with get_connection(db_path) as conn:
            batch_rows = conn.execute(
                """
                SELECT * FROM execution_batches
                WHERE (? IS NULL OR owner_user_id = ?)
                ORDER BY created_at ASC, id ASC
                """,
                scope,
            ).fetchall()
            host_rows = conn.execute(
                """
                SELECT * FROM execution_hosts
                WHERE batch_id IN (
                    SELECT batch_id FROM execution_batches
                    WHERE (? IS NULL OR owner_user_id = ?)
                )
                ORDER BY batch_id, position ASC, id ASC
                """,
                scope,
            ).fetchall()

        hosts_by_batch: dict[str, list[dict[str, Any]]] = {}
        for row in host_rows:
            data = dict(row)
            data.pop("id", None)
            batch_ref = data.pop("batch_id", "")
            hosts_by_batch.setdefault(batch_ref, []).append(data)

        history: list[dict[str, Any]] = []
        for row in batch_rows:
            data = dict(row)
            data.pop("id", None)
            data["hosts"] = hosts_by_batch.get(data.get("batch_id", ""), [])
            history.append(data)
        return history

    @staticmethod
    def backup_history(
        backup_dir: str | Path, db_path: str | None = None
    ) -> tuple[Path, int] | None:
        """Escribe una copia JSON del historial antes de un borrado.

        Devuelve ``(ruta, lotes)`` o ``None`` si no hay nada que guardar. La
        escritura es atómica (temporal + ``os.replace``) y el fichero queda en
        ``0600``: el historial contiene IPs, usuarios y estados de los equipos.
        """
        history = ExecutionBatch.export_history(db_path=db_path)
        if not history:
            return None

        directory = Path(backup_dir)
        directory.mkdir(parents=True, exist_ok=True)
        stamp = datetime.now(UTC).strftime("%Y%m%d-%H%M%S-%f")
        target = directory / f"historial-{stamp}.json"
        payload = {
            "generated_at": datetime.now(UTC).isoformat(timespec="seconds"),
            "source_db": str(db_path or _default_db_path()),
            "batches": history,
        }
        temporary = target.with_name(target.name + ".tmp")
        temporary.write_text(
            json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8"
        )
        os.chmod(temporary, 0o600)
        os.replace(temporary, target)
        return target, len(history)

    @staticmethod
    def delete_history(db_path: str | None = None) -> int:
        """Borra el historial de lotes terminados y sus resultados por host.

        Los lotes en curso se conservan siempre: borrarlos mientras un hilo
        los está ejecutando dejaría la operación sin registro. La eliminación
        de ``execution_hosts`` ocurre por la clave foránea ``ON DELETE
        CASCADE``. Devuelve el número de lotes eliminados.
        """
        if db_path is None:
            db_path = _default_db_path()
        with get_connection(db_path) as conn:
            cursor = conn.execute(
                "DELETE FROM execution_batches WHERE status != 'running'"
            )
            return int(cursor.rowcount or 0)


def _derive_status(
    success: int,
    failure: int,
    skipped: int,
    errors: int,
    preview: int,
    processed: int,
    attention: int = 0,
) -> str:
    """Calcula el estado global a partir de los resultados por host."""
    if preview > 0:
        return "preview"
    if processed > 0 and success == processed:
        return "success"
    if success > 0 or attention > 0:
        return "partial"
    # Un lote cuyos hosts no llegaron a procesarse (presupuesto agotado,
    # cancelación) es incompleto, no un fallo técnico de los hosts.
    if processed > 0 and skipped == processed:
        return "incomplete"
    if errors > 0 and failure == 0 and skipped == 0:
        return "error"
    return "failure"


def _row_to_batch(row) -> ExecutionBatch:
    return ExecutionBatch(
        id=row["id"],
        batch_id=row["batch_id"],
        created_at=_parse_datetime(row["created_at"]),
        finished_at=_parse_datetime(row["finished_at"]),
        operator=row["operator"],
        action=row["action"],
        value=row["value"],
        target=row["target"],
        time_mode=row["time_mode"],
        ntp_policy=row["ntp_policy"],
        status=row["status"],
        total_hosts=row["total_hosts"],
        success_count=row["success_count"],
        failure_count=row["failure_count"],
        skipped_count=row["skipped_count"],
        error_count=row["error_count"],
        preview_count=row["preview_count"],
        # sqlite3.Row no implementa .get(); se conserva la comprobación.
        attention_count=(
            row["attention_count"]
            if "attention_count" in row.keys()  # noqa: SIM118
            else 0
        ),
        dry_run=bool(row["dry_run"]),
        admin_user=row["admin_user"],
        password_origin=row["password_origin"],
        ntp_servers=json.loads(row["ntp_servers"] or "[]"),
        sync_rtc=bool(row["sync_rtc"]),
        force=bool(row["force"]),
        local_fold=row["local_fold"],
        time_zone=row["time_zone"],
        task_id=row["task_id"] if "task_id" in row.keys() else "",  # noqa: SIM118
        min_free_gb=(
            row["min_free_gb"]
            if "min_free_gb" in row.keys()  # noqa: SIM118
            and row["min_free_gb"] is not None
            else None
        ),
        owner_user_id=(
            row["owner_user_id"] if "owner_user_id" in row.keys() else 0  # noqa: SIM118
        ),
        interrupted=bool(
            row["interrupted"] if "interrupted" in row.keys() else 0  # noqa: SIM118
        ),
    )


def _row_to_host_result(row) -> HostResult:
    keys = set(row.keys()) if hasattr(row, "keys") else set()
    changed_raw = row["changed"] if "changed" in keys else None
    if changed_raw is None:
        changed = None
    else:
        changed = bool(changed_raw)
    return HostResult(
        id=row["id"],
        batch_id=row["batch_id"],
        host=row["host"],
        result=row["result"],
        error=row["error"],
        duration_ms=row["duration_ms"],
        before_state=_loads_state(row["before_state"]),
        after_state=_loads_state(row["after_state"]),
        password_hash=row["password_hash"],
        password_origin=row["password_origin"],
        created_at=row["created_at"],
        reason_code=(row["reason_code"] if "reason_code" in keys else ""),
        reason_detail=(row["reason_detail"] if "reason_detail" in keys else ""),
        changed=changed,
        os=(row["os"] if "os" in keys else ""),
        os_info=(row["os_info"] if "os_info" in keys else ""),
        os_pretty=(row["os_pretty"] if "os_pretty" in keys else ""),
        group_name=(row["group_name"] if "group_name" in keys else ""),
        connection=(row["connection"] if "connection" in keys else "ssh"),
    )
