"""End-to-end service integration tests (FastAPI + test Supabase + Ollama).

Requires explicit integration opt-in (`-m integration`, `--run-integration`, or
`RUN_INTEGRATION=1`) and dedicated `TEST_SUPABASE_URL` / `TEST_SUPABASE_KEY`.
If `LIVE_OLLAMA_BASE_URL` / `OLLAMA_BASE_URL` is reachable with the configured
model, full chat persistence is validated; outage behavior is also verified.
"""
from uuid import uuid4

import httpx
import pytest
from fastapi.testclient import TestClient

from backend import ollama
from backend.main import app

pytestmark = pytest.mark.integration


def test_service_integration_with_test_supabase_and_ollama_unavailable(
    test_supabase_credentials, monkeypatch
):
    """Verify FastAPI + real test Supabase stays operational when Ollama is unreachable."""
    monkeypatch.setenv("SUPABASE_URL", test_supabase_credentials["url"])
    monkeypatch.setenv("SUPABASE_KEY", test_supabase_credentials["key"])
    monkeypatch.setattr(ollama, "BASE_URL", "http://127.0.0.1:9")

    created_sessions: list[str] = []
    with TestClient(app) as client:
        startup_sid = client.get("/sessions/current").json()["id"]
        created_sessions.append(startup_sid)
        try:
            assert client.get("/health").status_code == 200
            assert client.get("/model/health").json()["reachable"] is False

            tag = f"qa-svc-down-{uuid4().hex[:8]}"
            sess = client.post("/sessions", json={"title": tag})
            assert sess.status_code == 201
            sid = sess.json()["id"]
            created_sessions.append(sid)

            # Ollama is down -> 503, and user message is still persisted in Supabase.
            chat = client.post(f"/sessions/{sid}/chat", json={"message": "Saved during outage"})
            assert chat.status_code == 503

            msgs = client.get(f"/sessions/{sid}/messages").json()
            assert len(msgs) == 1
            assert msgs[0]["content"] == "Saved during outage"
        finally:
            for sid in created_sessions:
                client.delete(f"/sessions/{sid}")


def test_service_integration_full_chat_roundtrip(
    test_supabase_credentials, live_ollama_url, live_ollama_model, monkeypatch
):
    """Full FastAPI + test Supabase + live Ollama persistence roundtrip."""
    try:
        tags = httpx.get(f"{live_ollama_url}/api/tags", timeout=5.0, trust_env=False)
        tags.raise_for_status()
        models = [m.get("name", "") for m in tags.json().get("models", [])]
    except Exception:
        pytest.skip(f"Live Ollama not reachable at {live_ollama_url} for full chat roundtrip.")

    if live_ollama_model not in models and f"{live_ollama_model}:latest" not in models:
        pytest.skip(f"Model {live_ollama_model} not installed at {live_ollama_url}.")

    monkeypatch.setenv("SUPABASE_URL", test_supabase_credentials["url"])
    monkeypatch.setenv("SUPABASE_KEY", test_supabase_credentials["key"])
    monkeypatch.setattr(ollama, "BASE_URL", live_ollama_url)
    monkeypatch.setattr(ollama, "MODEL", live_ollama_model)

    created_sessions: list[str] = []
    with TestClient(app) as client:
        startup_sid = client.get("/sessions/current").json()["id"]
        created_sessions.append(startup_sid)
        try:
            assert client.get("/model/health").json() == {
                "model": live_ollama_model,
                "reachable": True,
                "installed": True,
            }

            tag = f"qa-full-{uuid4().hex[:8]}"
            sid = client.post("/sessions", json={"title": tag}).json()["id"]
            created_sessions.append(sid)

            reply = client.post(
                f"/sessions/{sid}/chat",
                json={"message": "Reply with the word PONG."},
            )
            assert reply.status_code == 200
            body = reply.json()
            assert body["assistant_message"]["content"].strip()

            persisted = client.get(f"/sessions/{sid}/messages").json()
            assert len(persisted) == 2
            assert [m["role"] for m in persisted] == ["user", "assistant"]
        finally:
            for sid in created_sessions:
                client.delete(f"/sessions/{sid}")
