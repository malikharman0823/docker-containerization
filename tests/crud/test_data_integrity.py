"""Data integrity tests: isolation, cascade deletion, pagination, and failure recovery."""
import httpx
import pytest

pytestmark = pytest.mark.crud


def test_session_isolation(api_client):
    sess_a = api_client.post("/sessions", json={"title": "Session A"}).json()["id"]
    sess_b = api_client.post("/sessions", json={"title": "Session B"}).json()["id"]

    reply_a = api_client.post(f"/sessions/{sess_a}/chat", json={"message": "Secret A"}).json()
    api_client.post(f"/sessions/{sess_b}/chat", json={"message": "Secret B"})

    msgs_a = api_client.get(f"/sessions/{sess_a}/messages").json()
    msgs_b = api_client.get(f"/sessions/{sess_b}/messages").json()

    assert [m["content"] for m in msgs_a if m["role"] == "user"] == ["Secret A"]
    assert [m["content"] for m in msgs_b if m["role"] == "user"] == ["Secret B"]

    # Editing/deleting in Session A must not alter Session B.
    api_client.delete(f"/messages/{reply_a['user_message']['id']}")
    assert len(api_client.get(f"/sessions/{sess_b}/messages").json()) == 2


def test_cascade_deletion_removes_only_target_session_messages(api_client, mock_supabase):
    sess_a = api_client.post("/sessions", json={"title": "Delete Me"}).json()["id"]
    sess_b = api_client.post("/sessions", json={"title": "Keep Me"}).json()["id"]

    api_client.post(f"/sessions/{sess_a}/chat", json={"message": "A1"})
    api_client.post(f"/sessions/{sess_a}/chat", json={"message": "A2"})
    api_client.post(f"/sessions/{sess_b}/chat", json={"message": "B1"})

    assert len(mock_supabase["chat_messages"]) == 6
    assert api_client.delete(f"/sessions/{sess_a}").status_code == 204

    remaining_msgs = list(mock_supabase["chat_messages"].values())
    assert len(remaining_msgs) == 2
    assert all(m["session_id"] == sess_b for m in remaining_msgs)


def test_activity_timestamp_updates_on_new_message(api_client):
    created = api_client.post("/sessions", json={"title": "Activity"}).json()
    before = created["last_activity_at"]

    api_client.post(f"/sessions/{created['id']}/chat", json={"message": "Hello"})
    after = api_client.get(f"/sessions/{created['id']}").json()["last_activity_at"]
    assert after >= before


def test_pagination_returns_all_sessions_and_messages(api_client):
    """Mock Supabase uses page_size=2; verify _all() fetches every page cleanly."""
    created_ids = [
        api_client.post("/sessions", json={"title": f"Session {i}"}).json()["id"]
        for i in range(5)
    ]
    all_sessions = api_client.get("/sessions").json()
    returned_ids = {s["id"] for s in all_sessions}
    assert set(created_ids).issubset(returned_ids)

    target = created_ids[0]
    for i in range(4):
        api_client.post(f"/sessions/{target}/chat", json={"message": f"Turn {i}"})
    all_messages = api_client.get(f"/sessions/{target}/messages").json()
    assert len(all_messages) == 8


def test_failed_model_call_preserves_user_message_only(api_client, mock_ollama):
    sid = api_client.post("/sessions", json={"title": "Recovery"}).json()["id"]
    mock_ollama.side_effect = httpx.ConnectError("ollama offline")

    resp = api_client.post(f"/sessions/{sid}/chat", json={"message": "Saved prompt"})
    assert resp.status_code == 503

    messages = api_client.get(f"/sessions/{sid}/messages").json()
    assert len(messages) == 1
    assert messages[0]["role"] == "user"
    assert messages[0]["content"] == "Saved prompt"
