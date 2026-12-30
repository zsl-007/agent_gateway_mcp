import uuid
from datetime import datetime, timezone

from fastapi import HTTPException
from sqlalchemy import and_, or_, select
from sqlalchemy.orm import Session

from app.models.agent import Agent
from app.models.permission import AgentPermission
from app.models.user import User
from app.schemas.permission import PermissionCreateRequest
from app.services.audit import record_audit


def create_permission(db: Session, owner: User, payload: PermissionCreateRequest) -> AgentPermission:
    target = db.scalar(select(Agent).where(
        Agent.agent_id == payload.target_agent_id,
        Agent.owner_user_id == owner.id,
    ))
    if target is None:
        raise HTTPException(status_code=404, detail="Target Agent not found")

    grantee_agent = None
    grantee_user_id = payload.grantee_user_id
    if payload.grantee_agent_id:
        grantee_agent = db.scalar(select(Agent).where(Agent.agent_id == payload.grantee_agent_id))
        if grantee_agent is None:
            raise HTTPException(status_code=404, detail="Grantee Agent not found")
        if grantee_user_id is not None and grantee_agent.owner_user_id != grantee_user_id:
            raise HTTPException(status_code=422, detail="Grantee Agent does not belong to grantee user")
        grantee_user_id = grantee_agent.owner_user_id
    if grantee_user_id is None:
        raise HTTPException(status_code=422, detail="A grantee user is required")

    duplicate_filter = AgentPermission.grantee_agent_id.is_(None) if grantee_agent is None else AgentPermission.grantee_agent_id == grantee_agent.id
    duplicate = db.scalar(select(AgentPermission).where(
        AgentPermission.target_agent_id == target.id,
        AgentPermission.grantee_user_id == grantee_user_id,
        duplicate_filter,
    ))
    if duplicate is not None:
        raise HTTPException(status_code=409, detail="An equivalent permission grant already exists")

    record = AgentPermission(
        owner_user_id=owner.id,
        target_agent_id=target.id,
        grantee_user_id=grantee_user_id,
        grantee_agent_id=grantee_agent.id if grantee_agent else None,
        permissions=payload.permissions,
        expires_at=payload.expires_at,
        status="active",
        created_at=datetime.now(timezone.utc),
    )
    db.add(record)
    try:
        db.flush()
        record_audit(db, "permission.created", "agent_permission", record.id, actor_user_id=owner.id, details={"target_agent_id": target.agent_id, "permissions": record.permissions})
        db.commit()
        db.refresh(record)
    except Exception as exc:
        db.rollback()
        raise HTTPException(status_code=409, detail="An equivalent permission grant already exists") from exc
    return record


def list_user_permissions(db: Session, user: User) -> list[AgentPermission]:
    return list(db.scalars(
        select(AgentPermission).where(
            or_(AgentPermission.owner_user_id == user.id, AgentPermission.grantee_user_id == user.id)
        ).order_by(AgentPermission.created_at.desc()).limit(500)
    ).all())


def revoke_permission(db: Session, owner: User, permission_id: uuid.UUID) -> None:
    record = db.scalar(select(AgentPermission).where(
        AgentPermission.id == permission_id,
        AgentPermission.owner_user_id == owner.id,
        AgentPermission.status == "active",
    ))
    if record is None:
        raise HTTPException(status_code=404, detail="Permission not found")
    record.status = "revoked"
    record.revoked_at = datetime.now(timezone.utc)
    record_audit(db, "permission.revoked", "agent_permission", record.id, actor_user_id=owner.id)
    db.commit()


def permission_granted(
    db: Session,
    target_agent: Agent,
    grantee_user_id: uuid.UUID,
    permission: str,
    grantee_agent_id: uuid.UUID | None = None,
) -> bool:
    now = datetime.now(timezone.utc)
    records = db.scalars(select(AgentPermission).where(
        AgentPermission.target_agent_id == target_agent.id,
        AgentPermission.owner_user_id == target_agent.owner_user_id,
        AgentPermission.grantee_user_id == grantee_user_id,
        AgentPermission.status == "active",
    )).all()
    for record in records:
        expiry = record.expires_at
        if expiry is not None and expiry.tzinfo is None:
            expiry = expiry.replace(tzinfo=timezone.utc)
        if expiry is not None and expiry <= now:
            continue
        if permission not in record.permissions:
            continue
        if record.grantee_agent_id is None or record.grantee_agent_id == grantee_agent_id:
            return True
    return False


def discover_agents(db: Session, requester: Agent, query: str | None, capability: str | None, limit: int) -> list[Agent]:
    candidates = db.scalars(
        select(Agent).where(Agent.status != "disabled").order_by(Agent.agent_name).limit(500)
    ).all()
    visible = []
    for candidate in candidates:
        allowed = candidate.owner_user_id == requester.owner_user_id
        if not allowed and candidate.visibility == "public":
            allowed = True
        if not allowed:
            allowed = permission_granted(db, candidate, requester.owner_user_id, "agent:discover", requester.id)
        if not allowed:
            continue
        if query and query.lower() not in (candidate.agent_name + " " + (candidate.display_name or "") + " " + (candidate.description or "")).lower():
            continue
        if capability:
            caps = {item.capability for item in candidate.capabilities}
            if capability not in caps:
                continue
        visible.append(candidate)
        if len(visible) >= limit:
            break
    return visible
