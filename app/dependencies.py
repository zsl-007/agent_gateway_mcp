from datetime import datetime, timezone
from typing import Annotated, Callable

from fastapi import Depends, HTTPException, Request, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.security import hash_token
from app.db import get_db
from app.models.agent import Agent, AgentKey
from app.models.user import User, UserSession

DbSession = Annotated[Session, Depends(get_db)]


def _utc(value: datetime | None) -> datetime | None:
    if value is not None and value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value


def get_current_user(request: Request, db: DbSession) -> User:
    token = request.cookies.get("ag_session")
    if not token:
        authorization = request.headers.get("authorization", "")
        if authorization.lower().startswith("bearer "):
            token = authorization[7:].strip()
    if not token:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Authentication required")

    session = db.scalar(
        select(UserSession).where(
            UserSession.token_hash == hash_token(token),
            UserSession.revoked_at.is_(None),
        )
    )
    now = datetime.now(timezone.utc)
    if session is None or _utc(session.expires_at) <= now:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid or expired session")

    user = db.get(User, session.user_id)
    if user is None or user.status != "active":
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="User is unavailable")
    return user


def get_current_agent(request: Request, db: DbSession) -> Agent:
    authorization = request.headers.get("authorization", "")
    if not authorization.lower().startswith("bearer agk_"):
        raise HTTPException(status_code=401, detail="Agent Key required")
    raw_key = authorization[7:].strip()
    key = db.scalar(
        select(AgentKey).where(AgentKey.key_hash == hash_token(raw_key), AgentKey.revoked_at.is_(None))
    )
    now = datetime.now(timezone.utc)
    if key is None or (_utc(key.expires_at) is not None and _utc(key.expires_at) <= now):
        raise HTTPException(status_code=401, detail="Invalid or expired Agent Key")
    agent = db.get(Agent, key.agent_id)
    owner = db.get(User, agent.owner_user_id) if agent else None
    if agent is None or agent.status == "disabled" or owner is None or owner.status != "active":
        raise HTTPException(status_code=401, detail="Agent is unavailable")
    key.last_used_at = now
    db.commit()
    request.state.agent_scopes = key.scopes
    return agent


def require_agent_scope(scope: str) -> Callable:
    def dependency(
        request: Request, agent: Annotated[Agent, Depends(get_current_agent)]
    ) -> Agent:
        scopes = getattr(request.state, "agent_scopes", [])
        if scope not in scopes:
            raise HTTPException(status_code=403, detail=f"Missing required scope: {scope}")
        return agent

    return dependency


CurrentUser = Annotated[User, Depends(get_current_user)]
CurrentAgent = Annotated[Agent, Depends(get_current_agent)]
