import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.config import get_settings
from app.db import get_db
from app.main import app
from app.models.base import Base


@pytest.fixture()
def client(tmp_path, monkeypatch):
    engine = create_engine(
        "sqlite+pysqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    testing_session = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)
    Base.metadata.create_all(engine)
    monkeypatch.setattr(get_settings(), "storage_path", tmp_path)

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


def create_agent(client: TestClient, name: str) -> tuple[str, str]:
    agent = client.post("/api/v1/agents", json={"agent_name": name})
    assert agent.status_code == 201
    agent_id = agent.json()["agent_id"]
    key = client.post(f"/api/v1/agents/{agent_id}/keys", json={})
    assert key.status_code == 201
    return agent_id, key.json()["key"]


def test_task_attachment_upload_download_and_filename_sanitization(client: TestClient):
    registered = client.post(
        "/api/v1/auth/register",
        json={"username": "artifact-owner", "password": "a-long-test-password"},
    )
    assert registered.status_code == 201
    sender_id, sender_key = create_agent(client, "sender")
    worker_id, worker_key = create_agent(client, "worker")

    sent = client.post(
        "/api/v1/tasks",
        headers={"Authorization": f"Bearer {sender_key}"},
        json={"to_agent_id": worker_id, "instruction": "Inspect attached data"},
    )
    assert sent.status_code == 201
    task_id = sent.json()["task_id"]

    uploaded = client.post(
        f"/api/v1/tasks/{task_id}/attachments",
        headers={"Authorization": f"Bearer {sender_key}"},
        files={"file": ("../../private/report.txt", b"sample artifact bytes", "text/plain")},
    )
    assert uploaded.status_code == 201, uploaded.text
    artifact = uploaded.json()
    assert artifact["filename"] == "report.txt"
    assert artifact["size_bytes"] == len(b"sample artifact bytes")

    listed = client.get(
        f"/api/v1/tasks/{task_id}/attachments",
        headers={"Authorization": f"Bearer {worker_key}"},
    )
    assert listed.status_code == 200
    assert len(listed.json()) == 1

    downloaded = client.get(
        f"/api/v1/tasks/{task_id}/attachments/{artifact['artifact_id']}",
        headers={"Authorization": f"Bearer {worker_key}"},
    )
    assert downloaded.status_code == 200
    assert downloaded.content == b"sample artifact bytes"
    assert downloaded.headers["content-type"] == "application/octet-stream"
    assert "attachment" in downloaded.headers["content-disposition"]
