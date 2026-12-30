from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.db import get_db
from app.main import app
from app.models.base import Base


engine = create_engine(
    "sqlite+pysqlite:///:memory:",
    connect_args={"check_same_thread": False},
    poolclass=StaticPool,
)
TestingSession = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)


def test_agent_creation_key_issuance_and_heartbeat():
    Base.metadata.create_all(engine)

    def override_get_db():
        db = TestingSession()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = override_get_db
    try:
        with TestClient(app) as client:
            registration = client.post(
                "/api/v1/auth/register",
                json={"username": "agent-owner", "password": "a-long-test-password"},
            )
            assert registration.status_code == 201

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
    finally:
        app.dependency_overrides.clear()
        Base.metadata.drop_all(engine)
