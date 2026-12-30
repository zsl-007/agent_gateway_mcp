import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.core.webhook_security import sign_webhook, validate_webhook_url, verify_webhook_signature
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
    with TestClient(app) as test_client:
        yield test_client
    app.dependency_overrides.clear()
    Base.metadata.drop_all(engine)
    engine.dispose()


def test_webhook_signature_verifies_exact_body():
    secret = "whsec-test-secret"
    timestamp = "1798632000"
    body = b'{"event_type":"task.available","event_id":"event-1"}'
    signature = sign_webhook(secret, timestamp, body)
    assert verify_webhook_signature(secret, timestamp, body, signature)
    assert not verify_webhook_signature(secret, timestamp, body + b" ", signature)
    assert not verify_webhook_signature("wrong-secret", timestamp, body, signature)


def test_webhook_url_requires_https_and_public_ip():
    with pytest.raises(Exception):
        validate_webhook_url("http://example.com/hook")
    with pytest.raises(Exception):
        validate_webhook_url("https://127.0.0.1/hook")
    with pytest.raises(Exception):
        validate_webhook_url("https://localhost/hook")
    validate_webhook_url("https://example.com/hook")


def test_webhook_secret_is_only_returned_when_created(client: TestClient):
    registered = client.post(
        "/api/v1/auth/register",
        json={"username": "webhook-owner", "password": "a-long-test-password"},
    )
    assert registered.status_code == 201
    agent = client.post("/api/v1/agents", json={"agent_name": "receiver"})
    agent_id = agent.json()["agent_id"]

    created = client.post(
        f"/api/v1/agents/{agent_id}/webhooks",
        json={"url": "https://example.com/agent-events", "subscribed_events": ["task.available"]},
    )
    assert created.status_code == 201
    assert created.json()["secret"].startswith("whsec_")

    listed = client.get(f"/api/v1/agents/{agent_id}/webhooks")
    assert listed.status_code == 200
    assert len(listed.json()) == 1
    assert "secret" not in listed.json()[0]
