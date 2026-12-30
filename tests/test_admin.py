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


def test_native_admin_pages_are_served(client: TestClient):
    index = client.get("/")
    login = client.get("/login")
    script = client.get("/static/js/app.js")
    assert index.status_code == 200
    assert "Agent Gateway" in index.text
    assert login.status_code == 200
    assert script.status_code == 200
    assert "gatewayApi" in script.text


def test_user_scoped_admin_overview_and_system_admin_guard(client: TestClient):
    registered = client.post(
        "/api/v1/auth/register",
        json={"username": "dashboard-user", "password": "a-long-test-password"},
    )
    assert registered.status_code == 201
    agent = client.post("/api/v1/agents", json={"agent_name": "dashboard-agent"})
    assert agent.status_code == 201

    overview = client.get("/api/v1/admin/overview")
    assert overview.status_code == 200
    assert overview.json()["agents_total"] == 1
    assert overview.json()["system_role"] == "user"

    audit = client.get("/api/v1/admin/audit")
    assert audit.status_code == 200
    actions = {item["action"] for item in audit.json()}
    assert "user.registered" in actions
    assert "agent.created" in actions

    users = client.get("/api/v1/admin/users")
    assert users.status_code == 403
