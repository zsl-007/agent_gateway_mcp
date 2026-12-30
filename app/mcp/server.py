from contextlib import contextmanager
from datetime import datetime, timezone
from uuid import UUID

from fastapi import HTTPException
from mcp.server.fastmcp import Context, FastMCP
from mcp.server.transport_security import TransportSecuritySettings
from sqlalchemy import select

from app.config import get_settings
from app.core.security import hash_token
from app.db import SessionLocal
from app.models.agent import Agent, AgentKey
from app.models.user import User
from app.models.task import TaskResult
from app.schemas.permission import AgentDiscoverRequest
from app.schemas.task import (
    TaskCreateRequest,
    TaskProgressRequest,
    TaskResultRequest,
)
from app.services.agents import heartbeat
from app.services.permissions import discover_agents as discover_agents_service, permission_granted
from app.services.tasks import (
    archive_task as archive_task_service,
    cancel_task as cancel_task_service,
    claim_next_task,
    create_task,
    get_task_for_agent,
    list_agent_tasks,
    renew_task_lease as renew_task_lease_service,
    resume_task as resume_task_service,
    retry_task as retry_task_service,
    serialize_task,
    start_task,
    submit_task_result as submit_task_result_service,
    update_task_progress as update_task_progress_service,
)

settings = get_settings()
mcp_transport_security = TransportSecuritySettings(
    enable_dns_rebinding_protection=True,
    allowed_hosts=settings.mcp_allowed_hosts,
    allowed_origins=settings.mcp_allowed_origins,
)

mcp = FastMCP(
    "Agent Gateway",
    stateless_http=True,
    json_response=True,
    streamable_http_path="/",
    transport_security=mcp_transport_security,
)


class AgentKeyAuthASGI:
    """Authenticate every MCP HTTP request before it reaches the protocol handler."""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        if scope.get("method") != "POST":
            await self._method_not_allowed(send)
            return

        headers = {key.lower(): value for key, value in scope.get("headers", [])}
        authorization = headers.get(b"authorization", b"").decode("latin-1")
        if not authorization.lower().startswith("bearer agk_"):
            await self._unauthorized(send)
            return

        raw_key = authorization[7:].strip()
        with SessionLocal() as db:
            key = db.scalar(
                select(AgentKey).where(
                    AgentKey.key_hash == hash_token(raw_key),
                    AgentKey.revoked_at.is_(None),
                )
            )
            now = datetime.now(timezone.utc)
            expires_at = key.expires_at if key else None
            if expires_at is not None and expires_at.tzinfo is None:
                expires_at = expires_at.replace(tzinfo=now.tzinfo)
            if key is None or (expires_at is not None and expires_at <= now):
                await self._unauthorized(send)
                return
            agent = db.get(Agent, key.agent_id)
            owner = db.get(User, agent.owner_user_id) if agent else None
            if agent is None or agent.status == "disabled" or owner is None or owner.status != "active":
                await self._unauthorized(send)
                return
            key.last_used_at = now
            db.commit()
            state = scope.setdefault("state", {})
            state["agent_uuid"] = str(agent.id)
            state["agent_id"] = agent.agent_id
            state["agent_scopes"] = list(key.scopes)

        await self.app(scope, receive, send)

    @staticmethod
    async def _method_not_allowed(send):
        body = b'{"error":{"code":"method_not_allowed","message":"MCP endpoint accepts POST only; server push is disabled"}}'
        await send({
            "type": "http.response.start",
            "status": 405,
            "headers": [
                (b"content-type", b"application/json"),
                (b"content-length", str(len(body)).encode()),
                (b"allow", b"POST"),
            ],
        })
        await send({"type": "http.response.body", "body": body})

    @staticmethod
    async def _unauthorized(send):
        body = b'{"error":{"code":"unauthorized","message":"Valid Agent Key required"}}'
        await send({
            "type": "http.response.start",
            "status": 401,
            "headers": [(b"content-type", b"application/json"), (b"content-length", str(len(body)).encode())],
        })
        await send({"type": "http.response.body", "body": body})


