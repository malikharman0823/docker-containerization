"""Session CRUD tests via the FastAPI endpoints."""
from uuid import uuid4

import pytest

pytestmark = pytest.mark.crud


def test_create_session_with_custom_and_default_title(api_client):
    custom = api_client.post("/sessions", json={"title": "Architecture Review"})
    assert custom.status_code == 201
    custom_body = custom.json()
    assert custom_body["title"] == "Architecture Review"
    assert custom_body["status"] == "active"
    assert custom_body["ended_at"] is None

    default = api_client.post("/sessions")
    assert default.status_code == 201
    assert default.json()["title"] == "New chat"


def test_retrieve_session_by_id_and_current(api_client):
    current = api_client.get("/sessions/current")
    assert current.status_code == 200
    current_id = current.json()["id"]

    by_id = api_client.get(f"/sessions/{current_id}")
    assert by_id.status_code == 200
    assert by_id.json() == current.json()


def test_list_sessions_ordered_by_recent_activity(api_client):
    first = api_client.post("/sessions", json={"title": "First"}).json()
    second = api_client.post("/sessions", json={"title": "Second"}).json()

    # Activity in `first` should move it ahead of `second`.
    assert api_client.post(f"/sessions/{first['id']}/chat", json={"message": "Ping"}).status_code == 200

    listed = api_client.get("/sessions")
    assert listed.status_code == 200
    ids = [s["id"] for s in listed.json()]
    assert ids.index(first["id"]) < ids.index(second["id"])


def test_update_session_title(api_client):
    created = api_client.post("/sessions", json={"title": "Old Name"}).json()
    updated = api_client.patch(f"/sessions/{created['id']}", json={"title": "  New Name  "})
    assert updated.status_code == 200
    assert updated.json()["title"] == "New Name"

    fetched = api_client.get(f"/sessions/{created['id']}").json()
    assert fetched["title"] == "New Name"


def test_delete_session_and_verify_gone(api_client):
    created = api_client.post("/sessions", json={"title": "Temporary"}).json()
    delete_resp = api_client.delete(f"/sessions/{created['id']}")
    assert delete_resp.status_code == 204
    assert api_client.get(f"/sessions/{created['id']}").status_code == 404
    assert api_client.delete(f"/sessions/{created['id']}").status_code == 404


@pytest.mark.parametrize("bad_title", ["", "   ", "\t\n"])
def test_reject_empty_session_titles(api_client, bad_title):
    assert api_client.post("/sessions", json={"title": bad_title}).status_code == 422

    existing_id = api_client.get("/sessions/current").json()["id"]
    assert api_client.patch(f"/sessions/{existing_id}", json={"title": bad_title}).status_code == 422


def test_reject_titles_exceeding_120_chars_and_accept_boundary(api_client):
    exact_120 = "x" * 120
    ok = api_client.post("/sessions", json={"title": exact_120})
    assert ok.status_code == 201
    assert ok.json()["title"] == exact_120

    too_long = "x" * 121
    assert api_client.post("/sessions", json={"title": too_long}).status_code == 422
    assert api_client.patch(f"/sessions/{ok.json()['id']}", json={"title": too_long}).status_code == 422


def test_nonexistent_session_ids_return_404(api_client):
    missing = str(uuid4())
    assert api_client.get(f"/sessions/{missing}").status_code == 404
    assert api_client.patch(f"/sessions/{missing}", json={"title": "Updated"}).status_code == 404
    assert api_client.delete(f"/sessions/{missing}").status_code == 404
    assert api_client.get(f"/sessions/{missing}/messages").status_code == 404
    assert api_client.post(f"/sessions/{missing}/chat", json={"message": "Hello"}).status_code == 404
