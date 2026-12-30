import os
import secrets
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from threading import Barrier

import pytest
from sqlalchemy import create_engine, delete
from sqlalchemy.orm import sessionmaker

from app.models.agent import Agent
from app.models.task import Task
from app.models.user import User
from app.services.tasks import claim_next_task


DATABASE_URL = os.environ.get("DATABASE_URL", "")
pytestmark = pytest.mark.skipif(
    not DATABASE_URL.startswith("postgresql"),
    reason="Concurrency claim test requires PostgreSQL",
)


def test_two_workers_cannot_claim_the_same_task():
    engine = create_engine(DATABASE_URL, pool_size=5, max_overflow=2)
    Session = sessionmaker(bind=engine, expire_on_commit=False)
    suffix = secrets.token_hex(8)
    now = datetime.now(timezone.utc)

    with Session() as db:
        owner = User(
            username=f"claim-{suffix}",
            password_hash="not-used-in-this-test",
            status="active",
            system_role="user",
        )
        db.add(owner)
        db.flush()
        sender = Agent(
            owner_user_id=owner.id,
            agent_id=f"agt_sender_{suffix}",
            agent_name=f"sender-{suffix}",
            status="online",
            roles=["client"],
            metadata_json={},
        )
        worker = Agent(
            owner_user_id=owner.id,
            agent_id=f"agt_worker_{suffix}",
            agent_name=f"worker-{suffix}",
            status="online",
            roles=["worker"],
            metadata_json={},
        )
        db.add_all([sender, worker])
        db.flush()
        task = Task(
            task_id=f"task-claim-{suffix}",
            tenant_id=owner.id,
            from_agent_id=sender.id,
            to_agent_id=worker.id,
            instruction="Claim exactly once",
            status="queued",
            priority=5,
            timeout_seconds=3600,
            max_attempts=3,
            attempt_count=0,
            metadata_json={},
        )
        db.add(task)
        db.commit()
        worker_id = worker.id
        owner_id = owner.id
        task_id = task.id

    barrier = Barrier(2)

    def claim_once():
        with Session() as db:
            worker_agent = db.get(Agent, worker_id)
            barrier.wait(timeout=10)
            claimed = claim_next_task(db, worker_agent)
            return claimed["attempt"].id if claimed else None

    try:
        with ThreadPoolExecutor(max_workers=2) as pool:
            results = list(pool.map(lambda _: claim_once(), range(2)))
        assert sum(result is not None for result in results) == 1
    finally:
        with Session() as db:
            db.execute(delete(Task).where(Task.id == task_id))
            db.execute(delete(Agent).where(Agent.owner_user_id == owner_id))
            db.execute(delete(User).where(User.id == owner_id))
            db.commit()
        engine.dispose()