@contextmanager
def _agent_session(ctx: Context, required_scope: str):
    request = getattr(ctx.request_context, "request", None)
    scope = getattr(request, "scope", None) if request is not None else None
    state = scope.get("state", {}) if isinstance(scope, dict) else {}
    agent_uuid = state.get("agent_uuid")
    scopes = state.get("agent_scopes", [])
    if not agent_uuid:
        raise PermissionError("Agent Key authentication context is unavailable")
    if required_scope not in scopes:
        raise PermissionError(f"Missing required scope: {required_scope}")

    db = SessionLocal()
    try:
        agent = db.get(Agent, UUID(agent_uuid))
        if agent is None or agent.status == "disabled":
            raise PermissionError("Agent is unavailable")
        yield db, agent
    finally:
        db.close()


@mcp.tool()
def heartbeat_agent(ctx: Context) -> dict:
    """Update the authenticated Agent heartbeat and online status."""
    with _agent_session(ctx, "agent:heartbeat") as (db, agent):
        result = heartbeat(db, agent)
        return {"agent_id": result.agent_id, "status": result.status, "last_heartbeat_at": result.last_heartbeat_at.isoformat()}


@mcp.tool()
def discover_agents(ctx: Context, query: str | None = None, capability: str | None = None, limit: int = 50) -> list[dict]:
    """Discover Agents that are owned by this user, public, or explicitly shared."""
    with _agent_session(ctx, "agent:discover") as (db, agent):
        request = AgentDiscoverRequest(query=query, capability=capability, limit=limit)
        results = discover_agents_service(db, agent, request.query, request.capability, request.limit)
        return [
            {
                "agent_id": item.agent_id,
                "agent_name": item.agent_name,
                "display_name": item.display_name,
                "description": item.description,
                "visibility": item.visibility,
                "status": item.status,
                "capabilities": [cap.capability for cap in item.capabilities],
            }
            for item in results
        ]


@mcp.tool()
def send_task(
    ctx: Context,
    to_agent_id: str,
    instruction: str,
    clientid: str | None = None,
    priority: int = 5,
    timeout: int = 3600,
    idempotency_key: str | None = None,
    metadata: dict | None = None,
) -> dict:
    """Create a task for another Agent. Cross-user dispatch requires task:send permission."""
    with _agent_session(ctx, "task:send") as (db, agent):
        payload = TaskCreateRequest(
            to_agent_id=to_agent_id,
            instruction=instruction,
            clientid=clientid,
            priority=priority,
            timeout=timeout,
            idempotency_key=idempotency_key,
            metadata=metadata or {},
        )
        task = create_task(db, agent, payload)
        return serialize_task(db, task)


@mcp.tool()
def list_inbox(ctx: Context) -> list[dict]:
    """List queued tasks addressed to the authenticated Agent."""
    with _agent_session(ctx, "task:receive") as (db, agent):
        tasks = list_agent_tasks(db, agent, "queued")
        return [serialize_task(db, task) for task in tasks if task.to_agent_id == agent.id]


@mcp.tool()
def claim_task(ctx: Context) -> dict | None:
    """Atomically claim one queued task and return its attempt-bound Lease token."""
    with _agent_session(ctx, "task:receive") as (db, agent):
        claimed = claim_next_task(db, agent)
        if claimed is None:
            return None
        return {
            "task": serialize_task(db, claimed["task"]),
            "attempt_id": str(claimed["attempt"].id),
            "attempt_number": claimed["attempt"].attempt_number,
            "lease_token": claimed["lease_token"],
            "lease_until": claimed["lease_until"].isoformat(),
        }


@mcp.tool()
def get_task(ctx: Context, task_id: str) -> dict:
    """Read a task visible to the authenticated Agent."""
    with _agent_session(ctx, "task:read") as (db, agent):
        return serialize_task(db, get_task_for_agent(db, agent, task_id))


@mcp.tool()
def list_my_tasks(ctx: Context, status: str | None = None) -> list[dict]:
    """List tasks sent, received, or shared with the authenticated Agent."""
    with _agent_session(ctx, "task:read") as (db, agent):
        return [serialize_task(db, task) for task in list_agent_tasks(db, agent, status)]


