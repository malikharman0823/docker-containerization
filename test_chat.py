"""Offline API tests. Only the Supabase and Ollama HTTP calls are simulated."""
import json
from datetime import datetime, timezone
from unittest.mock import Mock
from uuid import uuid4

import httpx
import pytest
from fastapi.testclient import TestClient

from backend import ollama, supabase
from backend.main import app


@pytest.fixture
def database(monkeypatch):
    monkeypatch.setenv("SUPABASE_URL", "https://test.supabase.co")
    monkeypatch.setenv("SUPABASE_KEY", "test-key")
    sessions, messages = {}, {}
    tables = {"chat_sessions": sessions, "chat_messages": messages}

    def handle(request):
        table = tables[request.url.path.split("/")[-1]]
        params = request.url.params
        if request.method == "POST":
            now = datetime.now(timezone.utc).isoformat()
            row = {"id": str(uuid4()), "metadata": {}, **json.loads(request.content)}
            # Simulate defaults and the activity trigger from the SQL schema.
            if table is sessions:
                row.update(status="active", started_at=now, last_activity_at=now, ended_at=None)
            else:
                row["created_at"] = now
                sessions[row["session_id"]]["last_activity_at"] = now
            table[row["id"]] = row
            return httpx.Response(201, json=[row])

        rows = list(table.values())
        for key in ("id", "session_id"):
            if key in params:
                rows = [r for r in rows if params[key] == "eq." + r[key]]
        if request.method == "GET":
            if params.get("order", "").startswith("last_activity_at.desc"):
                rows.sort(key=lambda r: r["last_activity_at"], reverse=True)
            # Force pagination even in short conversations.
            offset = int(params.get("offset", 0))
            page = rows[offset:offset + 2]
            return httpx.Response(200, json=page, headers={"Content-Range": f"*/{len(rows)}"})
        for row in rows:
            if request.method == "PATCH":
                row.update(json.loads(request.content))
            elif request.method == "DELETE":
                del table[row["id"]]
                if table is sessions:
                    for key, msg in list(messages.items()):
                        if msg["session_id"] == row["id"]:
                            del messages[key]
        return httpx.Response(200, json=rows)

    create = supabase.create_client

    def connect(url, key):
        client = create(url, key)
        client.postgrest.session.close()
        client.postgrest.session = httpx.Client(transport=httpx.MockTransport(handle))
        return client

    monkeypatch.setattr(supabase, "create_client", connect)
    return tables


@pytest.fixture
def model(monkeypatch):
    def respond(method, url, **kwargs):
        request = httpx.Request(method, url)
        if method == "GET" and url == ollama.BASE_URL + "/api/tags":
            data = {"models": [{"name": ollama.MODEL}]}
        else:
            assert method == "POST" and url == ollama.BASE_URL + "/api/chat"
            data = {"message": {"content": "Answer"}}
        return httpx.Response(200, request=request, json=data)

    mock = Mock(side_effect=respond)
    monkeypatch.setattr(ollama.httpx, "request", mock)
    return mock


@pytest.fixture
def api(database, model):
    with TestClient(app) as client:
        yield client


def test_restart_preserves_chat(database, model):
    with TestClient(app) as api:
        assert api.get("/health").json() == {"status": "healthy"}
        assert model.call_count == 1
        first = api.get("/sessions/current").json()["id"]
        path = f"/sessions/{first}"
        assert api.post(path + "/chat", json={"message": "Hi"}).status_code == 200
    with TestClient(app) as api:
        second = api.get("/sessions/current").json()["id"]
        assert first != second
        assert [s["id"] for s in api.get("/sessions").json()] == [second, first]
        assert [m["content"] for m in api.get(path + "/messages").json()] == ["Hi", "Answer"]


def test_session_crud_and_cascade(api, database):
    created = api.post("/sessions", json={"title": "Example"})
    assert created.status_code == 201
    path = "/sessions/" + created.json()["id"]
    assert api.get(path).json() == created.json()
    assert api.patch(path, json={"title": "Edited"}).json()["title"] == "Edited"
    assert api.post(path + "/chat", json={"message": "Hello"}).status_code == 200
    assert api.get(path).json()["last_activity_at"] > created.json()["last_activity_at"]
    assert len(database["chat_messages"]) == 2
    assert api.delete(path).status_code == 204
    assert api.get(path).status_code == 404
    assert database["chat_messages"] == {}


