from datetime import datetime, timezone
from uuid import UUID

from sqlalchemy.orm import Session

from app.models.audit import AuditLog


def record_audit(
    db: Session,
    action: str,
    resource_type: str,
    resource_id: str | UUID | None = None,
    *,
    actor_user_id: UUID | None = None,
    actor_agent_id: UUID | None = None,
    details: dict | None = None,
) -> None:
    db.add(AuditLog(
        actor_user_id=actor_user_id,
        actor_agent_id=actor_agent_id,
        action=action,
        resource_type=resource_type,
        resource_id=str(resource_id) if resource_id is not None else None,
        details=details or {},
        created_at=datetime.now(timezone.utc),
    ))
