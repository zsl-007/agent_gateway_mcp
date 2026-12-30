import secrets
import uuid
from datetime import datetime, timedelta, timezone

from fastapi import HTTPException
from sqlalchemy import and_, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.security import hash_token
from app.models.agent import Agent
from app.models.task import Task, TaskAttempt, TaskEvent, TaskResult
from app.schemas.task import TaskCreateRequest
from app.services.webhooks import enqueue_agent_event
from app.services.permissions import permission_granted

DEFAULT_LEASE_SECONDS = 120


def serialize_task(db: Session, task: Task) -> dict:
    sender = db.get(Agent, task.from_agent_id)
    target = db.get(Agent, task.to_agent_id)
    return {
        "task_id": task.task_id,
        "clientid": task.client_id,
        "from": {"agent_id": sender.agent_id if sender else str(task.from_agent_id)},
        "to": {"agent_id": target.agent_id if target else str(task.to_agent_id)},
        "instruction": task.instruction,
        "status": task.status,
        "priority": task.priority,
        "timeout": task.timeout_seconds,
        "attempt_count": task.attempt_count,
        "max_attempts": task.max_attempts,
        "created_at": task.created_at,
        "updated_at": task.updated_at,
        "finished_at": task.finished_at,
        "archived_at": task.archived_at,
    }


def _record_event(db: Session, task: Task, event_type: str, agent: Agent | None, payload: dict | None = None) -> None:
    db.add(TaskEvent(
        task_id=task.id,
        event_type=event_type,
        actor_agent_id=agent.id if agent else None,
        event_data=payload or {},
        created_at=datetime.now(timezone.utc),
    ))


def create_task(db: Session, sender: Agent, payload: TaskCreateRequest) -> Task:
    target = db.scalar(select(Agent).where(Agent.agent_id == payload.to_agent_id))
    if target is None or target.status == "disabled":
        raise HTTPException(status_code=404, detail="Target Agent not found")
    if target.owner_user_id != sender.owner_user_id and not permission_granted(
        db, target, sender.owner_user_id, "task:send", sender.id
    ):
        raise HTTPException(status_code=403, detail="Cross-user task dispatch requires an explicit task:send grant")
    if payload.idempotency_key:
        existing = db.scalar(select(Task).where(
            Task.tenant_id == sender.owner_user_id,
            Task.from_agent_id == sender.id,
            Task.idempotency_key == payload.idempotency_key,
        ))
        if existing:
            if existing.to_agent_id != target.id or existing.instruction != payload.instruction:
                raise HTTPException(status_code=409, detail="Idempotency key was used with a different task")
            return existing

    task = Task(
        task_id=payload.task_id or "tsk_" + secrets.token_urlsafe(15),
        tenant_id=sender.owner_user_id,
        client_id=payload.clientid,
        from_agent_id=sender.id,
        to_agent_id=target.id,
        instruction=payload.instruction,
        status="queued",
        priority=payload.priority,
        timeout_seconds=payload.timeout,
        deadline=payload.deadline,
        max_attempts=3,
        attempt_count=0,
        idempotency_key=payload.idempotency_key,
        metadata_json=payload.metadata,
    )
    db.add(task)
    try:
        db.flush()
        _record_event(db, task, "task.queued", sender, {"to_agent_id": target.agent_id})
        enqueue_agent_event(db, target, "task.available", {"task_id": task.task_id, "target_agent_id": target.agent_id})
        db.commit()
        db.refresh(task)
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(status_code=409, detail="Task ID or idempotency key already exists") from exc
    return task


def get_task_for_agent(db: Session, agent: Agent, task_id: str) -> Task:
    task = db.scalar(select(Task).where(Task.task_id == task_id))
    if task is None:
        raise HTTPException(status_code=404, detail="Task not found")
    if task.from_agent_id == agent.id or task.to_agent_id == agent.id:
        return task
    target = db.get(Agent, task.to_agent_id)
    if target is None or not permission_granted(db, target, agent.owner_user_id, "task:read", agent.id):
        raise HTTPException(status_code=404, detail="Task not found")
    return task


