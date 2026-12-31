"""AI model error-handling tests (offline deterministic + optional live 404 check)."""
import httpx
import pytest

from backend import ollama


def test_invalid_model_404_returns_502_with_actionable_message(api_client, mock_ollama):
    sid = api_client.get("/sessions/current").json()["id"]
    mock_ollama.side_effect = None
    mock_ollama.return_value = httpx.Response(
        404,
        request=httpx.Request("POST", ollama.BASE_URL + "/api/chat"),
        json={"error": "model not found"},
    )

    resp = api_client.post(f"/sessions/{sid}/chat", json={"message": "Hello"})
    assert resp.status_code == 502
    assert "installed in Ollama" in resp.json()["detail"]


def test_ollama_connection_failure_returns_503(api_client, mock_ollama):
    sid = api_client.get("/sessions/current").json()["id"]
    mock_ollama.side_effect = httpx.ConnectError("connection refused")

    resp = api_client.post(f"/sessions/{sid}/chat", json={"message": "Hello"})
    assert resp.status_code == 503
    assert "Cannot reach Ollama" in resp.json()["detail"]


def test_ollama_timeout_returns_504(api_client, mock_ollama):
    sid = api_client.get("/sessions/current").json()["id"]
    mock_ollama.side_effect = httpx.ReadTimeout("read timed out")

    resp = api_client.post(f"/sessions/{sid}/chat", json={"message": "Hello"})
    assert resp.status_code == 504
    assert "timed out" in resp.json()["detail"].lower()


@pytest.mark.parametrize(
    "response_kwargs",
    [
        {"content": b"not-json"},
        {"json": {"error": "model runner crashed"}},
        {"json": {"message": {}}},
        {"json": {"message": {"content": ""}}},
        {"json": {"unexpected": True}},
    ],
)
def test_malformed_model_responses_return_502(api_client, mock_ollama, response_kwargs):
    sid = api_client.get("/sessions/current").json()["id"]
    mock_ollama.side_effect = None
    mock_ollama.return_value = httpx.Response(
        200,
        request=httpx.Request("POST", ollama.BASE_URL + "/api/chat"),
        **response_kwargs,
    )

    resp = api_client.post(f"/sessions/{sid}/chat", json={"message": "Hello"})
    assert resp.status_code == 502


@pytest.mark.live_ai
def test_live_invalid_model_name_returns_404_from_ollama(live_ollama_ready):
    """Verify live Ollama rejects an unknown model name cleanly."""
    resp = httpx.post(
        f"{live_ollama_ready['base_url']}/api/chat",
        json={
            "model": "definitely-nonexistent-model-xyz:999b",
            "messages": [{"role": "user", "content": "Hi"}],
            "stream": False,
        },
        timeout=15.0,
        trust_env=False,
    )
    assert resp.status_code == 404
