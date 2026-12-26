"""Resúmenes y datos de ejemplo para la vista Estadísticas.

La vista ``/estadisticas`` comparte la misma presentación para los datos
reales del usuario y para un conjunto de ejemplo claramente marcado como
ficticio. Este módulo concentra el cálculo de porcentajes, la agrupación por
acción y el conjunto de ejemplo para que la plantilla y el informe PDF no
tengan que repetir esa lógica.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from typing import Any

from services.pdf_report import ACTION_LABELS

RESULT_ORDER = (
    ("success", "Correctas", "is-ok"),
    ("failure", "Fallidas", "is-danger"),
    ("error", "Con error", "is-danger"),
    ("skipped", "Omitidas", ""),
    ("attention", "Requieren atención", "is-warn"),
    ("preview", "Vistas previas", "is-info"),
    ("simulated", "Simuladas", "is-info"),
)

STATUS_SHORT_LABELS = {
    "success": "Correcta",
    "partial": "Parcial",
    "failure": "Fallida",
    "error": "Error",
    "preview": "Vista previa",
    "incomplete": "Incompleta",
    "cancelled": "Cancelada",
    "running": "En curso",
}

STATUS_CLASSES = {
    "success": "bg-success",
    "partial": "bg-warning text-dark",
    "failure": "bg-danger",
    "error": "bg-danger",
    "preview": "bg-info text-dark",
    "incomplete": "bg-warning text-dark",
    "cancelled": "bg-secondary",
    "running": "bg-info text-dark",
}

_STAT_KEYS = (
    "batches",
    "simulated_batches",
    "hosts",
    "success",
    "failure",
    "skipped",
    "error",
    "attention",
    "preview",
    "simulated",
)


def _value(source: Any, key: str, default: Any = None) -> Any:
    if isinstance(source, dict):
        return source.get(key, default)
    return getattr(source, key, default)


def _normalize_stats(stats: Any) -> dict[str, int]:
    normalized: dict[str, int] = {}
    for key in _STAT_KEYS:
        try:
            normalized[key] = int(_value(stats, key, 0) or 0)
        except (TypeError, ValueError):
            normalized[key] = 0
    return normalized


def build_statistics_context(stats: Any, batches: Any) -> dict[str, Any]:
    """Calcula los bloques que consume la plantilla de Estadísticas."""
    normalized = _normalize_stats(stats)
    batch_list = list(batches or [])
    total_hosts = normalized["hosts"]

    result_rows = []
    for key, label, css_class in RESULT_ORDER:
        value = normalized[key]
        percent = round(value * 100 / total_hosts, 1) if total_hosts else 0.0
        result_rows.append(
            {
                "key": key,
                "label": label,
                "value": value,
                "percent": percent,
                "class": css_class,
            }
        )

    real_processed = (
        normalized["success"]
        + normalized["failure"]
        + normalized["error"]
        + normalized["skipped"]
        + normalized["attention"]
    )
    success_rate = (
        round(normalized["success"] * 100 / real_processed, 1)
        if real_processed
        else 0.0
    )

    actions: dict[str, dict[str, Any]] = {}
    status_counts: dict[str, int] = {}
    for batch in batch_list:
        action = str(_value(batch, "action", "") or "")
        entry = actions.setdefault(
            action,
            {
                "action": action,
                "label": ACTION_LABELS.get(action, action or "Sin acción"),
                "batches": 0,
                "hosts": 0,
                "success": 0,
                "failure": 0,
                "error": 0,
                "attention": 0,
                "preview": 0,
                "skipped": 0,
            },
        )
        entry["batches"] += 1
        entry["hosts"] += int(_value(batch, "total_hosts", 0) or 0)
        entry["success"] += int(_value(batch, "success_count", 0) or 0)
        entry["failure"] += int(_value(batch, "failure_count", 0) or 0)
        entry["error"] += int(_value(batch, "error_count", 0) or 0)
        entry["attention"] += int(_value(batch, "attention_count", 0) or 0)
        entry["preview"] += int(_value(batch, "preview_count", 0) or 0)
        entry["skipped"] += int(_value(batch, "skipped_count", 0) or 0)

        status = str(_value(batch, "status", "") or "")
        status_counts[status] = status_counts.get(status, 0) + 1

    action_rows = []
    for entry in actions.values():
        denominator = (
            entry["success"] + entry["failure"] + entry["error"] + entry["attention"]
        )
        entry["success_rate"] = (
            round(entry["success"] * 100 / denominator, 1) if denominator else 0.0
        )
        action_rows.append(entry)
    action_rows.sort(key=lambda item: (-item["batches"], item["label"].lower()))

    status_rows = [
        {
            "status": status,
            "label": STATUS_SHORT_LABELS.get(status, status or "—"),
            "count": count,
            "class": STATUS_CLASSES.get(status, "bg-secondary"),
        }
        for status, count in sorted(
            status_counts.items(), key=lambda item: (-item[1], item[0])
        )
    ]

    recent_batches = []
    for batch in batch_list[:8]:
        status = str(_value(batch, "status", "") or "")
        action = str(_value(batch, "action", "") or "")
        batch_id = str(_value(batch, "batch_id", "") or "")
        recent_batches.append(
            {
                "batch_id": batch_id,
                "short_id": batch_id[:8],
                "created_at": _value(batch, "created_at"),
                "operator": str(_value(batch, "operator", "") or "—"),
                "action": action,
                "action_label": ACTION_LABELS.get(action, action or "—"),
                "target": str(_value(batch, "target", "") or "—"),
                "status": status,
                "status_label": STATUS_SHORT_LABELS.get(status, status or "—"),
                "status_class": STATUS_CLASSES.get(status, "bg-secondary"),
                "total_hosts": int(_value(batch, "total_hosts", 0) or 0),
                "success_count": int(_value(batch, "success_count", 0) or 0),
                "failure_count": int(_value(batch, "failure_count", 0) or 0),
                "error_count": int(_value(batch, "error_count", 0) or 0),
                "attention_count": int(_value(batch, "attention_count", 0) or 0),
                "preview_count": int(_value(batch, "preview_count", 0) or 0),
                "duration_seconds": _value(batch, "duration_seconds"),
                "dry_run": bool(_value(batch, "dry_run", False)),
            }
        )

    return {
        "stats": normalized,
        "result_rows": result_rows,
        "action_rows": action_rows,
        "status_rows": status_rows,
        "recent_batches": recent_batches,
        "success_rate": success_rate,
        "real_processed": real_processed,
        "has_data": bool(normalized["batches"] or normalized["hosts"]),
    }


def _example_batch(
    now: datetime,
    *,
    batch_id: str,
    days_ago: float,
    operator: str,
    action: str,
    value: str,
    target: str,
    status: str,
    results: list[str],
    task_id: str = "",
    dry_run: bool = False,
    minutes: int = 2,
    seconds: int = 17,
) -> SimpleNamespace:
    counts = {
        key: results.count(key)
        for key in ("success", "failure", "error", "skipped", "preview", "attention")
    }
    created = now - timedelta(days=days_ago)
    finished = created + timedelta(minutes=minutes, seconds=seconds)
    return SimpleNamespace(
        batch_id=batch_id,
        created_at=created,
        finished_at=finished,
        operator=operator,
        action=action,
        value=value,
        target=target,
        time_mode="utc",
        ntp_policy="sync" if action in {"TZ", "TIME"} else "keep",
        status=status,
        total_hosts=len(results),
        success_count=counts["success"],
        failure_count=counts["failure"],
        skipped_count=counts["skipped"],
        error_count=counts["error"],
        preview_count=counts["preview"],
        attention_count=counts["attention"],
        dry_run=dry_run,
        admin_user="demo.admin",
        password_origin="vault" if action == "PASSWORD" else "",
        task_id=task_id,
        owner_user_id=0,
        duration_seconds=round((finished - created).total_seconds(), 2),
    )


def _stats_from_batches(batches: list[SimpleNamespace]) -> dict[str, int]:
    stats = {key: 0 for key in _STAT_KEYS}
    stats["batches"] = len(batches)
    for batch in batches:
        stats["hosts"] += batch.total_hosts
        if batch.dry_run and batch.status != "preview":
            stats["simulated_batches"] += 1
        if batch.status != "preview" and not batch.dry_run:
            stats["success"] += batch.success_count
            stats["failure"] += batch.failure_count
            stats["skipped"] += batch.skipped_count
            stats["error"] += batch.error_count
            stats["attention"] += batch.attention_count
        stats["preview"] += batch.preview_count
        if batch.status != "preview" and batch.dry_run:
            stats["simulated"] += (
                batch.success_count
                + batch.failure_count
                + batch.skipped_count
                + batch.error_count
                + batch.attention_count
            )
    return stats


def example_statistics(
    now: datetime | None = None,
) -> tuple[dict[str, int], list[SimpleNamespace]]:
    """Conjunto ficticio y estable para mostrar cómo funciona la vista.

    Los lotes usan el prefijo ``demo-`` y operadores ``demo.*`` para que se
    reconozcan como ejemplo en cualquier captura o informe.
    """
    now = now or datetime.now(UTC)
    batches = [
        _example_batch(
            now,
            batch_id="demo-7f3a9c21",
            days_ago=1,
            operator="demo.maria",
            action="TZ",
            value="America/Caracas",
            target="10.99.10.0/24",
            status="success",
            results=["success"] * 6,
            task_id="zona-todas",
            minutes=2,
            seconds=41,
        ),
        _example_batch(
            now,
            batch_id="demo-2b8e4d10",
            days_ago=2,
            operator="demo.luis",
            action="APT",
            value="seguridad",
            target="10.99.20.0/24",
            status="partial",
            results=["success", "success", "success", "failure", "attention"],
            task_id="apt-upgrade",
            minutes=4,
            seconds=12,
        ),
        _example_batch(
            now,
            batch_id="demo-9c1f6a33",
            days_ago=3,
            operator="demo.maria",
            action="WALLPAPER",
            value="institucional",
            target="10.99.30.0/24",
            status="success",
            results=["success"] * 6,
            task_id="tapiz",
            minutes=1,
            seconds=58,
        ),
        _example_batch(
            now,
            batch_id="demo-4e7b2f85",
            days_ago=5,
            operator="demo.carla",
            action="FIREWALL",
            value="activar",
            target="10.99.40.0/24",
            status="failure",
            results=["failure"] * 4,
            task_id="firewall",
            minutes=3,
            seconds=5,
        ),
        _example_batch(
            now,
            batch_id="demo-6a0d8e47",
            days_ago=7,
            operator="demo.luis",
            action="TIME",
            value="2026-11-07 09:00",
            target="10.99.10.11-10.99.10.16",
            status="success",
            results=["success"] * 6,
            task_id="zona-todas",
            minutes=2,
            seconds=22,
        ),
        _example_batch(
            now,
            batch_id="demo-1d5c3b96",
            days_ago=9,
            operator="demo.maria",
            action="PASSWORD",
            value="soporte",
            target="10.99.20.0/24",
            status="error",
            results=["error", "error", "failure"],
            task_id="contrasena",
            minutes=1,
            seconds=34,
        ),
        _example_batch(
            now,
            batch_id="demo-8f2e7c54",
            days_ago=11,
            operator="demo.carla",
            action="APT",
            value="mantenimiento",
            target="10.99.30.0/24",
            status="preview",
            results=["preview"] * 6,
            task_id="apt-upgrade",
            dry_run=True,
            minutes=1,
            seconds=11,
        ),
        _example_batch(
            now,
            batch_id="demo-3a9d1f72",
            days_ago=13,
            operator="demo.luis",
            action="TZ",
            value="America/Caracas",
            target="10.99.10.0/24",
            status="success",
            results=["success"] * 6,
            task_id="zona-todas",
            dry_run=True,
            minutes=2,
            seconds=8,
        ),
        _example_batch(
            now,
            batch_id="demo-5c4b8a19",
            days_ago=15,
            operator="demo.maria",
            action="TZ",
            value="America/Caracas",
            target="10.99.20.0/24",
            status="cancelled",
            results=["success", "skipped", "skipped", "skipped"],
            task_id="zona-todas",
            minutes=0,
            seconds=49,
        ),
    ]
    return _stats_from_batches(batches), batches
