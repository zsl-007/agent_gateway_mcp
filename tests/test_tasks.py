import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.db import get_db
from app.main import app
from app.models.base import Base


@pytest.fixture()
def client():
    engine = create_engine(
        "sqlite+pysqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    testing_session = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)
    Base.metadata.create_all(engine)

    def override_get_db():
        db = testing_session()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = override_get_db
    test_client = TestClient(app)
    yield test_client
    test_client.close()
    app.dependency_overrides.clear()
    Base.metadata.drop_all(engine)
    engine.dispose()


def create_agent_and_key(client: TestClient, agent_name: str) -> tuple[str, str]:
    agent = client.post("/api/v1/agents", json={"agent_name": agent_name})
    assert agent.status_code == 201
    agent_id = agent.json()["agent_id"]
    key = client.post(f"/api/v1/agents/{agent_id}/keys", json={})
    assert key.status_code == 201
    return agent_id, key.json()["key"]


def register_and_create_agent(client: TestClient, username: str, agent_name: str) -> tuple[str, str]:
    registered = client.post(
        "/api/v1/auth/register",
        json={"username": username, "password": "a-long-test-password"},
    )
    assert registered.status_code == 201
    return create_agent_and_key(client, agent_name)


def test_task_full_lifecycle(client: TestClient):
    sender_id, sender_key = register_and_create_agent(client, "task-owner", "sender")
    worker_id, worker_key = create_agent_and_key(client, "worker")

    sent = client.post(
        "/api/v1/tasks",
        headers={"Authorization": f"Bearer {sender_key}"},
        json={
            "task_id": "task-lifecycle-001",
            "to_agent_id": worker_id,
            "instruction": "Write a short status report",
            "idempotency_key": "status-report-001",
        },
    )
    assert sent.status_code == 201, sent.text
    assert sent.json()["status"] == "queued"

    inbox = client.get(
        "/api/v1/tasks/inbox",
        headers={"Authorization": f"Bearer {worker_key}"},
    )
    assert inbox.status_code == 200
    assert len(inbox.json()) == 1

    claimed = client.post(
        "/api/v1/tasks/claim",
        headers={"Authorization": f"Bearer {worker_key}"},
    )
    assert claimed.status_code == 200
    lease = claimed.json()
    assert lease["task"]["status"] == "claimed"
    assert lease["attempt_number"] == 1

    second_claim = client.post(
        "/api/v1/tasks/claim",
        headers={"Authorization": f"Bearer {worker_key}"},
    )
    assert second_claim.status_code == 200
    assert second_claim.json() is None

    started = client.post(
        f"/api/v1/tasks/{lease['task']['task_id']}/start",
        headers={"Authorization": f"Bearer {worker_key}"},
        json={"lease_token": lease["lease_token"]},
    )
    assert started.status_code == 200
    assert started.json()["status"] == "in_progress"

    progress = client.post(
        f"/api/v1/tasks/{lease['task']['task_id']}/progress",
        headers={"Authorization": f"Bearer {worker_key}"},
        json={"lease_token": lease["lease_token"], "progress": {"percent": 50}, "message": "Halfway"},
    )
    assert progress.status_code == 200

    renewed = client.post(
        f"/api/v1/tasks/{lease['task']['task_id']}/renew",
        headers={"Authorization": f"Bearer {worker_key}"},
        json={"lease_token": lease["lease_token"]},
    )
    assert renewed.status_code == 200

    completed = client.post(
        f"/api/v1/tasks/{lease['task']['task_id']}/result",
        headers={"Authorization": f"Bearer {worker_key}"},
        json={
            "lease_token": lease["lease_token"],
            "attempt_id": lease["attempt_id"],
            "status": "done",
            "result": {"summary": "Report completed"},
        },
    )
    assert completed.status_code == 200
    assert completed.json()["status"] == "done"

    duplicate_result = client.post(
        f"/api/v1/tasks/{lease['task']['task_id']}/result",
        headers={"Authorization": f"Bearer {worker_key}"},
        json={
            "lease_token": lease["lease_token"],
            "attempt_id": lease["attempt_id"],
            "status": "done",
            "result": {"summary": "Report completed"},
        },
    )
    assert duplicate_result.status_code == 200

    conflicting_result = client.post(
        f"/api/v1/tasks/{lease['task']['task_id']}/result",
        headers={"Authorization": f"Bearer {worker_key}"},
        json={
            "lease_token": lease["lease_token"],
            "attempt_id": lease["attempt_id"],
            "status": "done",
            "result": {"summary": "Conflicting content"},
        },
    )
    assert conflicting_result.status_code == 409

    result = client.get(
        f"/api/v1/tasks/{lease['task']['task_id']}/result",
        headers={"Authorization": f"Bearer {sender_key}"},
    )
    assert result.status_code == 200
    assert result.json()["result"] == {"summary": "Report completed"}


def test_task_idempotency_returns_existing_task(client: TestClient):
    sender_id, sender_key = register_and_create_agent(client, "idempotent-owner", "sender")
    worker_id, _ = create_agent_and_key(client, "worker")
    payload = {
        "to_agent_id": worker_id,
        "instruction": "Do one thing",
        "idempotency_key": "same-request",
    }
    first = client.post("/api/v1/tasks", headers={"Authorization": f"Bearer {sender_key}"}, json=payload)
    second = client.post("/api/v1/tasks", headers={"Authorization": f"Bearer {sender_key}"}, json=payload)
    assert first.status_code == 201
    assert second.status_code == 201
    assert first.json()["task_id"] == second.json()["task_id"]


def test_cross_user_task_dispatch_is_denied_without_grant(client: TestClient):
    sender_id, sender_key = register_and_create_agent(client, "sender-user", "sender")
    client.post("/api/v1/auth/logout")
    worker_id, _ = register_and_create_agent(client, "worker-user", "worker")
    response = client.post(
        "/api/v1/tasks",
        headers={"Authorization": f"Bearer {sender_key}"},
        json={"to_agent_id": worker_id, "instruction": "Must not cross tenant"},
    )
    assert response.status_code == 403



def test_retry_creates_new_attempt_and_old_attempt_cannot_override(client: TestClient):
    _, sender_key = register_and_create_agent(client, "retry-owner", "sender")
    worker_id, worker_key = create_agent_and_key(client, "worker")
    sent = client.post(
        "/api/v1/tasks",
        headers={"Authorization": f"Bearer {sender_key}"},
        json={"to_agent_id": worker_id, "instruction": "Retry this task"},
    )
    task_id = sent.json()["task_id"]

    first_claim = client.post("/api/v1/tasks/claim", headers={"Authorization": f"Bearer {worker_key}"})
    first = first_claim.json()
    failed = client.post(
        f"/api/v1/tasks/{task_id}/result",
        headers={"Authorization": f"Bearer {worker_key}"},
        json={
            "lease_token": first["lease_token"],
            "attempt_id": first["attempt_id"],
            "status": "failed",
            "error": {"code": "TEMPORARY", "message": "Try again"},
        },
    )
    assert failed.status_code == 200
    assert failed.json()["status"] == "failed"

    retried = client.post(
        f"/api/v1/tasks/{task_id}/retry",
        headers={"Authorization": f"Bearer {sender_key}"},
    )
    assert retried.status_code == 200
    assert retried.json()["status"] == "queued"

    second = client.post("/api/v1/tasks/claim", headers={"Authorization": f"Bearer {worker_key}"}).json()
    assert second["attempt_number"] == 2

    stale = client.post(
        f"/api/v1/tasks/{task_id}/result",
        headers={"Authorization": f"Bearer {worker_key}"},
        json={
            "lease_token": first["lease_token"],
            "attempt_id": first["attempt_id"],
            "status": "done",
            "result": {"summary": "Stale attempt"},
        },
    )
    assert stale.status_code == 409

    done = client.post(
        f"/api/v1/tasks/{task_id}/result",
        headers={"Authorization": f"Bearer {worker_key}"},
        json={
            "lease_token": second["lease_token"],
            "attempt_id": second["attempt_id"],
            "status": "done",
            "result": {"summary": "Final attempt"},
        },
    )
    assert done.status_code == 200
    assert done.json()["status"] == "done"


def test_cancel_invalidates_active_worker_lease(client: TestClient):
    _, sender_key = register_and_create_agent(client, "cancel-owner", "sender")
    worker_id, worker_key = create_agent_and_key(client, "worker")
    sent = client.post(
        "/api/v1/tasks",
        headers={"Authorization": f"Bearer {sender_key}"},
        json={"to_agent_id": worker_id, "instruction": "Cancel me"},
    )
    task_id = sent.json()["task_id"]
    claim = client.post("/api/v1/tasks/claim", headers={"Authorization": f"Bearer {worker_key}"}).json()

    cancelled = client.post(
        f"/api/v1/tasks/{task_id}/cancel",
        headers={"Authorization": f"Bearer {sender_key}"},
    )
    assert cancelled.status_code == 200
    assert cancelled.json()["status"] == "cancelled"

    late_result = client.post(
        f"/api/v1/tasks/{task_id}/result",
        headers={"Authorization": f"Bearer {worker_key}"},
        json={
            "lease_token": claim["lease_token"],
            "attempt_id": claim["attempt_id"],
            "status": "done",
            "result": {"summary": "Too late"},
        },
    )
    assert late_result.status_code == 409



def test_needs_input_can_be_resumed_with_user_context(client: TestClient):
    _, sender_key = register_and_create_agent(client, "input-owner", "sender")
    worker_id, worker_key = create_agent_and_key(client, "worker")
    sent = client.post(
        "/api/v1/tasks",
        headers={"Authorization": f"Bearer {sender_key}"},
        json={"to_agent_id": worker_id, "instruction": "Prepare a travel plan"},
    )
    task_id = sent.json()["task_id"]

    first = client.post("/api/v1/tasks/claim", headers={"Authorization": f"Bearer {worker_key}"}).json()
    needs_input = client.post(
        f"/api/v1/tasks/{task_id}/result",
        headers={"Authorization": f"Bearer {worker_key}"},
        json={
            "lease_token": first["lease_token"],
            "attempt_id": first["attempt_id"],
            "status": "needs_input",
            "input_request": {"question": "What is the destination?", "required": ["destination"]},
        },
    )
    assert needs_input.status_code == 200
    assert needs_input.json()["status"] == "needs_input"

    resumed = client.post(
        f"/api/v1/tasks/{task_id}/resume",
        headers={"Authorization": f"Bearer {sender_key}"},
        json={"input_response": {"destination": "Lisbon"}},
    )
    assert resumed.status_code == 200
    assert resumed.json()["status"] == "queued"

    second = client.post("/api/v1/tasks/claim", headers={"Authorization": f"Bearer {worker_key}"}).json()
    assert second["attempt_number"] == 2
    done = client.post(
        f"/api/v1/tasks/{task_id}/result",
        headers={"Authorization": f"Bearer {worker_key}"},
        json={
            "lease_token": second["lease_token"],
            "attempt_id": second["attempt_id"],
            "status": "done",
            "result": {"destination": "Lisbon"},
        },
    )
    assert done.status_code == 200
    assert done.json()["status"] == "done"