def list_agent_tasks(db: Session, agent: Agent, status_filter: str | None = None) -> list[Task]:
    readable_target_ids = []
    targets = db.scalars(select(Agent).where(Agent.owner_user_id != agent.owner_user_id)).all()
    for target in targets:
        if permission_granted(db, target, agent.owner_user_id, "task:read", agent.id):
            readable_target_ids.append(target.id)
    visibility_filter = or_(Task.from_agent_id == agent.id, Task.to_agent_id == agent.id)
    if readable_target_ids:
        visibility_filter = or_(visibility_filter, Task.to_agent_id.in_(readable_target_ids))
    statement = select(Task).where(visibility_filter)
    if status_filter:
        statement = statement.where(Task.status == status_filter)
    return list(db.scalars(statement.order_by(Task.created_at.desc()).limit(200)).all())


def _expire_agent_leases(db: Session, agent: Agent, now: datetime) -> None:
    expired = db.scalars(
        select(Task).where(
            Task.to_agent_id == agent.id,
            Task.status.in_(["claimed", "in_progress"]),
            Task.lease_until.is_not(None),
            Task.lease_until < now,
        ).with_for_update(skip_locked=True)
    ).all()
    for task in expired:
        attempt = db.scalar(
            select(TaskAttempt).where(
                TaskAttempt.task_id == task.id,
                TaskAttempt.finished_at.is_(None),
            ).order_by(TaskAttempt.attempt_number.desc()).with_for_update()
        )
        if attempt:
            attempt.status = "lease_expired"
            attempt.finished_at = now
            attempt.error_message = "Worker lease expired"
        task.lease_until = None
        if task.attempt_count >= task.max_attempts:
            task.status = "failed"
            task.finished_at = now
            _record_event(db, task, "task.failed", agent, {"reason": "lease_expired", "attempt_count": task.attempt_count})
            sender = db.get(Agent, task.from_agent_id)
            if sender is not None:
                enqueue_agent_event(db, sender, "task.result_submitted", {"task_id": task.task_id, "status": "failed"})
        else:
            task.status = "queued"
            _record_event(db, task, "task.requeued", agent, {"reason": "lease_expired"})
            enqueue_agent_event(db, agent, "task.available", {"task_id": task.task_id, "target_agent_id": agent.agent_id})
    db.flush()


def claim_next_task(db: Session, agent: Agent) -> dict | None:
    now = datetime.now(timezone.utc)
    _expire_agent_leases(db, agent, now)
    expired_deadlines = db.scalars(
        select(Task).where(Task.to_agent_id == agent.id, Task.status == "queued", Task.deadline < now)
    ).all()
    for task in expired_deadlines:
        task.status = "expired"
        task.finished_at = now
        _record_event(db, task, "task.expired", agent, {"reason": "deadline"})
        sender = db.get(Agent, task.from_agent_id)
        if sender is not None:
            enqueue_agent_event(db, sender, "task.result_submitted", {"task_id": task.task_id, "status": "expired"})
    task = db.scalar(
        select(Task).where(
            Task.to_agent_id == agent.id,
            Task.status == "queued",
            or_(Task.deadline.is_(None), Task.deadline >= now),
        ).order_by(Task.priority.desc(), Task.created_at.asc()).limit(1).with_for_update(skip_locked=True)
    )
    if task is None:
        db.commit()
        return None
    attempt_number = task.attempt_count + 1
    raw_lease = "agl_" + secrets.token_urlsafe(36)
    lease_until = min(now + timedelta(seconds=DEFAULT_LEASE_SECONDS), now + timedelta(seconds=task.timeout_seconds))
    attempt = TaskAttempt(
        task_id=task.id,
        agent_id=agent.id,
        attempt_number=attempt_number,
        lease_token_hash=hash_token(raw_lease),
        started_at=now,
        heartbeat_at=now,
        status="claimed",
    )
    task.attempt_count = attempt_number
    task.status = "claimed"
    task.lease_until = lease_until
    db.add(attempt)
    _record_event(db, task, "task.claimed", agent, {"attempt_number": attempt_number})
    db.commit()
    db.refresh(task)
    db.refresh(attempt)
    return {"task": task, "attempt": attempt, "lease_token": raw_lease, "lease_until": lease_until}