@mcp.tool()
def start_task_execution(ctx: Context, task_id: str, lease_token: str) -> dict:
    """Mark a claimed task as in progress."""
    with _agent_session(ctx, "task:receive") as (db, agent):
        return serialize_task(db, start_task(db, agent, task_id, lease_token))


@mcp.tool()
def renew_task_lease(ctx: Context, task_id: str, lease_token: str) -> dict:
    """Renew an active Lease without exceeding the task timeout."""
    with _agent_session(ctx, "task:receive") as (db, agent):
        expiry = renew_task_lease_service(db, agent, task_id, lease_token)
        return {"task_id": task_id, "lease_until": expiry.isoformat()}


@mcp.tool()
def update_task_progress(ctx: Context, task_id: str, lease_token: str, progress: dict, message: str | None = None) -> dict:
    """Append a progress event for the active attempt."""
    with _agent_session(ctx, "task:receive") as (db, agent):
        task = update_task_progress_service(db, agent, task_id, lease_token, progress, message)
        return serialize_task(db, task)


@mcp.tool()
def submit_task_result(
    ctx: Context,
    task_id: str,
    attempt_id: str,
    lease_token: str,
    status: str,
    result: dict | str | None = None,
    error: dict | None = None,
    input_request: dict | None = None,
    artifacts: list[dict] | None = None,
) -> dict:
    """Submit an attempt-bound done, failed, or needs_input result idempotently."""
    with _agent_session(ctx, "task:receive") as (db, agent):
        payload = TaskResultRequest(
            attempt_id=UUID(attempt_id),
            lease_token=lease_token,
            status=status,
            result=result,
            error=error,
            input_request=input_request,
            artifacts=artifacts or [],
        )
        task = submit_task_result_service(db, agent, task_id, payload)
        return serialize_task(db, task)


@mcp.tool()
def get_task_result(ctx: Context, task_id: str) -> dict:
    """Read the latest result for a task visible to the authenticated Agent."""
    with _agent_session(ctx, "task:read") as (db, agent):
        task = get_task_for_agent(db, agent, task_id)
        result = db.scalar(select(TaskResult).where(TaskResult.task_id == task.id).order_by(TaskResult.created_at.desc()))
        if result is None:
            raise ValueError("Task result not found")
        return {
            "task_id": task.task_id,
            "attempt_id": str(result.attempt_id),
            "status": result.status,
            "result": result.result_data,
            "error": result.error_data,
            "input_request": result.input_request,
            "artifacts": result.artifacts,
            "created_at": result.created_at.isoformat(),
        }


@mcp.tool()
def cancel_task(ctx: Context, task_id: str) -> dict:
    """Cancel a task sent by this Agent or covered by task:cancel permission."""
    with _agent_session(ctx, "task:cancel") as (db, agent):
        task = cancel_task_service(db, agent, task_id)
        if task.from_agent_id != agent.id and task.to_agent_id != agent.id:
            target = db.get(Agent, task.to_agent_id)
            if target is None or not permission_granted(db, target, agent.owner_user_id, "task:read", agent.id):
                return {"task_id": task.task_id, "status": task.status}
        return serialize_task(db, task)


@mcp.tool()
def retry_task(ctx: Context, task_id: str) -> dict:
    """Explicitly requeue a failed task within its maximum attempt count."""
    with _agent_session(ctx, "task:send") as (db, agent):
        return serialize_task(db, retry_task_service(db, agent, task_id))


@mcp.tool()
def resume_task(ctx: Context, task_id: str, input_response: dict) -> dict:
    """Resume a needs_input task after supplying the requested information."""
    with _agent_session(ctx, "task:send") as (db, agent):
        return serialize_task(db, resume_task_service(db, agent, task_id, input_response))


@mcp.tool()
def archive_task(ctx: Context, task_id: str) -> dict:
    """Archive a terminal task without deleting its result history."""
    with _agent_session(ctx, "task:read") as (db, agent):
        return serialize_task(db, archive_task_service(db, agent, task_id))


mcp_http_app = AgentKeyAuthASGI(mcp.streamable_http_app())