def test_history_and_session_isolation(api, model):
    path = "/sessions/" + api.get("/sessions/current").json()["id"]
    other = "/sessions/" + api.post("/sessions").json()["id"]
    reply = api.post(path + "/chat", json={"message": "First"}).json()
    assert reply["assistant_message"]["content"] == "Answer"
    assert reply["model"] == ollama.MODEL
    assert api.get(path + "/messages").json() == [reply["user_message"], reply["assistant_message"]]
    edit = "/messages/" + reply["user_message"]["id"]
    assert api.patch(edit, json={"content": "Changed"}).status_code == 200
    assert api.post(other + "/chat", json={"message": "Private"}).status_code == 200
    assert api.post(path + "/chat", json={"message": "Next"}).status_code == 200
    assert model.call_args.kwargs["json"] == {
        "model": ollama.MODEL, "stream": False,
        "messages": [
            {"role": "user", "content": "Changed"},
            {"role": "assistant", "content": "Answer"},
            {"role": "user", "content": "Next"},
        ],
    }
    assert api.delete(edit).status_code == 204
    assert api.delete(edit).status_code == 404
    assert [m["content"] for m in api.get(path + "/messages").json()] == ["Answer", "Next", "Answer"]
    assert len(api.get(other + "/messages").json()) == 2


def test_validation(api, model):
    path = "/sessions/" + api.get("/sessions/current").json()["id"]
    assert api.post(path + "/chat", json={"message": "  "}).status_code == 422
    assert api.post("/sessions/bad/chat", json={"message": "Hi"}).status_code == 422
    assert api.post(f"/sessions/{uuid4()}/chat", json={"message": "Hi"}).status_code == 404
    assert model.call_count == 1
    assert api.get(path + "/messages").json() == []


def test_models(api, model):
    assert api.get("/model/current").json() == {"model": ollama.MODEL}
    assert api.get("/model/list").json() == [ollama.MODEL]
    assert api.get("/model/health").json() == dict(model=ollama.MODEL, reachable=True, installed=True)
    model.side_effect = None
    model.return_value = httpx.Response(200, request=httpx.Request("GET", ollama.BASE_URL),
                                        json={"models": []})
    assert api.get("/model/health").json() == dict(model=ollama.MODEL, reachable=True, installed=False)


@pytest.mark.parametrize("error,status", [(httpx.ConnectError, 503), (httpx.ReadTimeout, 504)])
def test_failed_generation_preserves_user_message(api, model, database, error, status):
    path = "/sessions/" + api.get("/sessions/current").json()["id"]

    def fail(*args, **kwargs):
        assert [m["role"] for m in database["chat_messages"].values()] == ["user"]
        raise error("offline")

    model.side_effect = fail
    assert api.post(path + "/chat", json={"message": "Hi"}).status_code == status
    assert api.get("/model/health").json()["reachable"] is False
    assert [m["content"] for m in api.get(path + "/messages").json()] == ["Hi"]


def test_missing_credentials(monkeypatch):
    monkeypatch.setenv("SUPABASE_KEY", "")
    with pytest.raises(RuntimeError, match="SUPABASE_KEY"), TestClient(app):
        pass


def test_database_failure_is_sanitized(api, monkeypatch):
    session = supabase.get_client().postgrest.session
    monkeypatch.setattr(session, "request", Mock(side_effect=httpx.ConnectError("secret")))
    response = api.get("/sessions")
    assert response.status_code == 503
    assert "secret" not in response.text


def test_startup_without_ollama(database, model):
    model.side_effect = httpx.ConnectError("offline")
    with TestClient(app) as api:
        assert api.get("/health").status_code == 200
        assert api.get("/model/list").status_code == 503
        path = "/sessions/" + api.get("/sessions/current").json()["id"]
        assert api.delete(path).status_code == 204
        assert api.get("/sessions/current").status_code == 404
        assert api.get("/sessions").json() == []
