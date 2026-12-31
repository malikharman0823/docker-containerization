"""AI model connectivity, availability, and error-handling health tests."""
import httpx
import pytest

from backend import ollama

pytestmark = pytest.mark.health


def test_model_health_reports_reachable_and_installed(api_client):
    resp = api_client.get("/model/health")
    assert resp.status_code == 200
    assert resp.json() == {
        "model": ollama.MODEL,
        "reachable": True,
        "installed": True,
    }


def test_model_current_and_list_endpoints(api_client):
    assert api_client.get("/model/current").json() == {"model": ollama.MODEL}
    list_resp = api_client.get("/model/list")
    assert list_resp.status_code == 200
    assert ollama.MODEL in list_resp.json()


def test_invalid_or_missing_model_configuration(api_client, mock_ollama, monkeypatch):
    monkeypatch.setattr(ollama, "MODEL", "nonexistent-model:999b")
    mock_ollama.side_effect = None
    mock_ollama.return_value = httpx.Response(
        200,
        request=httpx.Request("GET", ollama.BASE_URL + "/api/tags"),
        json={"models": [{"name": "qwen2.5-coder:1.5b"}]},
    )

    resp = api_client.get("/model/health")
    assert resp.status_code == 200
    assert resp.json() == {
        "model": "nonexistent-model:999b",
        "reachable": True,
        "installed": False,
    }


def test_ollama_connection_failure_handling(api_client, mock_ollama):
    mock_ollama.side_effect = httpx.ConnectError("connection refused")

    health_resp = api_client.get("/model/health")
    assert health_resp.status_code == 200
    assert health_resp.json()["reachable"] is False
    assert health_resp.json()["installed"] is False

    list_resp = api_client.get("/model/list")
    assert list_resp.status_code == 503


def test_ollama_timeout_handling(api_client, mock_ollama):
    mock_ollama.side_effect = httpx.ReadTimeout("timed out")

    health_resp = api_client.get("/model/health")
    assert health_resp.status_code == 200
    assert health_resp.json()["reachable"] is False

    list_resp = api_client.get("/model/list")
    assert list_resp.status_code == 504


def test_ollama_malformed_response_handling(api_client, mock_ollama):
    mock_ollama.side_effect = None
    mock_ollama.return_value = httpx.Response(
        200,
        request=httpx.Request("GET", ollama.BASE_URL + "/api/tags"),
        content=b"<<<not json>>>",
    )

    assert api_client.get("/model/health").json()["reachable"] is False
    assert api_client.get("/model/list").status_code == 502


@pytest.mark.live_ai
def test_live_ollama_connectivity_and_model_availability(live_ollama_ready):
    """Verify the live Ollama server responds and has the configured model installed."""
    resp = httpx.get(f"{live_ollama_ready['base_url']}/api/tags", timeout=5.0, trust_env=False)
    assert resp.status_code == 200
    names = [m["name"] for m in resp.json().get("models", [])]
    model = live_ollama_ready["model"]
    assert model in names or f"{model}:latest" in names
