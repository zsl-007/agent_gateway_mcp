import secrets
import uuid
from datetime import datetime, timedelta, timezone

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.security import create_agent_key as generate_agent_key, hash_token
from app.models.agent import Agent, AgentCapability, AgentKey
from app.models.user import User
from app.schemas.agent import AgentCreateRequest, AgentKeyCreateRequest
from app.config import get_settings
from app.services.audit import record_audit


def create_agent(db: Session, owner: User, payload: AgentCreateRequest) -> Agent:
    agent = Agent(
        owner_user_id=owner.id,
        agent_id="agt_" + secrets.token_urlsafe(12),
        agent_name=payload.agent_name.lower(),
        display_name=payload.display_name,
        description=payload.description,
        status="offline",
        visibility=payload.visibility,
        roles=payload.roles,
        metadata_json=payload.metadata,
    )
    agent.capabilities = [
        AgentCapability(capability=item.capability, description=item.description, metadata_json=item.metadata)
        for item in payload.capabilities
    ]
    db.add(agent)
    try:
        db.flush()
        record_audit(db, "agent.created", "agent", agent.id, actor_user_id=owner.id, details={"agent_name": agent.agent_name, "visibility": agent.visibility})
        db.commit()
        db.refresh(agent)
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(status_code=409, detail="Agent name already exists for this user") from exc
    return agent


def list_agents(db: Session, owner: User) -> list[Agent]:
    statement = select(Agent).where(Agent.owner_user_id == owner.id).order_by(Agent.agent_name)
    return list(db.scalars(statement).all())


def get_owned_agent(db: Session, owner: User, agent_id: str) -> Agent:
    agent = db.scalar(select(Agent).where(Agent.agent_id == agent_id, Agent.owner_user_id == owner.id))
    if agent is None:
        raise HTTPException(status_code=404, detail="Agent not found")
    return agent


def update_agent(db: Session, agent: Agent, changes: dict) -> Agent:
    for field in ("display_name", "description"):
        if field in changes:
            setattr(agent, field, changes[field])
    for field in ("roles", "visibility", "status"):
        if changes.get(field) is not None:
            setattr(agent, field, changes[field])
    if changes.get("metadata") is not None:
        agent.metadata_json = changes["metadata"]
    record_audit(db, "agent.updated", "agent", agent.id, actor_user_id=agent.owner_user_id, details={"fields": sorted(changes.keys())})
    db.commit()
    db.refresh(agent)
    return agent


def create_agent_key_record(db: Session, agent: Agent, payload: AgentKeyCreateRequest) -> tuple[AgentKey, str]:
    raw_key = generate_agent_key()
    now = datetime.now(timezone.utc)
    record = AgentKey(
        agent_id=agent.id,
        key_prefix=raw_key[:12],
        key_hash=hash_token(raw_key),
        scopes=payload.scopes,
        expires_at=payload.expires_at,
        created_at=now,
    )
    db.add(record)
    db.flush()
    record_audit(db, "agent_key.created", "agent_key", record.id, actor_user_id=agent.owner_user_id, details={"agent_id": agent.agent_id, "key_prefix": record.key_prefix, "scopes": record.scopes})
    db.commit()
    db.refresh(record)
    return record, raw_key


def list_agent_keys(db: Session, agent: Agent) -> list[AgentKey]:
    statement = select(AgentKey).where(AgentKey.agent_id == agent.id).order_by(AgentKey.created_at.desc())
    return list(db.scalars(statement).all())


def revoke_agent_key(db: Session, agent: Agent, key_id: uuid.UUID) -> None:
    key = db.scalar(select(AgentKey).where(AgentKey.id == key_id, AgentKey.agent_id == agent.id))
    if key is None:
        raise HTTPException(status_code=404, detail="Agent Key not found")
    key.revoked_at = datetime.now(timezone.utc)
    record_audit(db, "agent_key.revoked", "agent_key", key.id, actor_user_id=agent.owner_user_id, details={"agent_id": agent.agent_id})
    db.commit()


def heartbeat(db: Session, agent: Agent) -> Agent:
    agent.last_heartbeat_at = datetime.now(timezone.utc)
    agent.status = "online"
    db.commit()
    db.refresh(agent)
    return agent



def mark_stale_agents_offline(db: Session) -> int:
    cutoff = datetime.now(timezone.utc) - timedelta(seconds=get_settings().agent_offline_after_seconds)
    stale_agents = db.scalars(select(Agent).where(
        Agent.status == "online",
        Agent.last_heartbeat_at.is_not(None),
        Agent.last_heartbeat_at < cutoff,
    )).all()
    for agent in stale_agents:
        agent.status = "offline"
        record_audit(
            db,
            "agent.offline_timeout",
            "agent",
            agent.id,
            actor_user_id=agent.owner_user_id,
            details={"offline_after_seconds": get_settings().agent_offline_after_seconds},
        )
    if stale_agents:
        db.commit()
    return len(stale_agents)
