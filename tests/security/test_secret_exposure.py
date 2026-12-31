"""Security tests verifying secret sanitization and non-exposure."""
from unittest.mock import Mock

import httpx
import pytest

from backend import supabase
from tests.conftest import redact_secrets

pytestmark = pytest.mark.security


def test_database_error_response_is_sanitized(api_client, monkeypatch):
    fake_secret = "sb_secret_superSensitiveToken12345"
    session = supabase.get_client().postgrest.session
    monkeypatch.setattr(
        session,
        "request",
        Mock(side_effect=httpx.ConnectError(f"failed with apikey={fake_secret}")),
    )

    resp = api_client.get("/sessions")
    assert resp.status_code == 503
    assert resp.json() == {"detail": "Supabase request failed."}
    assert fake_secret not in resp.text
    assert "Traceback" not in resp.text


def test_ollama_error_responses_do_not_leak_stack_traces_or_secrets(api_client, mock_ollama):
    fake_secret = "sb_secret_doNotLeak98765"
    sid = api_client.get("/sessions/current").json()["id"]
    mock_ollama.side_effect = httpx.ConnectError(f"internal error {fake_secret}")

    resp = api_client.post(f"/sessions/{sid}/chat", json={"message": "Hi"})
    assert resp.status_code == 503
    assert fake_secret not in resp.text
    assert "Traceback" not in resp.text


def test_public_endpoints_do_not_expose_supabase_env_vars(api_client):
    secret_url = "offline-test.supabase.co"
    secret_key = "offline-test-key-not-a-real-secret"

    for endpoint in ("/", "/health", "/model/health", "/model/current", "/model/list", "/sessions"):
        resp = api_client.get(endpoint)
        assert resp.status_code == 200
        assert secret_key not in resp.text
        assert secret_url not in resp.text


def test_redact_secrets_strips_keys_and_tokens_from_reports(monkeypatch):
    fake_key = "sb_secret_exampleKeyValueForTesting999"
    fake_jwt = "eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9.eyJyb2xlIjoic2VydmljZV9yb2xlIn0.signaturePayloadValue123"
    monkeypatch.setenv("TEST_SUPABASE_KEY", fake_key)

    sample_log = f"Error connecting with SUPABASE_KEY={fake_key} and jwt={fake_jwt}"
    cleaned = redact_secrets(sample_log)

    assert fake_key not in cleaned
    assert fake_jwt not in cleaned
    assert "[REDACTED]" in cleaned
