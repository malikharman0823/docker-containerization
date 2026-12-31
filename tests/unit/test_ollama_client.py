"""Unit tests for backend.ollama HTTP client and error handling."""
from unittest.mock import Mock

import httpx
import pytest

from backend import ollama

pytestmark = pytest.mark.unit


def _make_response(method: str, path: str, status: int = 200, *, json_body=None, content=None):
    req = httpx.Request(method, ollama.BASE_URL + path)
    if content is not None:
        return httpx.Response(status, request=req, content=content)
    return httpx.Response(status, request=req, json=json_body)


def test_list_models_returns_names(monkeypatch):
    resp = _make_response("GET", "/api/tags", json_body={"models": [{"name": "m1"}, {"name": "m2"}]})
    monkeypatch.setattr(ollama.httpx, "request", Mock(return_value=resp))
    assert ollama.list_models() == ["m1", "m2"]


def test_list_models_rejects_malformed_models_list(monkeypatch):
    resp = _make_response("GET", "/api/tags", json_body={"models": "not-a-list"})
    monkeypatch.setattr(ollama.httpx, "request", Mock(return_value=resp))
    with pytest.raises(RuntimeError, match="invalid model list"):
        ollama.list_models()


def test_list_models_rejects_invalid_model_entry(monkeypatch):
    resp = _make_response("GET", "/api/tags", json_body={"models": [{"id": 123}]})
    monkeypatch.setattr(ollama.httpx, "request", Mock(return_value=resp))
    with pytest.raises(RuntimeError, match="invalid model entry"):
        ollama.list_models()


def test_check_model_health_matches_exact_and_latest_tag(monkeypatch):
    monkeypatch.setattr(ollama, "MODEL", "llama3")
    resp = _make_response("GET", "/api/tags", json_body={"models": [{"name": "llama3:latest"}]})
    monkeypatch.setattr(ollama.httpx, "request", Mock(return_value=resp))
    assert ollama.check_model_health() == {"model": "llama3", "reachable": True, "installed": True}


def test_check_model_health_reports_missing_model(monkeypatch):
    resp = _make_response("GET", "/api/tags", json_body={"models": [{"name": "other:1b"}]})
    monkeypatch.setattr(ollama.httpx, "request", Mock(return_value=resp))
    health = ollama.check_model_health()
    assert health["reachable"] is True
    assert health["installed"] is False


def test_check_model_health_handles_unreachable_ollama(monkeypatch):
    monkeypatch.setattr(ollama.httpx, "request", Mock(side_effect=httpx.ConnectError("down")))
    health = ollama.check_model_health()
    assert health["reachable"] is False
    assert health["installed"] is False


def test_generate_response_sends_history_and_extracts_content(monkeypatch):
    resp = _make_response("POST", "/api/chat", json_body={"message": {"content": "42"}})
    mock_req = Mock(return_value=resp)
    monkeypatch.setattr(ollama.httpx, "request", mock_req)

    history = [
        {"role": "user", "content": "What is 6 * 7?", "extra": "ignored"},
        {"role": "assistant", "content": "Let me check."},
        {"role": "user", "content": "Just the number."},
    ]
    result = ollama.generate_response(history)
    assert result == "42"
    assert mock_req.call_args.kwargs["json"] == {
        "model": ollama.MODEL,
        "messages": [
            {"role": "user", "content": "What is 6 * 7?"},
            {"role": "assistant", "content": "Let me check."},
            {"role": "user", "content": "Just the number."},
        ],
        "stream": False,
    }


def test_generate_response_rejects_empty_or_whitespace_content(monkeypatch):
    for bad_content in ("", "   \n\t  ", None):
        resp = _make_response("POST", "/api/chat", json_body={"message": {"content": bad_content}})
        monkeypatch.setattr(ollama.httpx, "request", Mock(return_value=resp))
        with pytest.raises(RuntimeError, match="empty or invalid message"):
            ollama.generate_response([{"role": "user", "content": "hi"}])


def test_request_timeout_maps_to_timeout_error(monkeypatch):
    monkeypatch.setattr(ollama.httpx, "request", Mock(side_effect=httpx.ReadTimeout("slow")))
    with pytest.raises(TimeoutError, match="timed out"):
        ollama.generate_response([{"role": "user", "content": "hi"}])


def test_request_connect_and_invalid_url_map_to_connection_error(monkeypatch):
    for exc in (httpx.ConnectError("refused"), httpx.InvalidURL("bad url")):
        monkeypatch.setattr(ollama.httpx, "request", Mock(side_effect=exc))
        with pytest.raises(ConnectionError, match="Cannot reach Ollama"):
            ollama.list_models()


def test_chat_404_reports_missing_model(monkeypatch):
    resp = _make_response("POST", "/api/chat", status=404, json_body={"error": "model not found"})
    monkeypatch.setattr(ollama.httpx, "request", Mock(return_value=resp))
    with pytest.raises(RuntimeError, match="installed in Ollama"):
        ollama.generate_response([{"role": "user", "content": "hi"}])


def test_http_500_maps_to_runtime_error(monkeypatch):
    resp = _make_response("GET", "/api/tags", status=500, json_body={"error": "boom"})
    monkeypatch.setattr(ollama.httpx, "request", Mock(return_value=resp))
    with pytest.raises(RuntimeError, match="HTTP 500"):
        ollama.list_models()


def test_invalid_json_and_error_payload_raise_runtime_error(monkeypatch):
    bad_json = _make_response("GET", "/api/tags", status=200, content=b"not-json")
    monkeypatch.setattr(ollama.httpx, "request", Mock(return_value=bad_json))
    with pytest.raises(RuntimeError, match="invalid JSON"):
        ollama.list_models()

    error_payload = _make_response("POST", "/api/chat", status=200, json_body={"error": "OOM"})
    monkeypatch.setattr(ollama.httpx, "request", Mock(return_value=error_payload))
    with pytest.raises(RuntimeError, match="invalid response"):
        ollama.generate_response([{"role": "user", "content": "hi"}])
