import uuid

from fastapi import APIRouter, HTTPException, Query
from sqlalchemy import func, or_, select

from app.dependencies import CurrentUser, DbSession
from app.models.agent import Agent
from app.models.audit import AuditLog
from app.models.task import Task, TaskEvent
from app.models.user import User
from app.services.tasks import serialize_task, cancel_task as cancel_task_service, retry_task as retry_task_service, archive_task as archive_task_service
from app.services.audit import record_audit

router = APIRouter(prefix="/admin", tags=["management"])


def _owned_agent_ids(db: DbSession, user: User) -> list[uuid.UUID]:
    if user.system_role == "admin":
        return []
    return list(db.scalars(select(Agent.id).where(Agent.owner_user_id == user.id)).all())


def _require_admin(user: User) -> None:
    if user.system_role != "admin":
        raise HTTPException(status_code=403, detail="System administrator role required")


@router.get("/overview")
def overview(user: CurrentUser, db: DbSession) -> dict:
    agent_ids = _owned_agent_ids(db, user)
    agent_filter = True if user.system_role == "admin" else Agent.owner_user_id == user.id
    task_filter = True if user.system_role == "admin" else or_(
        Task.tenant_id == user.id,
        Task.from_agent_id.in_(agent_ids) if agent_ids else False,
        Task.to_agent_id.in_(agent_ids) if agent_ids else False,
    )
    agents_total = db.scalar(select(func.count()).select_from(Agent).where(agent_filter)) or 0
    agents_online = db.scalar(select(func.count()).select_from(Agent).where(agent_filter, Agent.status == "online")) or 0
    tasks_total = db.scalar(select(func.count()).select_from(Task).where(task_filter)) or 0
    queued = db.scalar(select(func.count()).select_from(Task).where(task_filter, Task.status == "queued")) or 0
    in_progress = db.scalar(
        select(func.count()).select_from(Task).where(task_filter, Task.status.in_(["claimed", "in_progress"]))
    ) or 0
    return {
        "agents_total": agents_total,
        "agents_online": agents_online,
        "tasks_total": tasks_total,
        "tasks_queued": queued,
        "tasks_in_progress": in_progress,
        "system_role": user.system_role,
    }


@router.get("/tasks")
def list_tasks(
    user: CurrentUser,
    db: DbSession,
    status: str | None = Query(default=None),
    limit: int = Query(default=100, ge=1, le=500),
) -> list[dict]:
    agent_ids = _owned_agent_ids(db, user)
    if user.system_role == "admin":
        statement = select(Task)
    else:
        visibility = [Task.tenant_id == user.id]
        if agent_ids:
            visibility.extend([Task.from_agent_id.in_(agent_ids), Task.to_agent_id.in_(agent_ids)])
        statement = select(Task).where(or_(*visibility))
    if status:
        statement = statement.where(Task.status == status)
    tasks = db.scalars(statement.order_by(Task.created_at.desc()).limit(limit)).all()
    return [serialize_task(db, task) for task in tasks]


@router.get("/events")
def list_events(user: CurrentUser, db: DbSession, limit: int = Query(default=100, ge=1, le=500)) -> list[dict]:
    agent_ids = _owned_agent_ids(db, user)
    statement = select(TaskEvent).join(Task, TaskEvent.task_id == Task.id)
    if user.system_role != "admin":
        visibility = [Task.tenant_id == user.id]
        if agent_ids:
            visibility.extend([Task.from_agent_id.in_(agent_ids), Task.to_agent_id.in_(agent_ids)])
        statement = statement.where(or_(*visibility))
    events = db.scalars(statement.order_by(TaskEvent.created_at.desc()).limit(limit)).all()
    return [
        {
            "event_id": str(event.id),
            "task_id": db.get(Task, event.task_id).task_id,
            "event_type": event.event_type,
            "actor_agent_id": str(event.actor_agent_id) if event.actor_agent_id else None,
            "payload": event.event_data,
            "created_at": event.created_at,
        }
        for event in events
    ]


