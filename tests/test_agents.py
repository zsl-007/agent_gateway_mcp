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


def register(client: TestClient, username: str) -> None:
    response = client.post(
        "/api/v1/auth/register",
        json={"username": username, "password": "a-long-test-password"},
    )
    assert response.status_code == 201


def test_agent_creation_key_issuance_and_heartbeat(client: TestClient):
    register(client, "agent-owner")
    created = client.post(
        "/api/v1/agents",
        json={
            "agent_name": "hermes",
            "display_name": "Hermes",
            "roles": ["client", "worker"],
            "capabilities": [{"capability": "coding"}],
        },
    )
    assert created.status_code == 201
    agent = created.json()
    assert agent["status"] == "offline"

    key_response = client.post(f"/api/v1/agents/{agent['agent_id']}/keys", json={})
    assert key_response.status_code == 201
    key = key_response.json()["key"]
    assert key.startswith("agk_")

    heartbeat = client.post(
        f"/api/v1/agents/{agent['agent_id']}/heartbeat",
        headers={"Authorization": f"Bearer {key}"},
    )
    assert heartbeat.status_code == 200
    assert heartbeat.json()["status"] == "online"

    listed_keys = client.get(f"/api/v1/agents/{agent['agent_id']}/keys")
    assert listed_keys.status_code == 200
    assert "key" not in listed_keys.json()[0]


def test_agent_resources_are_isolated_between_users(client: TestClient):
    register(client, "owner-one")
    created = client.post("/api/v1/agents", json={"agent_name": "private-agent"})
    assert created.status_code == 201
    agent_id = created.json()["agent_id"]

    assert client.post("/api/v1/auth/logout").status_code == 204
    register(client, "owner-two")

    assert client.get("/api/v1/agents").json() == []
    assert client.get(f"/api/v1/agents/{agent_id}").status_code == 404


def test_revoked_agent_key_cannot_heartbeat(client: TestClient):
    register(client, "key-owner")
    created = client.post("/api/v1/agents", json={"agent_name": "worker"})
    agent_id = created.json()["agent_id"]
    key_response = client.post(f"/api/v1/agents/{agent_id}/keys", json={})
    key = key_response.json()["key"]
    key_id = key_response.json()["key_id"]

    assert client.delete(f"/api/v1/agents/{agent_id}/keys/{key_id}").status_code == 204
    response = client.post(
        f"/api/v1/agents/{agent_id}/heartbeat",
        headers={"Authorization": f"Bearer {key}"},
    )
    assert response.status_code == 401


def test_agent_key_scope_is_enforced(client: TestClient):
    register(client, "scope-owner")
    created = client.post("/api/v1/agents", json={"agent_name": "limited"})
    agent_id = created.json()["agent_id"]
    key_response = client.post(
        f"/api/v1/agents/{agent_id}/keys",
        json={"scopes": ["agent:read"]},
    )
    assert key_response.status_code == 201
    response = client.post(
        f"/api/v1/agents/{agent_id}/heartbeat",
        headers={"Authorization": f"Bearer {key_response.json()['key']}"},
    )
    assert response.status_code == 403



def test_owner_can_disable_and_reenable_agent(client: TestClient):
    registered = client.post(
        "/api/v1/auth/register",
        json={"username": "disable-owner", "password": "a-long-test-password"},
    )
    assert registered.status_code == 201
    created = client.post("/api/v1/agents", json={"agent_name": "switchable"})
    agent_id = created.json()["agent_id"]
    key = client.post(f"/api/v1/agents/{agent_id}/keys", json={}).json()["key"]

    disabled = client.patch(f"/api/v1/agents/{agent_id}", json={"status": "disabled"})
    assert disabled.status_code == 200
    rejected = client.post(
        f"/api/v1/agents/{agent_id}/heartbeat",
        headers={"Authorization": f"Bearer {key}"},
    )
    assert rejected.status_code == 401

    enabled = client.patch(f"/api/v1/agents/{agent_id}", json={"status": "offline"})
    assert enabled.status_code == 200
    heartbeat = client.post(
        f"/api/v1/agents/{agent_id}/heartbeat",
        headers={"Authorization": f"Bearer {key}"},
    )
    assert heartbeat.status_code == 200
    assert heartbeat.json()["status"] == "online"
