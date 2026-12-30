import uuid

from fastapi import APIRouter, Depends, HTTPException

from app.dependencies import CurrentUser, DbSession, require_agent_scope
from app.models.agent import Agent
from app.schemas.permission import AgentDiscoverRequest
from app.services.permissions import discover_agents
from app.schemas.agent import (
    AgentCreateRequest,
    AgentKeyCreateRequest,
    AgentKeyCreatedResponse,
    AgentKeyResponse,
    AgentResponse,
    AgentUpdateRequest,
)
from app.services.agents import (
    create_agent,
    create_agent_key_record,
    get_owned_agent,
    heartbeat,
    list_agent_keys,
    list_agents,
    revoke_agent_key,
    update_agent,
)

router = APIRouter(prefix="/agents", tags=["agents"])


@router.post("", response_model=AgentResponse, status_code=201)
def create(payload: AgentCreateRequest, user: CurrentUser, db: DbSession) -> Agent:
    allowed_roles = {"client", "worker"}
    if not payload.roles or not set(payload.roles).issubset(allowed_roles):
        raise HTTPException(status_code=422, detail="roles must contain client and/or worker")
    return create_agent(db, user, payload)


@router.get("", response_model=list[AgentResponse])
def list_mine(user: CurrentUser, db: DbSession) -> list[Agent]:
    return list_agents(db, user)


@router.post("/discover", response_model=list[AgentResponse])
def discover(
    payload: AgentDiscoverRequest,
    db: DbSession,
    agent: Agent = Depends(require_agent_scope("agent:discover")),
) -> list[Agent]:
    return discover_agents(db, agent, payload.query, payload.capability, payload.limit)


@router.get("/{agent_id}", response_model=AgentResponse)
def detail(agent_id: str, user: CurrentUser, db: DbSession) -> Agent:
    return get_owned_agent(db, user, agent_id)


@router.patch("/{agent_id}", response_model=AgentResponse)
def update(
    agent_id: str, payload: AgentUpdateRequest, user: CurrentUser, db: DbSession
) -> Agent:
    agent = get_owned_agent(db, user, agent_id)
    return update_agent(db, agent, payload.model_dump(exclude_unset=True))


@router.post("/{agent_id}/keys", response_model=AgentKeyCreatedResponse, status_code=201)
def create_key(
    agent_id: str, payload: AgentKeyCreateRequest, user: CurrentUser, db: DbSession
) -> AgentKeyCreatedResponse:
    agent = get_owned_agent(db, user, agent_id)
    record, raw_key = create_agent_key_record(db, agent, payload)
    return AgentKeyCreatedResponse(
        key_id=record.id,
        agent_id=agent.agent_id,
        key=raw_key,
        key_prefix=record.key_prefix,
        scopes=record.scopes,
        expires_at=record.expires_at,
    )


@router.get("/{agent_id}/keys", response_model=list[AgentKeyResponse])
def list_keys(agent_id: str, user: CurrentUser, db: DbSession) -> list[AgentKeyResponse]:
    agent = get_owned_agent(db, user, agent_id)
    return [
        AgentKeyResponse(
            key_id=item.id,
            key_prefix=item.key_prefix,
            scopes=item.scopes,
            expires_at=item.expires_at,
            revoked_at=item.revoked_at,
            last_used_at=item.last_used_at,
            created_at=item.created_at,
        )
        for item in list_agent_keys(db, agent)
    ]


@router.delete("/{agent_id}/keys/{key_id}", status_code=204)
def delete_key(agent_id: str, key_id: uuid.UUID, user: CurrentUser, db: DbSession) -> None:
    agent = get_owned_agent(db, user, agent_id)
    revoke_agent_key(db, agent, key_id)


@router.post("/{agent_id}/heartbeat", response_model=AgentResponse)
def agent_heartbeat(
    agent_id: str, db: DbSession, agent: Agent = Depends(require_agent_scope("agent:heartbeat"))
) -> Agent:
    if agent.agent_id != agent_id:
        raise HTTPException(status_code=403, detail="Agent Key does not match path Agent")
    return heartbeat(db, agent)