def _get_valid_attempt(db: Session, agent: Agent, task: Task, lease_token: str) -> TaskAttempt:
    attempt = db.scalar(
        select(TaskAttempt).where(
            TaskAttempt.task_id == task.id,
            TaskAttempt.agent_id == agent.id,
            TaskAttempt.lease_token_hash == hash_token(lease_token),
            TaskAttempt.finished_at.is_(None),
        )
    )
    now = datetime.now(timezone.utc)
    lease_until = task.lease_until
    if lease_until is not None and lease_until.tzinfo is None:
        lease_until = lease_until.replace(tzinfo=timezone.utc)
    execution_deadline = attempt.started_at + timedelta(seconds=task.timeout_seconds) if attempt else None
    if execution_deadline is not None and execution_deadline.tzinfo is None:
        execution_deadline = execution_deadline.replace(tzinfo=timezone.utc)
    if (
        attempt is None
        or task.status not in {"claimed", "in_progress"}
        or lease_until is None
        or lease_until <= now
        or (execution_deadline is not None and execution_deadline <= now)
    ):
        raise HTTPException(status_code=409, detail="Lease is invalid, expired or no longer active")
    return attempt


def start_task(db: Session, agent: Agent, task_id: str, lease_token: str) -> Task:
    task = get_task_for_agent(db, agent, task_id)
    if task.to_agent_id != agent.id:
        raise HTTPException(status_code=403, detail="Only the target Agent can start this task")
    attempt = _get_valid_attempt(db, agent, task, lease_token)
    if task.status != "claimed":
        raise HTTPException(status_code=409, detail="Task is not in claimed state")
    now = datetime.now(timezone.utc)
    task.status = "in_progress"
    attempt.status = "in_progress"
    attempt.heartbeat_at = now
    _record_event(db, task, "task.started", agent)
    db.commit()
    db.refresh(task)
    return task


def renew_task_lease(db: Session, agent: Agent, task_id: str, lease_token: str) -> datetime:
    task = get_task_for_agent(db, agent, task_id)
    attempt = _get_valid_attempt(db, agent, task, lease_token)
    now = datetime.now(timezone.utc)
    attempt_started_at = attempt.started_at
    if attempt_started_at.tzinfo is None:
        attempt_started_at = attempt_started_at.replace(tzinfo=timezone.utc)
    execution_deadline = attempt_started_at + timedelta(seconds=task.timeout_seconds)
    task.lease_until = min(now + timedelta(seconds=DEFAULT_LEASE_SECONDS), execution_deadline)
    attempt.heartbeat_at = now
    db.commit()
    return task.lease_until


def submit_task_result(db: Session, agent: Agent, task_id: str, payload) -> Task:
    task = get_task_for_agent(db, agent, task_id)
    if task.to_agent_id != agent.id:
        raise HTTPException(status_code=403, detail="Only the target Agent can submit a result")

    attempt = db.scalar(
        select(TaskAttempt).where(
            TaskAttempt.id == payload.attempt_id,
            TaskAttempt.task_id == task.id,
            TaskAttempt.agent_id == agent.id,
            TaskAttempt.lease_token_hash == hash_token(payload.lease_token),
        )
    )
    if attempt is None:
        raise HTTPException(status_code=409, detail="Attempt or Lease does not match this task")
    existing_result = db.scalar(select(TaskResult).where(TaskResult.attempt_id == attempt.id))
    if existing_result is not None:
        same_payload = (
            existing_result.status == payload.status
            and existing_result.result_data == payload.result
            and existing_result.error_data == payload.error
            and existing_result.input_request == payload.input_request
            and existing_result.artifacts == payload.artifacts
        )
        if same_payload:
            return task
        raise HTTPException(status_code=409, detail="A different result was already submitted for this attempt")

    if attempt.finished_at is not None:
        raise HTTPException(status_code=409, detail="Attempt is already finished")
    attempt = _get_valid_attempt(db, agent, task, payload.lease_token)
    if attempt.id != payload.attempt_id:
        raise HTTPException(status_code=409, detail="Attempt is no longer current")

    now = datetime.now(timezone.utc)
    attempt.status = payload.status
    attempt.finished_at = now
    task.status = payload.status
    task.lease_until = None
    if payload.status in {"done", "failed"}:
        task.finished_at = now
    result = TaskResult(
        task_id=task.id,
        attempt_id=attempt.id,
        status=payload.status,
        result_data=payload.result,
        error_data=payload.error,
        input_request=payload.input_request,
        artifacts=payload.artifacts,
        created_at=now,
    )
    db.add(result)
    _record_event(db, task, "task.result_submitted", agent, {"status": payload.status})
    sender = db.get(Agent, task.from_agent_id)
    if sender is not None:
        event_type = "task.input_requested" if payload.status == "needs_input" else "task.result_submitted"
        enqueue_agent_event(db, sender, event_type, {"task_id": task.task_id, "status": payload.status})
    db.commit()
    db.refresh(task)
    return task

