from datetime import datetime
from uuid import UUID

from fastapi import APIRouter, Depends, File, HTTPException, Query, UploadFile
from fastapi.responses import FileResponse
from sqlalchemy import select

from app.dependencies import DbSession, require_agent_scope
from app.models.agent import Agent
from app.models.task import Task, TaskResult
from app.services.artifacts import MAX_ARTIFACT_BYTES, get_task_artifact_file, list_task_artifacts, upload_task_artifact
from app.schemas.task import (
    TaskClaimResponse,
    TaskCreateRequest,
    TaskLeaseRequest,
    TaskProgressRequest,
    TaskResumeRequest,
    TaskResponse,
    TaskResultRequest,
)
from app.services.permissions import permission_granted
from app.services.tasks import (
    archive_task,
    cancel_task,
    claim_next_task,
    create_task,
    get_task_for_agent,
    list_agent_tasks,
    renew_task_lease,
    retry_task,
    resume_task,
    serialize_task,
    start_task,
    submit_task_result,
    update_task_progress,
)

router = APIRouter(prefix="/tasks", tags=["tasks"])


@router.post("", response_model=TaskResponse, status_code=201)
def send_task(
    payload: TaskCreateRequest,
    db: DbSession,
    agent: Agent = Depends(require_agent_scope("task:send")),
) -> dict:
    task = create_task(db, agent, payload)
    return serialize_task(db, task)


@router.get("", response_model=list[TaskResponse])
def list_tasks(
    db: DbSession,
    status: str | None = Query(default=None),
    agent: Agent = Depends(require_agent_scope("task:read")),
) -> list[dict]:
    return [serialize_task(db, task) for task in list_agent_tasks(db, agent, status)]


@router.get("/inbox", response_model=list[TaskResponse])
def inbox(
    db: DbSession,
    agent: Agent = Depends(require_agent_scope("task:receive")),
) -> list[dict]:
    return [serialize_task(db, task) for task in list_agent_tasks(db, agent, "queued") if task.to_agent_id == agent.id]


@router.get("/outbox", response_model=list[TaskResponse])
def outbox(
    db: DbSession,
    agent: Agent = Depends(require_agent_scope("task:read")),
) -> list[dict]:
    tasks = list_agent_tasks(db, agent)
    return [serialize_task(db, task) for task in tasks if task.from_agent_id == agent.id and task.status in {"done", "failed", "needs_input"}]


@router.post("/claim", response_model=TaskClaimResponse | None)
def claim(
    db: DbSession,
    agent: Agent = Depends(require_agent_scope("task:receive")),
) -> dict | None:
    claimed = claim_next_task(db, agent)
    if claimed is None:
        return None
    return {
        "task": serialize_task(db, claimed["task"]),
        "attempt_id": claimed["attempt"].id,
        "attempt_number": claimed["attempt"].attempt_number,
        "lease_token": claimed["lease_token"],
        "lease_until": claimed["lease_until"],
    }


@router.get("/{task_id}", response_model=TaskResponse)
def get_task(
    task_id: str,
    db: DbSession,
    agent: Agent = Depends(require_agent_scope("task:read")),
) -> dict:
    return serialize_task(db, get_task_for_agent(db, agent, task_id))


@router.post("/{task_id}/attachments", status_code=201)
def upload_attachment(
    task_id: str,
    db: DbSession,
    file: UploadFile = File(...),
    agent: Agent = Depends(require_agent_scope("task:artifact")),
) -> dict:
    data = file.file.read(MAX_ARTIFACT_BYTES + 1)
    artifact = upload_task_artifact(db, agent, task_id, file.filename, file.content_type, data)
    return {
        "artifact_id": str(artifact.id),
        "task_id": task_id,
        "filename": artifact.original_filename,
        "content_type": artifact.content_type,
        "size_bytes": artifact.size_bytes,
        "sha256": artifact.sha256,
        "created_at": artifact.created_at,
    }


@router.get("/{task_id}/attachments")
def list_attachments(
    task_id: str,
    db: DbSession,
    agent: Agent = Depends(require_agent_scope("task:artifact")),
) -> list[dict]:
    return [
        {
            "artifact_id": str(item.id),
            "filename": item.original_filename,
            "content_type": item.content_type,
            "size_bytes": item.size_bytes,
            "sha256": item.sha256,
            "created_at": item.created_at,
        }
        for item in list_task_artifacts(db, agent, task_id)
    ]


