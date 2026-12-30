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


def register(client: TestClient, username: str) -> dict:
    response = client.post(
        "/api/v1/auth/register",
        json={"username": username, "password": "a-long-test-password"},
    )
    assert response.status_code == 201
    return response.json()


def create_agent(client: TestClient, name: str) -> tuple[str, str]:
    response = client.post("/api/v1/agents", json={"agent_name": name})
    assert response.status_code == 201, response.text
    agent_id = response.json()["agent_id"]
    key = client.post(f"/api/v1/agents/{agent_id}/keys", json={})
    assert key.status_code == 201
    return agent_id, key.json()["key"]


def test_cross_user_discovery_and_dispatch_require_explicit_grants(client: TestClient):
    owner = register(client, "agent-owner")
    target_id, _ = create_agent(client, "private-target")

    client.post("/api/v1/auth/logout")
    grantee = register(client, "agent-grantee")
    sender_id, sender_key = create_agent(client, "grantee-sender")

    discovery_before = client.post(
        "/api/v1/agents/discover",
        headers={"Authorization": f"Bearer {sender_key}"},
        json={"query": "private-target"},
    )
    assert discovery_before.status_code == 200
    assert discovery_before.json() == []

    denied = client.post(
        "/api/v1/tasks",
        headers={"Authorization": f"Bearer {sender_key}"},
        json={"to_agent_id": target_id, "instruction": "Not authorized yet"},
    )
    assert denied.status_code == 403

    client.post("/api/v1/auth/logout")
    login_owner = client.post(
        "/api/v1/auth/login",
        json={"username": "agent-owner", "password": "a-long-test-password"},
    )
    assert login_owner.status_code == 200
    grant = client.post(
        "/api/v1/permissions",
        json={
            "target_agent_id": target_id,
            "grantee_user_id": grantee["id"],
            "permissions": ["agent:discover", "task:send"],
        },
    )
    assert grant.status_code == 201, grant.text
    permission_id = grant.json()["permission_id"]

    client.post("/api/v1/auth/logout")
    login_grantee = client.post(
        "/api/v1/auth/login",
        json={"username": "agent-grantee", "password": "a-long-test-password"},
    )
    assert login_grantee.status_code == 200

    discovery_after = client.post(
        "/api/v1/agents/discover",
        headers={"Authorization": f"Bearer {sender_key}"},
        json={"query": "private-target"},
    )
    assert discovery_after.status_code == 200
    assert [item["agent_id"] for item in discovery_after.json()] == [target_id]

    allowed = client.post(
        "/api/v1/tasks",
        headers={"Authorization": f"Bearer {sender_key}"},
        json={"to_agent_id": target_id, "instruction": "Authorized dispatch"},
    )
    assert allowed.status_code == 201, allowed.text

    client.post("/api/v1/auth/logout")
    client.post(
        "/api/v1/auth/login",
        json={"username": "agent-owner", "password": "a-long-test-password"},
    )
    revoked = client.delete(f"/api/v1/permissions/{permission_id}")
    assert revoked.status_code == 204

    client.post("/api/v1/auth/logout")
    client.post(
        "/api/v1/auth/login",
        json={"username": "agent-grantee", "password": "a-long-test-password"},
    )
    discovery_after_revoke = client.post(
        "/api/v1/agents/discover",
        headers={"Authorization": f"Bearer {sender_key}"},
        json={"query": "private-target"},
    )
    assert discovery_after_revoke.status_code == 200
    assert discovery_after_revoke.json() == []



def test_public_discovery_does_not_grant_task_send(client: TestClient):
    register(client, "public-owner")
    public_agent = client.post(
        "/api/v1/agents",
        json={"agent_name": "public-agent", "visibility": "public"},
    )
    assert public_agent.status_code == 201
    public_id = public_agent.json()["agent_id"]

    client.post("/api/v1/auth/logout")
    register(client, "public-viewer")
    sender_id, sender_key = create_agent(client, "viewer-sender")

    discovered = client.post(
        "/api/v1/agents/discover",
        headers={"Authorization": f"Bearer {sender_key}"},
        json={"query": "public-agent"},
    )
    assert discovered.status_code == 200
    assert [item["agent_id"] for item in discovered.json()] == [public_id]

    denied = client.post(
        "/api/v1/tasks",
        headers={"Authorization": f"Bearer {sender_key}"},
        json={"to_agent_id": public_id, "instruction": "Discovery is not dispatch permission"},
    )
    assert denied.status_code == 403



