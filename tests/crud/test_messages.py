"""Message CRUD, ordering, and validation tests."""
from uuid import uuid4

import pytest

from backend import ollama

pytestmark = pytest.mark.crud


def test_create_user_and_assistant_messages_via_chat(api_client):
    sid = api_client.get("/sessions/current").json()["id"]
    resp = api_client.post(f"/sessions/{sid}/chat", json={"message": "Hello assistant"})
    assert resp.status_code == 200
    body = resp.json()

    assert body["session_id"] == sid
    assert body["user_message"]["role"] == "user"
    assert body["user_message"]["content"] == "Hello assistant"
    assert body["assistant_message"]["role"] == "assistant"
    assert body["assistant_message"]["content"] == "Mock assistant response"
    assert body["assistant_message"]["model_name"] == ollama.MODEL


def test_retrieve_message_history_in_chronological_order(api_client):
    sid = api_client.post("/sessions", json={"title": "Ordered Chat"}).json()["id"]
    prompts = ["First question", "Second question", "Third question"]
    for prompt in prompts:
        assert api_client.post(f"/sessions/{sid}/chat", json={"message": prompt}).status_code == 200

    history = api_client.get(f"/sessions/{sid}/messages").json()
    assert len(history) == 6
    assert [m["role"] for m in history] == ["user", "assistant"] * 3
    assert [m["content"] for m in history if m["role"] == "user"] == prompts

    timestamps = [m["created_at"] for m in history]
    assert timestamps == sorted(timestamps)


def test_edit_message_content(api_client):
    sid = api_client.get("/sessions/current").json()["id"]
    reply = api_client.post(f"/sessions/{sid}/chat", json={"message": "Original"}).json()
    msg_id = reply["user_message"]["id"]

    edited = api_client.patch(f"/messages/{msg_id}", json={"content": "  Revised text  "})
    assert edited.status_code == 200
    assert edited.json()["content"] == "Revised text"

    messages = api_client.get(f"/sessions/{sid}/messages").json()
    assert messages[0]["content"] == "Revised text"


def test_delete_message_and_handle_missing(api_client):
    sid = api_client.get("/sessions/current").json()["id"]
    reply = api_client.post(f"/sessions/{sid}/chat", json={"message": "Delete me"}).json()
    msg_id = reply["user_message"]["id"]

    assert api_client.delete(f"/messages/{msg_id}").status_code == 204
    assert api_client.delete(f"/messages/{msg_id}").status_code == 404
    assert api_client.patch(f"/messages/{msg_id}", json={"content": "Nope"}).status_code == 404

    remaining = api_client.get(f"/sessions/{sid}/messages").json()
    assert len(remaining) == 1
    assert remaining[0]["role"] == "assistant"


@pytest.mark.parametrize("bad_msg", ["", "   ", "\n\t"])
def test_reject_empty_messages_on_create_and_edit(api_client, bad_msg):
    sid = api_client.get("/sessions/current").json()["id"]
    assert api_client.post(f"/sessions/{sid}/chat", json={"message": bad_msg}).status_code == 422

    valid = api_client.post(f"/sessions/{sid}/chat", json={"message": "Valid"}).json()
    msg_id = valid["user_message"]["id"]
    assert api_client.patch(f"/messages/{msg_id}", json={"content": bad_msg}).status_code == 422


def test_nonexistent_message_id_returns_404(api_client):
    missing = str(uuid4())
    assert api_client.patch(f"/messages/{missing}", json={"content": "Update"}).status_code == 404
    assert api_client.delete(f"/messages/{missing}").status_code == 404
