from datetime import datetime, timezone

import httpx
import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.core.security import create_agent_key, hash_token
from app.db import get_db
from app.main import app
from app.mcp import server as mcp_server
from app.models.agent import Agent, AgentKey
from app.models.base import Base
from app.models.user import User


@pytest.fixture
def anyio_backend():
    return "asyncio"


@pytest.mark.anyio
async def test_mcp_streamable_http_auth_tools_and_no_server_push(monkeypatch):
    engine = create_engine(
        "sqlite+pysqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    TestingSession = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)
    Base.metadata.create_all(engine)

    raw_key = create_agent_key()
    with TestingSession() as db:
        owner = User(
            username="mcp-test-owner",
            password_hash="not-used",
            status="active",
            system_role="user",
        )
        db.add(owner)
        db.flush()
        agent = Agent(
            owner_user_id=owner.id,
            agent_id="agt_mcp_test",
            agent_name="mcp-test",
            status="offline",
            visibility="private",
            roles=["client", "worker"],
            metadata_json={},
        )
        db.add(agent)
        db.flush()
        db.add(AgentKey(
            agent_id=agent.id,
            key_prefix=raw_key[:12],
            key_hash=hash_token(raw_key),
            scopes=["agent:heartbeat", "agent:discover", "task:send", "task:receive", "task:read", "task:cancel"],
            created_at=datetime.now(timezone.utc),
        ))
        db.commit()

    monkeypatch.setattr(mcp_server, "SessionLocal", TestingSession)
    headers = {
        "Authorization": f"Bearer {raw_key}",
        "Content-Type": "application/json",
        "Accept": "application/json",
    }
    transport = httpx.ASGITransport(app=app)

    try:
        async with app.router.lifespan_context(app):
            async with httpx.AsyncClient(transport=transport, base_url="http://localhost:8000") as client:
                denied = await client.post(
                    "/mcp/",
                    json={"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}},
                    headers={"Content-Type": "application/json", "Accept": "application/json"},
                )
                assert denied.status_code == 401
                invalid_key = await client.post(
                    "/mcp/",
                    json={"jsonrpc": "2.0", "id": 10, "method": "initialize", "params": {}},
                    headers={**headers, "Authorization": "Bearer agk_invalid"},
                )
                assert invalid_key.status_code == 401

                initialized = await client.post(
                    "/mcp/",
                    json={
                        "jsonrpc": "2.0",
                        "id": 2,
                        "method": "initialize",
                        "params": {
                            "protocolVersion": "2025-06-18",
                            "capabilities": {},
                            "clientInfo": {"name": "gateway-test", "version": "0.1.0"},
                        },
                    },
                    headers=headers,
                )
                assert initialized.status_code == 200, initialized.text

                protocol_headers = {**headers, "Mcp-Protocol-Version": "2025-06-18"}
                tools = await client.post(
                    "/mcp/",
                    json={"jsonrpc": "2.0", "id": 3, "method": "tools/list", "params": {}},
                    headers=protocol_headers,
                )
                assert tools.status_code == 200, tools.text
                assert "heartbeat_agent" in tools.text
                assert "claim_task" in tools.text

                heartbeat = await client.post(
                    "/mcp/",
                    json={"jsonrpc": "2.0", "id": 4, "method": "tools/call", "params": {"name": "heartbeat_agent", "arguments": {}}},
                    headers=protocol_headers,
                )
                assert heartbeat.status_code == 200, heartbeat.text
                assert "online" in heartbeat.text

                get_events = await client.get("/mcp/", headers=headers)
                assert get_events.status_code == 405
    finally:
        Base.metadata.drop_all(engine)
        engine.dispose()
