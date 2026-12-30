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
    test_client = TestClient(app)
    yield test_client
    test_client.close()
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


def test_delivery_worker_signs_and_marks_success(tmp_path, monkeypatch):
    from datetime import datetime, timezone
    from sqlalchemy import create_engine, select
    from sqlalchemy.orm import sessionmaker
    from sqlalchemy.pool import StaticPool

    from app.core.webhook_security import encrypt_webhook_secret
    from app.models.agent import Agent
    from app.models.user import User
    from app.models.webhook import AgentWebhook, WebhookDelivery
    from app.services import webhooks as webhook_service

    engine = create_engine(
        "sqlite+pysqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Session = sessionmaker(bind=engine, expire_on_commit=False)
    Base.metadata.create_all(engine)
    now = datetime.now(timezone.utc)

    with Session() as db:
        owner = User(username="delivery-owner", password_hash="not-used", status="active", system_role="user")
        db.add(owner)
        db.flush()
        agent = Agent(
            owner_user_id=owner.id,
            agent_id="agt_delivery_test",
            agent_name="delivery-test",
            status="online",
            roles=["worker"],
            metadata_json={},
        )
        db.add(agent)
        db.flush()
        webhook = AgentWebhook(
            agent_id=agent.id,
            url="https://example.com/events",
            secret_ciphertext=encrypt_webhook_secret("whsec-delivery-secret"),
            subscribed_events=["task.available"],
            enabled=True,
        )
        db.add(webhook)
        db.flush()
        delivery = WebhookDelivery(
            webhook_id=webhook.id,
            event_id=__import__("uuid").uuid4(),
            event_type="task.available",
            payload={
                "event_id": "event-delivery-test",
                "event_type": "task.available",
                "created_at": now.isoformat(),
                "protocol_version": "1.0",
                "data": {"task_id": "task-1"},
            },
            status="pending",
            attempt_count=0,
            next_attempt_at=now,
            created_at=now,
        )
        db.add(delivery)
        db.commit()
        delivery_id = delivery.id

    captured = {}

    class FakeResponse:
        status_code = 204

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

    class FakeClient:
        def __init__(self, **kwargs):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def stream(self, method, url, content, headers):
            captured.update({"method": method, "url": url, "body": content, "headers": headers})
            return FakeResponse()

    monkeypatch.setattr(webhook_service, "validate_webhook_url", lambda *args, **kwargs: None)
    monkeypatch.setattr(webhook_service.httpx, "Client", FakeClient)

    with Session() as db:
        assert webhook_service.deliver_due_webhooks(db) == 1
        updated = db.get(WebhookDelivery, delivery_id)
        assert updated.status == "delivered"
        assert updated.attempt_count == 1

    signature = captured["headers"]["X-Agent-Gateway-Signature"]
    timestamp = captured["headers"]["X-Agent-Gateway-Timestamp"]
    assert verify_webhook_signature("whsec-delivery-secret", timestamp, captured["body"], signature)
    engine.dispose()



def test_webhook_503_schedules_retry(monkeypatch):
    from datetime import datetime, timezone
    from sqlalchemy import create_engine
    from sqlalchemy.orm import sessionmaker
    from sqlalchemy.pool import StaticPool

    from app.core.webhook_security import encrypt_webhook_secret
    from app.models.agent import Agent
    from app.models.user import User
    from app.models.webhook import AgentWebhook, WebhookDelivery
    from app.services import webhooks as webhook_service

    engine = create_engine(
        "sqlite+pysqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Session = sessionmaker(bind=engine, expire_on_commit=False)
    Base.metadata.create_all(engine)
    now = datetime.now(timezone.utc)

    with Session() as db:
        owner = User(username="retry-owner", password_hash="unused", status="active", system_role="user")
        db.add(owner)
        db.flush()
        agent = Agent(
            owner_user_id=owner.id,
            agent_id="agt_retry_test",
            agent_name="retry-test",
            status="online",
            roles=["worker"],
            metadata_json={},
        )
        db.add(agent)
        db.flush()
        webhook = AgentWebhook(
            agent_id=agent.id,
            url="https://example.com/retry",
            secret_ciphertext=encrypt_webhook_secret("whsec-retry"),
            subscribed_events=["task.available"],
            enabled=True,
        )
        db.add(webhook)
        db.flush()
        delivery = WebhookDelivery(
            webhook_id=webhook.id,
            event_id=__import__("uuid").uuid4(),
            event_type="task.available",
            payload={"event_type": "task.available", "data": {}},
            status="pending",
            attempt_count=0,
            next_attempt_at=now,
            created_at=now,
        )
        db.add(delivery)
        db.commit()
        delivery_id = delivery.id

    class FakeResponse:
        status_code = 503
        def __enter__(self):
            return self
        def __exit__(self, *args):
            return False

    class FakeClient:
        def __init__(self, **kwargs):
            pass
        def __enter__(self):
            return self
        def __exit__(self, *args):
            return False
        def stream(self, *args, **kwargs):
            return FakeResponse()

    monkeypatch.setattr(webhook_service, "validate_webhook_url", lambda *args, **kwargs: None)
    monkeypatch.setattr(webhook_service.httpx, "Client", FakeClient)

    with Session() as db:
        assert webhook_service.deliver_due_webhooks(db) == 0
        updated = db.get(WebhookDelivery, delivery_id)
        assert updated.status == "retry"
        assert updated.attempt_count == 1
        assert updated.last_http_status == 503
        retry_at = updated.next_attempt_at
        if retry_at.tzinfo is None:
            retry_at = retry_at.replace(tzinfo=timezone.utc)
        assert retry_at > now

    engine.dispose()
