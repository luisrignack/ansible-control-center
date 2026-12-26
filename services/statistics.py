"""Resúmenes para la vista Estadísticas.

Este módulo concentra el cálculo de porcentajes y la agrupación por acción
para que la plantilla y el informe PDF no tengan que repetir esa lógica.
"""

from __future__ import annotations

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
