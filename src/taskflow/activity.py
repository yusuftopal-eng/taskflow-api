from typing import Any

from sqlalchemy.orm import Session

from .models import Activity


def record(
    db: Session,
    *,
    workspace_id: str,
    actor_id: str | None,
    action: str,
    entity_type: str,
    entity_id: str,
    changes: dict[str, Any] | None = None,
) -> None:
    db.add(
        Activity(
            workspace_id=workspace_id,
            actor_id=actor_id,
            action=action,
            entity_type=entity_type,
            entity_id=entity_id,
            changes=changes or {},
        )
    )


def diff(before: dict[str, Any], after: dict[str, Any]) -> dict[str, dict[str, Any]]:
    """Field-level changes as {field: {"from": old, "to": new}}, JSON-friendly."""
    out: dict[str, dict[str, Any]] = {}
    for key, new in after.items():
        old = before.get(key)
        if old != new:
            out[key] = {"from": _json(old), "to": _json(new)}
    return out


def _json(value: Any) -> Any:
    if hasattr(value, "isoformat"):
        return value.isoformat()
    if hasattr(value, "value"):
        return value.value
    return value
