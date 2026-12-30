from fastapi.testclient import TestClient

from app.main import app


def test_mcp_streamable_http_requires_agent_key():
    with TestClient(app) as client:
        response = client.post(
            "/mcp/",
            json={
                "jsonrpc": "2.0",
                "id": 1,
                "method": "initialize",
                "params": {
                    "protocolVersion": "2025-06-18",
                    "capabilities": {},
                    "clientInfo": {"name": "test-client", "version": "0.1.0"},
                },
            },
        )
    assert response.status_code == 401



def test_mcp_endpoint_does_not_offer_sse_or_server_push():
    client = TestClient(app)
    response = client.get("/mcp/")
    client.close()
    assert response.status_code == 405
    assert response.headers["allow"] == "POST"