def cancel_task(db: Session, agent: Agent, task_id: str) -> Task:
    task = db.scalar(select(Task).where(Task.task_id == task_id))
    if task is None:
        raise HTTPException(status_code=404, detail="Task not found")
    if task.from_agent_id != agent.id and task.to_agent_id != agent.id:
        target = db.get(Agent, task.to_agent_id)
        if target is None or not permission_granted(db, target, agent.owner_user_id, "task:cancel", agent.id):
            raise HTTPException(status_code=403, detail="Only the sender, receiver or an authorized task:cancel grantee can cancel this task")
    if task.status in {"done", "failed", "cancelled", "expired"}:
        raise HTTPException(status_code=409, detail="Task is already in a terminal state")
    now = datetime.now(timezone.utc)
    active_attempt = db.scalar(
        select(TaskAttempt).where(TaskAttempt.task_id == task.id, TaskAttempt.finished_at.is_(None))
    )
    if active_attempt:
        active_attempt.status = "cancelled"
        active_attempt.finished_at = now
    task.status = "cancelled"
    task.finished_at = now
    task.lease_until = None
    _record_event(db, task, "task.cancelled", agent)
    target = db.get(Agent, task.to_agent_id)
    if target is not None:
        enqueue_agent_event(db, target, "task.cancelled", {"task_id": task.task_id})
    db.commit()
    db.refresh(task)
    return task


def retry_task(db: Session, agent: Agent, task_id: str) -> Task:
    task = get_task_for_agent(db, agent, task_id)
    if task.from_agent_id != agent.id:
        raise HTTPException(status_code=403, detail="Only the sending Agent can retry this task")
    if task.status not in {"failed", "needs_input"}:
        raise HTTPException(status_code=409, detail="Only failed or needs_input tasks can be retried")
    if task.attempt_count >= task.max_attempts:
        raise HTTPException(status_code=409, detail="Task has reached maximum attempts")
    task.status = "queued"
    task.finished_at = None
    task.lease_until = None
    _record_event(db, task, "task.retried", agent, {"attempt_count": task.attempt_count})
    target = db.get(Agent, task.to_agent_id)
    if target is not None:
        enqueue_agent_event(db, target, "task.available", {"task_id": task.task_id, "target_agent_id": target.agent_id})
    db.commit()
    db.refresh(task)
    return task


def archive_task(db: Session, agent: Agent, task_id: str) -> Task:
    task = get_task_for_agent(db, agent, task_id)
    now = datetime.now(timezone.utc)
    if task.status not in {"done", "failed", "cancelled", "expired"}:
        raise HTTPException(status_code=409, detail="Only terminal tasks can be archived")
    task.archived_at = now
    _record_event(db, task, "task.archived", agent)
    db.commit()
    db.refresh(task)
    return task


def update_task_progress(db: Session, agent: Agent, task_id: str, lease_token: str, progress: dict, message: str | None) -> Task:
    task = get_task_for_agent(db, agent, task_id)
    if task.to_agent_id != agent.id:
        raise HTTPException(status_code=403, detail="Only the target Agent can update progress")
    attempt = _get_valid_attempt(db, agent, task, lease_token)
    now = datetime.now(timezone.utc)
    attempt.heartbeat_at = now
    _record_event(db, task, "task.progress", agent, {"progress": progress, "message": message})
    db.commit()
    db.refresh(task)
    return task


def resume_task(db: Session, agent: Agent, task_id: str, input_response: dict) -> Task:
    task = get_task_for_agent(db, agent, task_id)
    if task.from_agent_id != agent.id:
        raise HTTPException(status_code=403, detail="Only the sending Agent can resume this task")
    if task.status != "needs_input":
        raise HTTPException(status_code=409, detail="Only needs_input tasks can be resumed")
    if task.attempt_count >= task.max_attempts:
        raise HTTPException(status_code=409, detail="Task has reached maximum attempts")
    metadata = dict(task.metadata_json or {})
    metadata["input_response"] = input_response
    task.metadata_json = metadata
    task.status = "queued"
    task.finished_at = None
    task.lease_until = None
    _record_event(db, task, "task.resumed", agent, {"input_response": input_response})
    target = db.get(Agent, task.to_agent_id)
    if target is not None:
        enqueue_agent_event(db, target, "task.available", {"task_id": task.task_id, "target_agent_id": target.agent_id})
    db.commit()
    db.refresh(task)
    return task