def test_task_read_and_cancel_permissions_are_independent(client: TestClient):
    register(client, "resource-owner")
    target_id, _ = create_agent(client, "resource-target")

    client.post("/api/v1/auth/logout")
    grantee = register(client, "resource-grantee")
    sender_id, sender_key = create_agent(client, "resource-sender")
    observer_id, observer_key = create_agent(client, "resource-observer")

    client.post("/api/v1/auth/logout")
    client.post(
        "/api/v1/auth/login",
        json={"username": "resource-owner", "password": "a-long-test-password"},
    )
    send_read_grant = client.post(
        "/api/v1/permissions",
        json={
            "target_agent_id": target_id,
            "grantee_user_id": grantee["id"],
            "permissions": ["task:send", "task:read"],
        },
    )
    assert send_read_grant.status_code == 201

    client.post("/api/v1/auth/logout")
    client.post(
        "/api/v1/auth/login",
        json={"username": "resource-grantee", "password": "a-long-test-password"},
    )
    sent = client.post(
        "/api/v1/tasks",
        headers={"Authorization": f"Bearer {sender_key}"},
        json={"to_agent_id": target_id, "instruction": "Read and cancel permission test"},
    )
    assert sent.status_code == 201
    task_id = sent.json()["task_id"]

    read = client.get(
        f"/api/v1/tasks/{task_id}",
        headers={"Authorization": f"Bearer {observer_key}"},
    )
    assert read.status_code == 200

    cancel_denied = client.post(
        f"/api/v1/tasks/{task_id}/cancel",
        headers={"Authorization": f"Bearer {observer_key}"},
    )
    assert cancel_denied.status_code == 403

    client.post("/api/v1/auth/logout")
    client.post(
        "/api/v1/auth/login",
        json={"username": "resource-owner", "password": "a-long-test-password"},
    )
    cancel_grant = client.post(
        "/api/v1/permissions",
        json={
            "target_agent_id": target_id,
            "grantee_user_id": grantee["id"],
            "grantee_agent_id": observer_id,
            "permissions": ["task:cancel"],
        },
    )
    assert cancel_grant.status_code == 201

    client.post("/api/v1/auth/logout")
    client.post(
        "/api/v1/auth/login",
        json={"username": "resource-grantee", "password": "a-long-test-password"},
    )
    cancelled = client.post(
        f"/api/v1/tasks/{task_id}/cancel",
        headers={"Authorization": f"Bearer {observer_key}"},
    )
    assert cancelled.status_code == 200
    assert cancelled.json()["status"] == "cancelled"



def test_cancel_only_grant_does_not_expose_task_details(client: TestClient):
    register(client, "cancel-only-owner")
    target_id, _ = create_agent(client, "cancel-only-target")

    client.post("/api/v1/auth/logout")
    grantee = register(client, "cancel-only-grantee")
    sender_id, sender_key = create_agent(client, "cancel-only-sender")
    observer_id, observer_key = create_agent(client, "cancel-only-observer")

    client.post("/api/v1/auth/logout")
    client.post(
        "/api/v1/auth/login",
        json={"username": "cancel-only-owner", "password": "a-long-test-password"},
    )
    send_grant = client.post(
        "/api/v1/permissions",
        json={"target_agent_id": target_id, "grantee_user_id": grantee["id"], "permissions": ["task:send"]},
    )
    cancel_grant = client.post(
        "/api/v1/permissions",
        json={
            "target_agent_id": target_id,
            "grantee_user_id": grantee["id"],
            "grantee_agent_id": observer_id,
            "permissions": ["task:cancel"],
        },
    )
    assert send_grant.status_code == 201
    assert cancel_grant.status_code == 201

    client.post("/api/v1/auth/logout")
    client.post(
        "/api/v1/auth/login",
        json={"username": "cancel-only-grantee", "password": "a-long-test-password"},
    )
    sent = client.post(
        "/api/v1/tasks",
        headers={"Authorization": f"Bearer {sender_key}"},
        json={"to_agent_id": target_id, "instruction": "Secret instruction not readable by cancel-only grantee"},
    )
    assert sent.status_code == 201
    task_id = sent.json()["task_id"]

    hidden = client.get(f"/api/v1/tasks/{task_id}", headers={"Authorization": f"Bearer {observer_key}"})
    assert hidden.status_code == 404

    cancelled = client.post(f"/api/v1/tasks/{task_id}/cancel", headers={"Authorization": f"Bearer {observer_key}"})
    assert cancelled.status_code == 200
    assert cancelled.json() == {"task_id": task_id, "status": "cancelled"}

    still_hidden = client.get(f"/api/v1/tasks/{task_id}", headers={"Authorization": f"Bearer {observer_key}"})
    assert still_hidden.status_code == 404
