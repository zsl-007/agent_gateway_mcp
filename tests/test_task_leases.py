from datetime import datetime, timedelta, timezone

import pytest
from fastapi import HTTPException
from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.models.agent import Agent
from app.models.base import Base
from app.models.task import Task, TaskAttempt
from app.models.user import User
from app.schemas.task import TaskResultRequest
from app.services.tasks import claim_next_task, submit_task_result


@pytest.fixture()
def db_session():
    engine = create_engine(
        "sqlite+pysqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Session = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)
    Base.metadata.create_all(engine)
    db = Session()
    try:
        yield db
    finally:
        db.close()
        Base.metadata.drop_all(engine)
        engine.dispose()


def create_task_fixture(db):
    owner = User(username="lease-owner", password_hash="not-used", status="active", system_role="user")
    db.add(owner)
    db.flush()
    sender = Agent(
        owner_user_id=owner.id,
        agent_id="agt_lease_sender",
        agent_name="lease-sender",
        status="online",
        roles=["client"],
        metadata_json={},
    )
    worker = Agent(
        owner_user_id=owner.id,
        agent_id="agt_lease_worker",
        agent_name="lease-worker",
        status="online",
        roles=["worker"],
        metadata_json={},
    )
    db.add_all([sender, worker])
    db.flush()
    task = Task(
        task_id="task-lease-test",
        tenant_id=owner.id,
        from_agent_id=sender.id,
        to_agent_id=worker.id,
        instruction="Lease test",
        status="queued",
        priority=5,
        timeout_seconds=3600,
        max_attempts=3,
        attempt_count=0,
        metadata_json={},
    )
    db.add(task)
    db.commit()
    return sender, worker, task


def expire_lease(db, task):
    task.lease_until = datetime.now(timezone.utc) - timedelta(seconds=1)
    db.commit()


def test_expired_lease_requeues_with_new_attempt_and_rejects_old_result(db_session):
    sender, worker, task = create_task_fixture(db_session)
    first = claim_next_task(db_session, worker)
    assert first["attempt"].attempt_number == 1

    expire_lease(db_session, task)
    second = claim_next_task(db_session, worker)
    assert second["attempt"].attempt_number == 2
    assert second["attempt"].id != first["attempt"].id

    old_attempt = db_session.get(TaskAttempt, first["attempt"].id)
    assert old_attempt.status == "lease_expired"
    assert old_attempt.finished_at is not None

    stale_payload = TaskResultRequest(
        attempt_id=first["attempt"].id,
        lease_token=first["lease_token"],
        status="done",
        result={"stale": True},
    )
    with pytest.raises(HTTPException) as exc:
        submit_task_result(db_session, worker, task.task_id, stale_payload)
    assert exc.value.status_code == 409


def test_three_expired_attempts_mark_task_failed(db_session):
    _, worker, task = create_task_fixture(db_session)
    for expected_attempt in (1, 2, 3):
        claimed = claim_next_task(db_session, worker)
        assert claimed["attempt"].attempt_number == expected_attempt
        expire_lease(db_session, task)

    assert claim_next_task(db_session, worker) is None
    db_session.refresh(task)
    assert task.status == "failed"
    assert task.finished_at is not None