@router.get("/{task_id}/attachments/{artifact_id}")
def download_attachment(
    task_id: str,
    artifact_id: UUID,
    db: DbSession,
    agent: Agent = Depends(require_agent_scope("task:artifact")),
) -> FileResponse:
    artifact, path = get_task_artifact_file(db, agent, task_id, artifact_id)
    return FileResponse(
        path,
        filename=artifact.original_filename,
        media_type="application/octet-stream",
        headers={"X-Content-Type-Options": "nosniff"},
    )


@router.post("/{task_id}/start", response_model=TaskResponse)
def start(
    task_id: str,
    payload: TaskLeaseRequest,
    db: DbSession,
    agent: Agent = Depends(require_agent_scope("task:receive")),
) -> dict:
    return serialize_task(db, start_task(db, agent, task_id, payload.lease_token))


@router.post("/{task_id}/renew")
def renew(
    task_id: str,
    payload: TaskLeaseRequest,
    db: DbSession,
    agent: Agent = Depends(require_agent_scope("task:receive")),
) -> dict:
    return {"task_id": task_id, "lease_until": renew_task_lease(db, agent, task_id, payload.lease_token)}


@router.post("/{task_id}/progress", response_model=TaskResponse)
def progress(
    task_id: str,
    payload: TaskProgressRequest,
    db: DbSession,
    agent: Agent = Depends(require_agent_scope("task:receive")),
) -> dict:
    task = update_task_progress(db, agent, task_id, payload.lease_token, payload.progress, payload.message)
    return serialize_task(db, task)


@router.post("/{task_id}/result", response_model=TaskResponse)
def result(
    task_id: str,
    payload: TaskResultRequest,
    db: DbSession,
    agent: Agent = Depends(require_agent_scope("task:receive")),
) -> dict:
    return serialize_task(db, submit_task_result(db, agent, task_id, payload))


@router.get("/{task_id}/result")
def get_result(
    task_id: str,
    db: DbSession,
    agent: Agent = Depends(require_agent_scope("task:read")),
) -> dict:
    task = get_task_for_agent(db, agent, task_id)
    result = db.scalar(select(TaskResult).where(TaskResult.task_id == task.id).order_by(TaskResult.created_at.desc()))
    if result is None:
        raise HTTPException(status_code=404, detail="Task result not found")
    return {
        "task_id": task.task_id,
        "attempt_id": result.attempt_id,
        "status": result.status,
        "result": result.result_data,
        "error": result.error_data,
        "input_request": result.input_request,
        "artifacts": result.artifacts,
        "created_at": result.created_at,
    }


@router.post("/{task_id}/cancel")
def cancel(
    task_id: str,
    db: DbSession,
    agent: Agent = Depends(require_agent_scope("task:cancel")),
) -> dict:
    task = cancel_task(db, agent, task_id)
    if task.from_agent_id != agent.id and task.to_agent_id != agent.id:
        target = db.get(Agent, task.to_agent_id)
        if target is None or not permission_granted(db, target, agent.owner_user_id, "task:read", agent.id):
            return {"task_id": task.task_id, "status": task.status}
    return serialize_task(db, task)


@router.post("/{task_id}/retry", response_model=TaskResponse)
def retry(
    task_id: str,
    db: DbSession,
    agent: Agent = Depends(require_agent_scope("task:send")),
) -> dict:
    return serialize_task(db, retry_task(db, agent, task_id))


@router.post("/{task_id}/resume", response_model=TaskResponse)
def resume(
    task_id: str,
    payload: TaskResumeRequest,
    db: DbSession,
    agent: Agent = Depends(require_agent_scope("task:send")),
) -> dict:
    return serialize_task(db, resume_task(db, agent, task_id, payload.input_response))


@router.post("/{task_id}/archive", response_model=TaskResponse)
def archive(
    task_id: str,
    db: DbSession,
    agent: Agent = Depends(require_agent_scope("task:read")),
) -> dict:
    return serialize_task(db, archive_task(db, agent, task_id))
