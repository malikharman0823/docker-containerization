"""Security & input validation tests across all API endpoints."""
import pytest

pytestmark = pytest.mark.security


@pytest.mark.parametrize(
    "method,path,payload",
    [
        ("GET", "/sessions/not-a-uuid", None),
        ("PATCH", "/sessions/not-a-uuid", {"title": "Valid"}),
        ("DELETE", "/sessions/not-a-uuid", None),
        ("GET", "/sessions/not-a-uuid/messages", None),
        ("POST", "/sessions/not-a-uuid/chat", {"message": "Hello"}),
        ("PATCH", "/messages/not-a-uuid", {"content": "Hello"}),
        ("DELETE", "/messages/not-a-uuid", None),
        ("GET", "/sessions/12345", None),
        ("DELETE", "/messages/../../etc/passwd", None),
    ],
)
def test_invalid_uuids_rejected(api_client, method, path, payload):
    kwargs = {"json": payload} if payload is not None else {}
    resp = api_client.request(method, path, **kwargs)
    assert resp.status_code in {404, 422}


@pytest.mark.parametrize(
    "method,path,payload",
    [
        ("POST", "/sessions", {"title": ""}),
        ("POST", "/sessions", {"title": "   "}),
        ("POST", "/sessions", {"title": "A" * 121}),
        ("POST", "/sessions", {"title": "A" * 5000}),
        ("POST", "/sessions", {"title": 12345}),
        ("POST", "/sessions", {"title": ["list"]}),
    ],
)
def test_invalid_session_payloads_rejected(api_client, method, path, payload):
    resp = api_client.request(method, path, json=payload)
    assert resp.status_code == 422


def test_invalid_chat_and_edit_payloads_rejected(api_client):
    sid = api_client.get("/sessions/current").json()["id"]

    for bad_body in ({}, {"message": ""}, {"message": "   "}, {"message": None}, {"message": 999}):
        assert api_client.post(f"/sessions/{sid}/chat", json=bad_body).status_code == 422

    # Malformed raw JSON body
    raw_resp = api_client.post(
        f"/sessions/{sid}/chat",
        content=b"{not-valid-json",
        headers={"Content-Type": "application/json"},
    )
    assert raw_resp.status_code == 422


def test_excessively_long_message_handled_without_server_crash(api_client):
    """Chat message currently has no max_length in backend; verify large input doesn't crash server."""
    sid = api_client.get("/sessions/current").json()["id"]
    large_message = "A" * 50_000
    resp = api_client.post(f"/sessions/{sid}/chat", json={"message": large_message})
    assert resp.status_code in {200, 413, 422}


@pytest.mark.parametrize(
    "injection_text",
    [
        "'; DROP TABLE chat_sessions; --",
        "<script>alert('xss')</script>",
        "{{7*7}} ${ENV}",
        "\\x00\\x01 null-like text",
    ],
)
def test_injection_like_inputs_stored_as_plain_data(api_client, injection_text):
    created = api_client.post("/sessions", json={"title": injection_text[:120]})
    assert created.status_code == 201
    sid = created.json()["id"]
    assert created.json()["title"] == injection_text[:120].strip()

    chat_resp = api_client.post(f"/sessions/{sid}/chat", json={"message": injection_text})
    assert chat_resp.status_code == 200
    assert chat_resp.json()["user_message"]["content"] == injection_text.strip()


def test_invalid_http_methods_and_unknown_routes(api_client):
    assert api_client.post("/health").status_code == 405
    assert api_client.put("/sessions").status_code == 405
    assert api_client.get("/nonexistent-endpoint").status_code == 404
