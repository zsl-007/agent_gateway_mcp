import hashlib
import uuid
from datetime import datetime, timezone
from pathlib import Path

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.models.agent import Agent
from app.models.artifact import TaskArtifact
from app.models.task import Task, TaskEvent
from app.services.tasks import get_task_for_agent

MAX_ARTIFACT_BYTES = 25 * 1024 * 1024


def _safe_filename(filename: str | None) -> str:
    raw = (filename or "attachment").replace("\\", "/").split("/")[-1]
    cleaned = "".join(character for character in raw if character.isprintable() and character not in {"/", "\\"})
    return (cleaned or "attachment")[:255]


def upload_task_artifact(
    db: Session,
    agent: Agent,
    task_id: str,
    filename: str | None,
    content_type: str | None,
    data: bytes,
) -> TaskArtifact:
    if not data:
        raise HTTPException(status_code=422, detail="Empty attachment is not allowed")
    if len(data) > MAX_ARTIFACT_BYTES:
        raise HTTPException(status_code=413, detail="Attachment exceeds 25 MiB limit")

    task = get_task_for_agent(db, agent, task_id)
    if task.from_agent_id != agent.id and task.to_agent_id != agent.id:
        raise HTTPException(status_code=403, detail="Only task participants can upload attachments")

    settings = get_settings()
    root = settings.storage_path.resolve()
    task_directory = (root / "tasks" / task.id.hex).resolve()
    if not task_directory.is_relative_to(root):
        raise HTTPException(status_code=400, detail="Invalid storage path")
    task_directory.mkdir(parents=True, exist_ok=True)

    storage_key = uuid.uuid4().hex
    target = (task_directory / storage_key).resolve()
    if not target.is_relative_to(root):
        raise HTTPException(status_code=400, detail="Invalid storage path")
    digest = hashlib.sha256(data).hexdigest()
    artifact = TaskArtifact(
        task_id=task.id,
        uploaded_by_agent_id=agent.id,
        storage_key=storage_key,
        original_filename=_safe_filename(filename),
        content_type=(content_type or "application/octet-stream")[:160],
        size_bytes=len(data),
        sha256=digest,
        created_at=datetime.now(timezone.utc),
    )

    try:
        with target.open("xb") as output:
            output.write(data)
        db.add(artifact)
        db.flush()
        db.add(TaskEvent(
            task_id=task.id,
            event_type="task.artifact_uploaded",
            actor_agent_id=agent.id,
            event_data={"artifact_id": str(artifact.id), "filename": artifact.original_filename, "size_bytes": len(data)},
            created_at=datetime.now(timezone.utc),
        ))
        db.commit()
        db.refresh(artifact)
    except Exception:
        db.rollback()
        target.unlink(missing_ok=True)
        raise
    return artifact


def list_task_artifacts(db: Session, agent: Agent, task_id: str) -> list[TaskArtifact]:
    task = get_task_for_agent(db, agent, task_id)
    return list(db.scalars(
        select(TaskArtifact).where(TaskArtifact.task_id == task.id).order_by(TaskArtifact.created_at.asc())
    ).all())


def get_task_artifact_file(db: Session, agent: Agent, task_id: str, artifact_id: uuid.UUID) -> tuple[TaskArtifact, Path]:
    task = get_task_for_agent(db, agent, task_id)
    artifact = db.scalar(select(TaskArtifact).where(
        TaskArtifact.id == artifact_id,
        TaskArtifact.task_id == task.id,
    ))
    if artifact is None:
        raise HTTPException(status_code=404, detail="Attachment not found")
    root = get_settings().storage_path.resolve()
    path = (root / "tasks" / task.id.hex / artifact.storage_key).resolve()
    if not path.is_relative_to(root) or not path.is_file():
        raise HTTPException(status_code=404, detail="Attachment file not found")
    return artifact, path