@router.get("/users")
def list_users(user: CurrentUser, db: DbSession) -> list[dict]:
    _require_admin(user)
    users = db.scalars(select(User).order_by(User.created_at.desc()).limit(1000)).all()
    return [
        {
            "user_id": str(item.id),
            "username": item.username,
            "display_name": item.display_name,
            "status": item.status,
            "system_role": item.system_role,
            "created_at": item.created_at,
        }
        for item in users
    ]


@router.patch("/users/{user_id}/status")
def update_user_status(user_id: uuid.UUID, payload: dict, user: CurrentUser, db: DbSession) -> dict:
    _require_admin(user)
    status = payload.get("status")
    if status not in {"active", "disabled"}:
        raise HTTPException(status_code=422, detail="status must be active or disabled")
    target = db.get(User, user_id)
    if target is None:
        raise HTTPException(status_code=404, detail="User not found")
    if target.id == user.id and status == "disabled":
        raise HTTPException(status_code=409, detail="An administrator cannot disable their own account")
    target.status = status
    record_audit(db, "user.status_changed", "user", target.id, actor_user_id=user.id, details={"status": status})
    db.commit()
    return {"user_id": str(target.id), "status": target.status}



@router.get("/audit")
def list_audit(user: CurrentUser, db: DbSession, limit: int = Query(default=200, ge=1, le=1000)) -> list[dict]:
    agent_ids = _owned_agent_ids(db, user)
    statement = select(AuditLog)
    if user.system_role != "admin":
        visibility = [AuditLog.actor_user_id == user.id]
        if agent_ids:
            visibility.append(AuditLog.actor_agent_id.in_(agent_ids))
        statement = statement.where(or_(*visibility))
    records = db.scalars(statement.order_by(AuditLog.created_at.desc()).limit(limit)).all()
    return [
        {
            "audit_id": str(item.id),
            "actor_user_id": str(item.actor_user_id) if item.actor_user_id else None,
            "actor_agent_id": str(item.actor_agent_id) if item.actor_agent_id else None,
            "action": item.action,
            "resource_type": item.resource_type,
            "resource_id": item.resource_id,
            "details": item.details,
            "created_at": item.created_at,
        }
        for item in records
    ]



def _get_admin_task(db: DbSession, task_id: str) -> Task:
    task = db.scalar(select(Task).where(Task.task_id == task_id))
    if task is None:
        raise HTTPException(status_code=404, detail="Task not found")
    return task


@router.post("/tasks/{task_id}/cancel")
def admin_cancel_task(task_id: str, user: CurrentUser, db: DbSession) -> dict:
    task = _get_admin_task(db, task_id)
    sender = db.get(Agent, task.from_agent_id)
    if sender is None:
        raise HTTPException(status_code=404, detail="Task sender not found")
    if user.system_role != "admin" and sender.owner_user_id != user.id:
        raise HTTPException(status_code=403, detail="Only the sending user or system admin can cancel this task")
    return serialize_task(db, cancel_task_service(db, sender, task_id))


@router.post("/tasks/{task_id}/retry")
def admin_retry_task(task_id: str, user: CurrentUser, db: DbSession) -> dict:
    task = _get_admin_task(db, task_id)
    sender = db.get(Agent, task.from_agent_id)
    if sender is None:
        raise HTTPException(status_code=404, detail="Task sender not found")
    if user.system_role != "admin" and sender.owner_user_id != user.id:
        raise HTTPException(status_code=403, detail="Only the sending user or system admin can retry this task")
    return serialize_task(db, retry_task_service(db, sender, task_id))


@router.post("/tasks/{task_id}/archive")
def admin_archive_task(task_id: str, user: CurrentUser, db: DbSession) -> dict:
    task = _get_admin_task(db, task_id)
    sender = db.get(Agent, task.from_agent_id)
    target = db.get(Agent, task.to_agent_id)
    if sender is None or target is None:
        raise HTTPException(status_code=404, detail="Task Agent not found")
    if user.system_role != "admin" and user.id not in {sender.owner_user_id, target.owner_user_id}:
        raise HTTPException(status_code=403, detail="Task is not visible to this user")
    actor = sender if sender.owner_user_id == user.id or user.system_role == "admin" else target
    return serialize_task(db, archive_task_service(db, actor, task_id))
